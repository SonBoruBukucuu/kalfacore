"""Run one or both known fixtures through the new Router -> verified local batch pipeline."""
import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import local_queue
import routed_batch
from benchmarks import edit_fixture, lean_pair


def fixture(workload):
    mechanical = workload == 'mechanical-edit'
    expected = {k: {'code': pair[1]} for k, pair in edit_fixture.RECORDS.items()} if mechanical else lean_pair.EXPECTED
    return {'routing': {'id': workload, 'kind': 'code_edit' if mechanical else 'extraction', 'risk': 'low',
                        'check': 'exact_oracle', 'batch_size': len(expected), 'local_authorized': True, 'mode': 'experiment',
                        'workflow': 'compact_batch', 'workload': 'mechanical_migration' if mechanical else 'record_extraction',
                        'independent_units': True},
            'files': lean_pair.FILES, 'fields': edit_fixture.FIELDS if mechanical else lean_pair.FIELDS,
            'task': edit_fixture.RULES if mechanical else lean_pair.RULES, 'expected': expected}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', action='store_true', required=True, help='Authorize local-only model requests')
    p.add_argument('--workload', choices=('record-extraction', 'mechanical-edit', 'both'), default='both')
    args = p.parse_args()
    root = ROOT / '.localcrew' / 'routed_demos' / uuid.uuid4().hex[:12]
    root.mkdir(parents=True)
    reports = {}
    for workload in ('record-extraction', 'mechanical-edit') if args.workload == 'both' else (args.workload,):
        work = root / (workload + '-input')
        before = lean_pair.prepare(work, workload)
        run = root / workload
        result = routed_batch.run(work, fixture(workload), run, runner=local_queue.execute)
        result['inputs_unchanged'] = all(lean_pair.run_pair.digest(work / name) == digest for name, digest in before.items())
        reports[workload] = result
        print(json.dumps(result, indent=2), flush=True)
        if result['status'] != 'verified_candidate' or not result['inputs_unchanged']:
            break
    (root / 'summary.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
    print('Results:', root, flush=True)
    return 0 if len(reports) == (2 if args.workload == 'both' else 1) and all(r['status'] == 'verified_candidate' and r['inputs_unchanged'] for r in reports.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
