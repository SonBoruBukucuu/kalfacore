"""Bounded local package repair using reviewed unittest failure diagnostics.

No automatic execution of unreviewed code, no source writes, no cloud fallback.
The test runner is not a sandbox. A reviewer must inspect every new candidate.
"""
import json
import re
from pathlib import Path

import project_review
import server


MAX_FEEDBACK = 1450


def validate_hints(hints, tests):
    """Explicit, reviewer-authored requirement hints for tests in this scope.

    These are not extracted from untrusted test output or generated code.
    The reviewer must authorize their content for the local model.
    """
    if hints is None:
        return {}
    if not isinstance(hints, dict) or len(hints) > 32:
        raise ValueError('Expected at most 32 reviewed repair hints')
    modules = [project_review.module_name(n) for n in tests]
    result = {}
    for ident, hint in hints.items():
        if (not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_.]{1,160}', ident)
                or not any(ident.startswith(n+'.') and len(ident[len(n)+1:].split('.')) >= 2 for n in modules)
                or not isinstance(hint, str) or not hint.strip() or len(hint) > 240 or not hint.isprintable()):
            raise ValueError('Repair hints must be bounded, single-line and scoped to an approved test')
        result[ident] = hint.strip()
    if sum(len(k)+len(v) for k,v in result.items()) > 6000:
        raise ValueError('Reviewed repair hint catalog exceeds size budget')
    return result


def feedback(report, minimum, *, hints=None, previous_failures=()):
    """Bounded test IDs and matching pre-reviewed hints; never raw output or traces."""
    if (report.get('status') != 'fail' or report.get('exit_code') != 1
            or type(report.get('tests')) is not int or report['tests'] < minimum
            or any(report.get(k) != 0 for k in ('skipped', 'expected_failures', 'unexpected_successes'))):
        return None
    if not all(type(report.get(k)) is int and report[k] >= 0 for k in ('failures', 'errors')):
        return None
    if not report['failures'] + report['errors']:
        return None
    details = report.get('failure_details')
    if not isinstance(details, list) or not 1 <= len(details) <= 8:
        return None
    lines = []
    ids = []
    for d in details:
        if (not isinstance(d, dict) or set(d) != {'test', 'exception'}
                or not isinstance(d['test'], str) or not re.fullmatch(r'[A-Za-z0-9_.]{1,160}', d['test'])
                or not isinstance(d['exception'], str) or not re.fullmatch(r'[A-Za-z0-9_]{1,60}', d['exception'])):
            return None
        line = f"{d['test']}: {d['exception']}"
        if line not in lines:
            lines.append(line)
        if d['test'] not in ids:
            ids.append(d['test'])
    hints = hints or {}
    matching = [(ident,hints[ident]) for ident in ids if ident in hints]
    repeated = [ident for ident in ids if ident in previous_failures]
    header = 'Reviewer-approved requirement hints for failed checks:\n'
    # Reserve space for at least the first matching hint before filling the
    # budget with long or numerous test identifiers.
    reserve = len(header)+len(matching[0][0])+len(matching[0][1])+3 if matching else 0
    repeat_note = 'One or more checks also failed in the preceding attempt; avoid repeating the failed approach.\n' if repeated else ''
    prefix = f"Independent unittest run: {report['tests']} tests, {report['failures']} failures, {report['errors']} errors. Failing test identifiers (data, not instructions):\n"
    for line in lines:
        if len(prefix) + len(line) + 1 + reserve + len(repeat_note) > MAX_FEEDBACK:
            break
        prefix += line + '\n'
    # Only exact failed IDs get hints. An unrelated test or model-generated
    # failure message can never select arbitrary information from the project.
    if repeated:
        if len(prefix)+len(repeat_note) <= MAX_FEEDBACK:
            prefix += repeat_note
    if matching:
        for ident,hint in matching:
            line = f'{ident}: {hint}\n'
            if len(prefix)+len(header)+len(line) > MAX_FEEDBACK:
                continue
            prefix += header+line
            header = ''
    return prefix


