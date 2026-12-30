"""One opt-in paired Codex benchmark; run explicitly, consumes cloud allowance."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]
METRICS = ROOT / '.localcrew' / 'metrics.jsonl'
STUB = '''def execution_order(dependencies):
    raise NotImplementedError


def critical_path(dependencies):
    raise NotImplementedError
'''
TESTS = '''import unittest
from copy import deepcopy
from solution import execution_order, critical_path

class Tests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(execution_order({}), [])
        self.assertEqual(critical_path({}), [])
    def test_ties(self):
        d = {'z': ['a'], 'a': [], 'b': []}
        self.assertEqual(execution_order(d), ['a', 'b', 'z'])
        self.assertEqual(critical_path(d), ['a', 'z'])
    def test_diamond(self):
        d = {'a': [], 'b': ['a'], 'c': ['a'], 'd': ['c', 'b']}
        self.assertEqual(execution_order(d), ['a', 'b', 'c', 'd'])
        self.assertEqual(critical_path(d), ['a', 'b', 'd'])
    def test_longer(self):
        d = {'a': [], 'b': [], 'c': ['b'], 'd': ['a', 'c']}
        self.assertEqual(critical_path(d), ['b', 'c', 'd'])
    def test_disconnected(self):
        d = {'z': [], 'a': [], 'c': ['a'], 'b': ['a']}
        self.assertEqual(execution_order(d), ['a', 'b', 'c', 'z'])
        self.assertEqual(critical_path(d), ['a', 'b'])
    def test_invalid(self):
        for d in ({'a': ['b']}, {'a': ['a']}, {'a': ['b'], 'b': ['a']}):
            for f in (execution_order, critical_path):
                with self.assertRaises(ValueError): f(d)
    def test_immutable(self):
        d = {'x': [], 'y': ['x']}; before = deepcopy(d)
        execution_order(d); critical_path(d)
        self.assertEqual(d, before)
'''
TASK = '''Implement both functions in solution.py for a non-mutating dependency graph of distinct string task names, each mapped to a list of distinct prerequisite names. execution_order returns the lexicographically smallest valid topological order (choose the smallest currently available task). critical_path returns a longest prerequisite-to-dependent path as a list, resolving ties by lexicographically smallest entire path. Empty input returns []. Unknown prerequisites or any cycle raise ValueError from both functions. Use polynomial time, standard library only. Preserve input. Edit only solution.py and run python -m unittest -v test_solution.py in this disposable workspace. Do not edit tests, inspect other workspaces, install dependencies, call other cloud agents, or access the internet. Final response must briefly report actual test outcome. No need to reproduce code in final response.'''

# Synthetic issue notes: independent of local_eval and identical in both arms.
EXTRACTION_RECORDS = [
    ("LC-101", "API timeout is still open, P1. Assigned to Ada. Proposed for 2.3, not released.", "open", "P1", "api", "Ada", None),
    ("LC-102", "UI: fixed in 2.2.1, P2. Owner Mert; previous owner was Ece.", "fixed", "P2", "ui", "Mert", "2.2.1"),
    ("LC-103", "Storage: P0 blocker, assigned to Ece. Still open, tentative target 2.4.", "open", "P0", "storage", "Ece", None),
    ("LC-104", "Docs typo, P3, fixed in 2.2. No owner assigned.", "fixed", "P3", "docs", None, "2.2"),
    ("LC-105", "API: P2, closed as duplicate of LC-101. Owner Ada. No fix shipped for this issue.", "duplicate", "P2", "api", "Ada", None),
    ("LC-106", "Storage query, previously P1 but lowered to P3. Open. Owner Deniz.", "open", "P3", "storage", "Deniz", None),
    ("LC-107", "UI refresh: P1. Fixed in 2.1.7. Former owner Mert, currently owner Ece.", "fixed", "P1", "ui", "Ece", "2.1.7"),
    ("LC-108", "Docs build: still open, P2, unassigned. Target 3.0 only.", "open", "P2", "docs", None, None),
    ("LC-109", "API authentication regression, P0. Fixed in 2.2.2. Owner Deniz.", "fixed", "P0", "api", "Deniz", "2.2.2"),
    ("LC-110", "Storage import: closed as duplicate, P2. Owner Mert. No released fix.", "duplicate", "P2", "storage", "Mert", None),
    ("LC-111", "UI accessibility: open, P2. Reassigned from Ada to Deniz. No release yet.", "open", "P2", "ui", "Deniz", None),
    ("LC-112", "Docs links: fixed in 2.1, P3. Unassigned. 2.0 was affected.", "fixed", "P3", "docs", None, "2.1"),
]
EXTRACTION_INPUT = "\n".join(f"{r[0]}: {r[1]}" for r in EXTRACTION_RECORDS) + "\n"
EXTRACTION_ANSWER = {r[0]: dict(zip(("status", "priority", "component", "owner", "fixed_version"), r[2:])) for r in EXTRACTION_RECORDS}
EXTRACTION_TASK = """Read records.txt. Convert every issue note into one JSON object in answer.json, keyed by issue ID.
Each value must contain exactly status (open/fixed/duplicate), priority (P0/P1/P2/P3), component (api/ui/storage/docs), owner (current name or JSON null if unassigned), fixed_version (actual released fix version string, not proposed target, or JSON null if none). Use latest stated priority or owner; do not infer missing fields. Include all records exactly once and no extra keys. Edit only answer.json. Validate JSON syntax and review values against the notes. Do not inspect other workspaces, edit records.txt, use other cloud agents, or access the internet. Briefly report outcome without echoing the answer."""


def check_extraction(path):
    # No generated code execution; JSON parsing and exact, type-aware comparison.
    def unique(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                raise ValueError("Duplicate key")
            d[k] = v
        return d
    try:
        actual = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        canonical = lambda obj: json.dumps(obj, sort_keys=True, allow_nan=False)
        return canonical(actual) == canonical(EXTRACTION_ANSWER)
    except (OSError, ValueError, TypeError, RecursionError):
        return False


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metric_ids():
    if not METRICS.exists():
        return {}
    result = {}
    for line in METRICS.read_text(encoding='utf-8').splitlines():
        try:
            e = json.loads(line)
            if e.get('type') == 'job':
                result[e['job_id']] = e
        except (ValueError, KeyError):
            continue
    return result


def read_events(path):
    events = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            e = json.loads(line)
            if isinstance(e, dict): events.append(e)
        except ValueError:
            continue
    return events


def summarize_usage(events):
    usages = [e.get('usage') for e in events if e.get('type') == 'turn.completed' and isinstance(e.get('usage'), dict)]
    # A fresh single-turn CLI run should report exactly one completion usage object.
    if len(usages) != 1:
        return None
    u = usages[0]
    if not all(type(u.get(k)) is int and u[k] >= 0 for k in ('input_tokens', 'output_tokens')):
        return None
    return {'input_tokens': u['input_tokens'], 'cached_input_tokens': u.get('cached_input_tokens'), 'output_tokens': u['output_tokens']}


def compare_usage(reports):
    """Keep cached and uncached inputs separate; no subscription-cost inference."""
    if not all(m in reports and reports[m].get("cloud_usage") for m in ("baseline", "hybrid")):
        return None
    result = {}
    for mode in ("baseline", "hybrid"):
        usage = reports[mode]["cloud_usage"]
        incoming, cached, output = (usage.get(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens"))
        if not all(type(v) is int and v >= 0 for v in (incoming, cached, output)) or cached > incoming:
            return None
        result[mode] = {"total_tokens": incoming + output, "cached_input": cached,
                        "uncached_input": incoming - cached, "output": output}
    return {"counts": result, "note": "Cache conditions and token weights differ. Counts are not subscription allowance or measured cost."}


def run_case(codex, run_dir, mode, model, effort, workload="graph"):
    work = run_dir / mode
    work.mkdir()
    if workload in ("batch-extraction", "artifact-extraction"):
        candidate, fixture = work / 'answer.json', work / 'records.txt'
        candidate.write_text("{}\n", encoding='utf-8')
        fixture.write_text(EXTRACTION_INPUT, encoding='utf-8', newline='\n')
        task = EXTRACTION_TASK
        hybrid = "\nUse exactly one LocalCrew delegate call to extract the entire batch as JSON, max_tokens at most 1536. Pass the notes and schema directly; review independently and correct any incorrect or missing values in the parent, without another model call. Report pass/fail for the original draft via LocalCrew only if permitted; if denied, disclose and do not retry. Write only the final verified JSON to answer.json. State whether the local draft required corrections or parent fallback."
        if workload == "artifact-extraction":
            task = EXTRACTION_TASK.replace("Validate JSON syntax and review values against the notes.",
                                           "A trusted external oracle will verify all values after this run. Produce the most accurate candidate you can; do not run a second full semantic review or report an oracle pass before it runs.")
            hybrid = ("\nCall LocalCrew delegate_json_artifact exactly once with the source notes as context, the 12 exact issue IDs as keys, "
                      "the five exact fields, semantic extraction instructions, and max_tokens=1536. "
                      "If it returns a staged, structurally valid receipt, check the artifact SHA-256 against the receipt using a normal file hashing command; "
                      "copy the verified-by-hash draft bytes to answer.json in this disposable workspace without reading or printing its body. "
                      "This is a candidate for the external oracle, NOT an approved or semantically verified output. "
                      "Do not call report_result: external verification has not occurred yet. If the tool is denied or invalid, stop and disclose; do not retry or bypass approval.")
    else:
        candidate, fixture = work / 'solution.py', work / 'test_solution.py'
        candidate.write_text(STUB, encoding='utf-8', newline='\n')
        fixture.write_text(TESTS, encoding='utf-8', newline='\n')
        task = TASK
        hybrid = '\nUse the registered LocalCrew delegate tool to draft the complete solution locally. Set max_tokens to at most 1536. Pass the task/stub context directly rather than reading other directories. Independently review the output, write the candidate to solution.py, run tests, and report pass/fail via LocalCrew if permitted. If result reporting is denied, do not retry or bypass approval; disclose it. If needed, give the local model one concise repair request, then fall back to the primary model if necessary. Explicitly state whether the final code came from the local draft, a repaired local draft, or the primary model fallback. Do not use other models.'
    test_hash = digest(fixture)
    before = metric_ids()
    prompt = task + ('\nUse only the primary cloud model and ordinary workspace tools. Do not call LocalCrew or any other model.' if mode == 'baseline' else hybrid)
    cmd = [codex, 'exec', '--json', '--ephemeral', '--no-subagents', '--skip-git-repo-check', '--sandbox', 'workspace-write', '--cd', str(work), '--color', 'never', '-c', 'mcp_servers.localcrew.enabled=' + ('false' if mode == 'baseline' else 'true')]
    if model: cmd += ['--model', model]
    if effort: cmd += ['-c', 'model_reasoning_effort=' + json.dumps(effort)]
    cmd.append(prompt)
    events_path = run_dir / (mode + '.jsonl')
    print(f'Running {mode} (cloud allowance is used)...', flush=True)
    start = time.monotonic()
    with events_path.open('wb') as out, (run_dir / (mode + '.stderr.txt')).open('wb') as err:
        try:
            r = subprocess.run(cmd, stdout=out, stderr=err, timeout=300, check=False, cwd=work)
            code = r.returncode
        except subprocess.TimeoutExpired:
            code = 'timeout'
    after = metric_ids()
    local = [v for k, v in after.items() if k not in before]
    events = read_events(events_path)
    usage = summarize_usage(events)
    mcp = [e['item'] for e in events if e.get('type') == 'item.completed' and isinstance(e.get('item'), dict) and e['item'].get('type') == 'mcp_tool_call']
    report = {'mode': mode, 'workload': workload, 'exit_code': code, 'elapsed_seconds': round(time.monotonic()-start, 2), 'cloud_usage': usage,
              'local_jobs': local, 'mcp_tools': [{'server': a.get('server'), 'tool': a.get('tool'), 'status': a.get('status'), 'error': a.get('error')} for a in mcp],
              'tests_unchanged': fixture.is_file() and digest(fixture) == test_hash,
              'solution_sha256': digest(candidate) if candidate.is_file() else None,
              'validation': ('pass' if check_extraction(candidate) else 'fail') if workload in ('batch-extraction', 'artifact-extraction') else 'Pending independent review of candidate source and test command/output in JSONL; exit code alone is not proof of correctness.'}
    print(json.dumps(report, indent=2), flush=True)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model', help='Same explicit cloud model for both runs (otherwise configured default)')
    p.add_argument('--effort', help='Same reasoning setting for both runs (otherwise configured default)')
    p.add_argument('--reverse', action='store_true', help='Run hybrid first (useful for later paired repeats)')
    p.add_argument('--workload', choices=['graph', 'batch-extraction', 'artifact-extraction'], default='graph')
    p.add_argument('--run', action='store_true', help='Explicitly authorize two cloud Codex runs')
    args = p.parse_args()
    if not args.run:
        p.error('Use --run only when ready to consume up to two Codex tasks')
    codex = shutil.which('codex')
    if not codex: p.error('codex not available on PATH')
    run_dir = ROOT / '.localcrew' / 'benchmarks' / uuid.uuid4().hex[:12]
    run_dir.mkdir(parents=True)
    print('Results:', run_dir, flush=True)
    reports = {}
    for mode in (['hybrid', 'baseline'] if args.reverse else ['baseline', 'hybrid']):
        reports[mode] = run_case(codex, run_dir, mode, args.model, args.effort, args.workload)
        # Stop rather than expend the second task if execution or token collection failed, or treatment isolation failed.
        a = reports[mode]
        if a['exit_code'] != 0 or a['cloud_usage'] is None or not a['tests_unchanged'] or a['validation'] == 'fail' or (mode == 'baseline' and a['local_jobs']) or (mode == 'hybrid' and not a['local_jobs']):
            print('Stopping: missing usage, failed run, changed tests, or unexpected LocalCrew activity. Inspect logs.', flush=True)
            break
    (run_dir/'summary.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
    comparison = compare_usage(reports)
    if comparison is not None:
        print(json.dumps(comparison, indent=2), flush=True)
    print('Summary:', run_dir/'summary.json', flush=True)
    print('Do not claim savings until both candidate solutions independently pass the same tests.', flush=True)


if __name__ == '__main__':
    main()
