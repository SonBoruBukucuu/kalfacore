"""Route reviewed compact batches, verify each local artifact, never auto-call cloud or apply edits."""
import argparse
import ast
import hashlib
import json
import time
import uuid
from pathlib import Path

import local_queue
import record_worker
import server
import smart_router
import task_orchestrator


def normalize(value, mechanical):
    if not mechanical:
        return task_orchestrator.canonical(value)
    # Compare code structure without importing or executing any candidate code.
    return task_orchestrator.canonical({key: ast.dump(ast.parse(row['code'])) for key, row in value.items()})


def load_receipt(receipt, batch):
    if receipt.get('staged') is not True or receipt.get('structural_valid') is not True:
        raise ValueError('Invalid artifact receipt')
    folder = batch / 'artifacts'
    path = Path(receipt['artifact'])
    if folder.resolve() != folder or path.is_symlink():
        raise ValueError('Unexpected artifact location')
    path = path.resolve(strict=True)
    if path.parent != folder or not path.is_file() or path.suffix != '.json':
        raise ValueError('Unexpected artifact path')
    with path.open('rb') as handle:
        raw = handle.read(16001)
    if len(raw) > 16000 or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('Artifact changed or too large')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=smart_router.unique_object,
                      parse_constant=smart_router.invalid_constant)


def run(root, manifest, directory, *, runner=None):
    """Explicit local-only dispatch. An independent oracle is supplied by the caller."""
    if not isinstance(manifest, dict) or 'routing' not in manifest:
        raise ValueError('Expected a reviewed routing manifest')
    decision = smart_router.decide(manifest['routing'])
    report = {'route': decision, 'status': decision['route'], 'local_attempts': 0,
              'local_input_tokens': 0, 'local_output_tokens': 0, 'cloud_calls': 0, 'jobs': [],
              'note': 'Independent supplied-oracle verification only; no observed cloud savings.'}
    # No reads, dispatch, or directory creation after a parent/stop decision.
    if decision['route'] != 'local_candidate':
        return report
    if runner is None:
        report['status'] = 'runner_unavailable'
        return report
    if set(manifest) != {'routing', 'files', 'fields', 'task', 'expected'}:
        raise ValueError('Unexpected local manifest fields')
    route = smart_router.validate_task(manifest['routing'])
    mechanical = route['workload'] == 'mechanical_migration' and route['kind'] == 'code_edit'
    if mechanical and manifest['fields'] != ['code']:
        raise ValueError('Mechanical edits need the code field')
    if not mechanical and route['kind'] not in {'extraction', 'classification'}:
        raise ValueError('Unsupported batch task')
    root = Path(root).resolve(strict=True)
    directory = Path(directory).resolve()
    if directory.exists():
        raise FileExistsError('New run directory required')
    _, _, jobs, keys = record_worker.build_plan(root, manifest['files'], manifest['fields'], manifest['task'],
                                                'unused-' + uuid.uuid4().hex + '.json')
    expected = manifest['expected']
    if not isinstance(expected, dict) or set(expected) != keys or len(keys) != route['batch_size']:
        raise ValueError('Oracle or actual input size differs from routing declaration')
    # Freeze and validate every independent expected batch before any calls.
    oracles = []
    for job in jobs:
        batch_answer = {key: expected[key] for key in job['keys']}
        task_orchestrator.check_oracle(batch_answer, job)
        oracles.append(normalize(batch_answer, mechanical))
    directory.mkdir(parents=True, exist_ok=False)
    merged = {}
    start = time.monotonic()
    for i, (job, expected_value) in enumerate(zip(jobs, oracles), 1):
        batch = directory / f'batch-{i}'
        row = {'id': job['id'], 'status': 'error'}
        report['local_attempts'] += 1
        try:
            summary = runner([job], batch)
            if summary['attempted'] != 1 or len(summary['jobs']) != 1:
                raise ValueError('Unexpected worker result')
            worker_row = summary['jobs'][0]
            receipt = worker_row.get('receipt', {})
            for key, metric in (('prompt_tokens', 'local_input_tokens'), ('completion_tokens', 'local_output_tokens')):
                val = receipt.get(key)
                if type(val) is int and val >= 0:
                    report[metric] += val
            if worker_row['status'] != 'staged_unverified':
                raise ValueError('Worker or structural check failed')
            candidate = load_receipt(receipt, batch)
            task_orchestrator.check_oracle(candidate, job)
            if normalize(candidate, mechanical) != expected_value:
                row['status'] = 'oracle_fail'
            else:
                row['status'] = 'oracle_pass'
                merged.update(candidate)
        except Exception as exc:
            row['error_type'] = type(exc).__name__
        report['jobs'].append(row)
        if row['status'] != 'oracle_pass':
            break
    if len(report['jobs']) == len(jobs) and all(row['status'] == 'oracle_pass' for row in report['jobs']):
        raw = task_orchestrator.canonical(merged) + b'\n'
        with (directory / 'verified-candidate.json').open('xb') as handle:
            handle.write(raw)
        report.update(status='verified_candidate', records=len(merged), artifact=str(directory / 'verified-candidate.json'),
                      sha256=hashlib.sha256(raw).hexdigest())
    else:
        report['status'] = 'stopped'
    report['elapsed_seconds'] = round(time.monotonic()-start, 2)
    (directory / 'summary.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', required=True)
    p.add_argument('--manifest', required=True, help='Reviewed JSON within input root; never sent to model')
    p.add_argument('--run', action='store_true', help='Explicitly authorize local-only execution')
    args = p.parse_args()
    try:
        server.ROOT = str(Path(args.root).resolve(strict=True))
        manifest_path, raw = server.read_project_file(args.manifest, max_bytes=smart_router.MAX_MANIFEST_BYTES)
        manifest = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=smart_router.unique_object, parse_constant=smart_router.invalid_constant)
        decision = smart_router.decide(manifest['routing'])
        if not args.run or decision['route'] != 'local_candidate':
            print(json.dumps({'route': decision, 'local_attempts': 0, 'cloud_calls': 0}, indent=2))
            return 0
        # Never include the manifest/oracle itself in model input, even through an alias.
        for name in manifest['files']:
            path, _ = server.read_project_file(name)
            if path.samefile(manifest_path):
                raise ValueError('Manifest cannot be a model input')
        directory = Path(__file__).resolve().parent / '.localcrew' / 'routed_batches' / uuid.uuid4().hex[:12]
        result = run(args.root, manifest, directory, runner=local_queue.execute)
        print(json.dumps(result, indent=2), flush=True)
        return 0 if result['status'] == 'verified_candidate' else 1
    except (ValueError, OSError, TypeError, KeyError, SyntaxError) as exc:
        p.exit(1, f'Routed batch stopped: {type(exc).__name__}\n')


if __name__ == '__main__':
    raise SystemExit(main())