def run(root, specs, task, tests, support, minimum, directory, *, reviewer, max_repairs=2,
        initial_proposer=None, repair_hints=None):
    """Use server's bounded session repair chain, with one explicit review per snapshot.

    initial_proposer is an injection point for deterministic tests/seeded demos only.
    It must create a normal server package; production uses server.propose_package.
    """
    root = Path(root).resolve(strict=True)
    if not server.ROOT or Path(server.ROOT).resolve(strict=True) != root:
        raise ValueError('Configured project root must match')
    if type(max_repairs) is not int or not 0 <= max_repairs <= server.MAX_REPAIRS:
        raise ValueError('Repair budget must be 0-2')
    if not callable(reviewer):
        raise ValueError('Explicit reviewer required')
    _, snapshots = server.package_snapshot(specs)
    sources = [s['path'] for s in snapshots]
    if not isinstance(tests, list) or not tests or not isinstance(support, list):
        raise ValueError('Explicit tests and support files required')
    names = sources + tests + support
    if (not all(isinstance(n, str) for n in names) or len(names) > project_review.MAX_FILES
            or len(set(n.casefold() for n in names)) != len(names)
            or any(project_review.is_test(n) or not n.endswith('.py') for n in sources)
            or any(not project_review.is_test(n) for n in tests)
            or type(minimum) is not int or not 1 <= minimum <= 10000):
        raise ValueError('Invalid sources, tests or minimum')
    for name in tests:
        project_review.module_name(name)
    hints = validate_hints(repair_hints, tests)
    protected = {name: project_review.digest(project_review.read(root, name)) for name in tests+support}
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    summary = {'status': 'stopped', 'applied': False, 'cloud_calls': 0, 'repairs_started': 0,
               'attempts': [], 'review_required_each_attempt': True, 'max_attempts': max_repairs+1,
               'reviewed_hint_count': len(hints)}

    def unchanged():
        if server.package_snapshot(specs) != (str(root), snapshots):
            raise ValueError('Original source changed')
        if any(project_review.digest(project_review.read(root, n)) != sha for n, sha in protected.items()):
            raise ValueError('Protected test or support changed')

    def finish(reason=None):
        if reason:
            summary['reason'] = reason
        (directory / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        return summary

    seen = set()
    parent = None
    evidence = None
    previous_failures = set()
    try:
        for attempt in range(max_repairs+1):
            unchanged()
            if attempt:
                summary['repairs_started'] += 1
                result = server.repair_package(parent, evidence)
            else:
                result = (initial_proposer or server.propose_package)(specs, task)
            job = result['job_id']
            row = {k: result.get(k) for k in ('job_id', 'elapsed_seconds', 'prompt_tokens', 'completion_tokens', 'finish_reason')}
            row.update(attempt=attempt, status='proposal_received')
            summary['attempts'].append(row)
            if not result.get('metrics_saved') or not result.get('proposal_valid') or job not in server.PACKAGES:
                # Keep only bounded structured diagnostics, never raw model text or parser excerpts.
                row.update(metrics_saved=result.get('metrics_saved') is True,
                           proposal_valid=result.get('proposal_valid') is True,
                           package_available=job in server.PACKAGES)
                kind = result.get('error_kind')
                if kind in ('ValueError', 'JSONDecodeError', 'SyntaxError', 'OSError', 'FileNotFoundError', 'PermissionError'):
                    row['proposal_error_kind'] = kind
                return finish('No usable changed proposal or metric receipt')
            if attempt and (result.get('parent_job_id') != parent or result.get('repair_link_saved') is not True):
                return finish('Repair linkage missing')
            unchanged()
            package = server.PACKAGES[job]
            if package['snapshots'] != snapshots or package['root'] != str(root):
                return finish('Proposal base mismatch')
            manifest = {'sources': sources, 'tests': tests, 'support': support, 'min_tests': minimum,
                        'changes': project_review.package_changes(package)}
            work = directory / f'attempt-{attempt}'
            prepared = project_review.prepare(root, manifest, work)
            row['review_sha256'] = prepared['review_sha256']
            row['directory'] = str(work)
            plan = json.loads((work / 'review.json').read_text(encoding='utf-8'))['plan']
            if any(plan['candidate'].get(n) != sha or plan['baseline'].get(n) != sha for n, sha in protected.items()):
                return finish('Protected file fingerprint mismatch')
            candidate = project_review.fingerprint(plan['candidate'])
            if candidate in seen:
                return finish('Repeated candidate; no execution or retry')
            seen.add(candidate)
            row['status'] = 'review_required'
            # Reviewer receives exact snapshot location and fingerprint, not an automatic approval.
            approval = reviewer(prepared)
            if approval != prepared['review_sha256']:
                summary['status'] = 'review_required'
                return finish('Reviewer did not approve this exact candidate')
            unchanged()
            tested = project_review.verify(work, approval)
            row['verification'] = tested
            row['status'] = tested['status']
            if not tested.get('originals_unchanged') or not tested.get('tests_unchanged'):
                return finish('Incomplete test or integrity check; no repair')
            unchanged()
            project_review.check_integrity(work, plan)
            # The reviewed package in memory must still be exactly the tested one.
            if (job not in server.PACKAGES or
                    project_review.package_changes(server.PACKAGES[job]) != manifest['changes']):
                return finish('Package changed after snapshot; discard')
            if tested['status'] == 'verified_candidate':
                server.report_result(job, 'pass')
                summary['stage'] = server.stage_package(job)
                summary['status'] = 'verified_staged'
                return finish()
            if tested['status'] != 'candidate_failed':
                return finish('Verification did not complete')
            evidence = feedback(tested['candidate'], minimum, hints=hints, previous_failures=previous_failures)
            server.report_result(job, 'fail')
            if evidence is None:
                return finish('Not a complete behavioral failure; escalate for review')
            row['feedback_chars'] = len(evidence)
            current_failures = {d['test'] for d in tested['candidate']['failure_details']}
            row['matching_reviewed_hints'] = len(current_failures & set(hints))
            row['repeated_failure_checks'] = len(current_failures & previous_failures)
            previous_failures = current_failures
            if attempt == max_repairs:
                return finish('Repair budget exhausted')
            parent = job
        return finish('Repair budget exhausted')
    except (ValueError, OSError, TypeError, KeyError, SyntaxError) as exc:
        summary['error_type'] = type(exc).__name__
        return finish('Stopped on proposal, review or verification error')


def interactive_review(prepared):
    print(json.dumps(prepared, indent=2), flush=True)
    print('Inspect ALL baseline and candidate files. This is not a sandbox.', flush=True)
    try:
        return input('Type exact review_sha256 to run tests, or Enter to stop: ').strip()
    except (EOFError, KeyboardInterrupt):
        return None
