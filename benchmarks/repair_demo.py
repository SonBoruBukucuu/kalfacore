"""Exercise the full local repair loop with an explicit review each time."""
import argparse
import json
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import repair_loop
import server
from benchmarks.review_demo import SOURCES, TASK

# Deliberately flawed, handwritten initial candidate. Test seed only, not a model result.
SEED = {
    'inventory.py': '''def reserve(stock, quantity):
    if type(stock) is not int or type(quantity) is not int or stock < 0 or quantity < 0:
        raise ValueError("invalid inventory")
    if quantity > stock:
        raise ValueError("insufficient stock")
    return stock - quantity
''',
    'order.py': '''from inventory import reserve

def fulfill(stock, quantity, unit_price):
    if type(unit_price) is not int or unit_price < 0:
        raise ValueError("invalid price")
    remaining = reserve(stock, quantity)
    return {"remaining": remaining, "total": unit_price}
'''
}


def seeded_proposal(specs, task):
    response = {'choices': [{'message': {'content': json.dumps({'files': SEED})}, 'finish_reason': 'stop'}]}
    # Isolated demo metrics only; restore actual loopback API before any repair.
    with patch.object(server, 'api', return_value=response):
        return server.propose_package(specs, task)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', required=True, help='Authorize local generation and reviewed tests')
    parser.add_argument('--seed-failure', action='store_true', help='Use known handwritten initial failure; repairs are live')
    args = parser.parse_args()
    directory = ROOT / '.localcrew' / 'repair_demos' / uuid.uuid4().hex[:12]
    original = directory / 'original'
    original.mkdir(parents=True)
    for name, content in SOURCES.items():
        (original / name).write_bytes(content.encode('utf-8'))
    server.ROOT = str(original)
    server.METRICS = directory / 'local-metrics.jsonl'
    print('Run:', directory, flush=True)
    print('Initial candidate:', 'handwritten seeded failure (NOT a model call)' if args.seed_failure else 'live local model', flush=True)
    report = repair_loop.run(original, [{'path': n, 'action': 'edit'} for n in ('inventory.py', 'order.py')],
                             TASK, ['test_inventory.py'], [], 12, directory / 'reviews',
                             reviewer=repair_loop.interactive_review,
                             initial_proposer=seeded_proposal if args.seed_failure else None)
    report['initial_candidate'] = 'handwritten_seed' if args.seed_failure else 'live_local'
    report['live_calls_started'] = report['repairs_started'] + (0 if args.seed_failure else 1)
    (directory / 'summary.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2), flush=True)
    return 0 if report['status'] == 'verified_staged' else 1


if __name__ == '__main__':
    raise SystemExit(main())
