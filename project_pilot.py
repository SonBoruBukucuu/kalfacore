"""Explicit, reviewed compact-project pilot. Dry run by default; never auto-apply."""
import argparse
import json
from pathlib import Path

import compact_plan
import project_dag
import project_review as review
import repair_loop
import smart_router


def assess(root, request):
    if not isinstance(request, dict) or 'routing' not in request:
        raise ValueError('Explicit routing metadata required')
    routing = smart_router.validate_task(request['routing'])
    decision = smart_router.decide(routing)
    report = {'route': decision, 'status': 'not_eligible', 'cloud_calls': 0,
              'local_calls': 0, 'applied': False}
    # A denied, failed, production or unsupported task never reads project files.
    if decision['route'] != 'dag_candidate':
        return report
    if set(request) != {'routing', 'catalog', 'brief'}:
        raise ValueError('Pilot requires the approved catalog and grouping brief')
    root = Path(root).resolve(strict=True)
    compiled = compact_plan.compile_plan(root, request['catalog'], request['brief'])
    manifest = compiled['manifest']
    if (len(manifest['sources']) != routing['batch_size']
            or not 3 <= len(manifest['tasks']) <= 6 or manifest['max_repairs'] > 2):
        raise ValueError('Actual scope exceeds the measured pilot shape')
    template = compiled['template']
    compact_plan.revalidate(root, request['catalog'], template)
    approval = review.fingerprint({'root': str(root), 'routing': routing, 'template': template})
    report.update(status='review_required', plan_sha256=approval, template=template,
                  order=compiled['order'], dependencies=compiled['dependencies'],
                  note='Experimental candidate only. Review requirements, trusted tests and every code snapshot. No savings guaranteed.')
    return report


def run(root, request, directory, approval, *, reviewer):
    report = assess(root, request)
    if report['status'] != 'review_required':
        return report
    if not isinstance(approval, str) or approval != report['plan_sha256']:
        raise ValueError('Missing or stale reviewed plan fingerprint')
    if not callable(reviewer):
        raise ValueError('Explicit per-candidate reviewer required')
    compiled = compact_plan.revalidate(root, request['catalog'], report['template'])
    # The established DAG pipeline still requires every candidate's separate review.
    result = project_dag.run(root, compiled['manifest'], directory, reviewer=reviewer,
                             repair_hints=compiled['template'].get('repair_hints'))
    return {'route': report['route'], 'plan_sha256': approval, 'status': result['status'],
            'cloud_calls': 0, 'applied': False, 'execution': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--run', action='store_true', help='Explicitly authorize local inference and individually approved tests')
    parser.add_argument('--approve', help='Exact plan_sha256 from reviewed dry run')
    parser.add_argument('--run-dir', type=Path, help='New disposable directory outside project root')
    args = parser.parse_args()
    if args.run and (not args.approve or not args.run_dir):
        parser.error('--run requires --approve and --run-dir')
    if not args.run and (args.approve or args.run_dir):
        parser.error('--approve and --run-dir require --run')
    try:
        with args.manifest.open('rb') as handle:
            raw = handle.read(smart_router.MAX_MANIFEST_BYTES + 1)
        if len(raw) > smart_router.MAX_MANIFEST_BYTES:
            raise ValueError('Manifest too large')
        request = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=smart_router.unique_object,
                             parse_constant=smart_router.invalid_constant)
        if args.run:
            report = run(args.root, request, args.run_dir, args.approve, reviewer=repair_loop.interactive_review)
        else:
            report = assess(args.root, request)
        print(json.dumps(report, indent=2), flush=True)
        return 0 if report['status'] in {'review_required', 'verified_project_candidate'} else 1
    except (ValueError, OSError, KeyError, TypeError, SyntaxError, RecursionError) as exc:
        print('Pilot stopped: ' + type(exc).__name__, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
