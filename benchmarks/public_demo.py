"""Small, repeatable KalfaCore demo using an existing reviewed synthetic fixture.

Default: two disclosed canned responses, real independent tests, no network.
--live: actual loopback proposals and eligible repairs, at most three calls.
--live --seed-failure: handwritten first proposal, at most two live repairs.
No source application, cloud comparison, or general-purpose code sandbox.
"""
import argparse
import json
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import project_review as review
import repair_loop
import server
from benchmarks import report_pilot, smart_repair_probe


CORRECT = '''def basis_change(before, after):
    if type(before) is not int or type(after) is not int or before < 0 or after < 0:
        raise ValueError
    if before == 0:
        return None
    return (before - after) * 10000 // before
'''


def response(code):
    # No fictional token counts: these are handwritten replay responses.
    return {'choices': [{'message': {'content': json.dumps({'files': {'basis_change.py': code}})},
                         'finish_reason': 'stop'}]}


def execute(directory, *, live=False, seed_failure=False):
    """Execute only the shipped fixture, never arbitrary user-selected paths/tasks."""
    fixture = server.storage_directory(report_pilot.FIXTURE)
    request = fixture / 'request.json'
    server.plain_entry(request)
    with request.open('rb') as handle:
        raw = handle.read(65537)
    if len(raw) > 65536:
        raise ValueError('Fixture catalog exceeds limit')
    catalog = json.loads(raw.decode('utf-8-sig'))['catalog']
    trusted = {'test_basis_change.py': review.read(fixture, 'test_basis_change.py')}
    hints = {k: v for k, v in catalog['repair_hints'].items() if k.startswith('test_basis_change.')}
    # Fail closed on an unavailable model, without a retry or remote fallback.
    if live:
        available = server.api('/models')
        if not any(row.get('id') == server.MODEL for row in available.get('data', [])):
            raise ValueError('Configured local model not listed')
    directory = server.storage_directory(directory.parent, create=True) / directory.name
    directory.mkdir(exist_ok=False)
    original = directory / 'original'
    original.mkdir()
    files = {n: review.read(fixture, n) for n in report_pilot.SIGNATURES}
    files.update(trusted)
    for name, raw in files.items():
        (original / name).write_bytes(raw)
    records = []
    start = time.monotonic()
    mode = 'live_seeded' if live and seed_failure else 'live' if live else 'offline_replay'
    print('Mode:', mode, flush=True)
    print('Task: implement exact integer usage-change calculation with input validation.', flush=True)
    print('Independent verification: five existing unittest methods.', flush=True)
    print('Initial proposal:', 'local model' if mode == 'live' else 'handwritten failing seed', flush=True)
    print('Results:', directory, flush=True)
    generation_attempts = 0
    original_api = server.api

    def counted_api(route, payload=None):
        nonlocal generation_attempts
        if route == '/chat/completions':
            generation_attempts += 1
        return original_api(route, payload)

    def run(initial=None):
        return repair_loop.run(original, [{'path': 'basis_change.py', 'action': 'edit'}],
                               catalog['requirements']['basis_change.py'], list(trusted),
                               [n for n in report_pilot.SIGNATURES if n != 'basis_change.py'],
                               5, directory / 'execution', reviewer=report_pilot.make_reviewer(trusted, records),
                               max_repairs=2, repair_hints=hints, initial_proposer=initial)

    with patch.object(server, 'ROOT', str(original)), patch.object(server, 'METRICS', directory / 'metrics.jsonl'), patch.object(server, 'PACKAGES', {}):
        if live:
            with patch.object(server, 'api', side_effect=counted_api):
                result = run(smart_repair_probe.seed_proposal if seed_failure else None)
        else:
            with patch.object(server, 'api', side_effect=[response(smart_repair_probe.SEED), response(CORRECT)]) as mock:
                result = run()
                simulated_calls = mock.call_count

    summary = {'mode': mode, 'model': server.MODEL if live else None,
               'status': result['status'], 'applied': result['applied'],
               'cloud_calls': 0, 'simulated_proposals': simulated_calls if not live else int(seed_failure),
               'live_generation_attempts_started': generation_attempts,
               'originals_unchanged': all(review.read(original, n) == raw for n, raw in files.items()),
               'elapsed_seconds': round(time.monotonic() - start, 2), 'attempts': []}
    for index, row in enumerate(result['attempts']):
        verification = row.get('verification', {}).get('candidate', {})
        source = 'handwritten' if not live or (seed_failure and index == 0) else 'local_model'
        item = {'attempt': index + 1, 'source': source, 'status': row['status'],
                'tests': verification.get('tests'), 'failures': verification.get('failures'),
                'errors': verification.get('errors'), 'reviewed_repair_hints': row.get('matching_reviewed_hints', 0)}
        if source == 'local_model':
            item.update({k: row.get(k) for k in ('prompt_tokens', 'completion_tokens', 'elapsed_seconds')})
        summary['attempts'].append(item)
        print('Attempt {} [{}]: {} | tests={} failures={} errors={} | matching hints={}'.format(
            item['attempt'], source, item['status'], item['tests'], item['failures'], item['errors'],
            item['reviewed_repair_hints']), flush=True)
    if 'reason' in result:
        summary['reason'] = result['reason']
    summary['staged'] = result.get('stage', {}).get('staged') is True
    summary['passed'] = (result['status'] == 'verified_staged' and summary['staged'] and
                         summary['originals_unchanged'] and not summary['applied'])
    (directory / 'demo-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=2), flush=True)
    print('Evidence:', directory / 'demo-summary.json', flush=True)
    print('This is a correctness demonstration, not a cloud-token savings benchmark.', flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Authorize up to three local generation attempts')
    parser.add_argument('--seed-failure', action='store_true', help='With --live, use a disclosed handwritten initial failure')
    args = parser.parse_args()
    if args.seed_failure and not args.live:
        parser.error('--seed-failure requires --live; offline mode already uses a handwritten seed')
    directory = ROOT / '.localcrew' / 'public_demos' / uuid.uuid4().hex[:12]
    try:
        summary = execute(directory, live=args.live, seed_failure=args.seed_failure)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Do not print endpoint credentials, provider errors or untrusted response text.
        print('Stopped:', type(exc).__name__, '| Check the configured local endpoint and fixture.', file=sys.stderr)
        return 1
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
