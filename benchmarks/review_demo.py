"""Local-only demonstration: existing tests, preview first, separate reviewed execution."""
import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import project_review
import server

SOURCES = {
    'inventory.py': 'def reserve(stock, quantity):\n    return stock - quantity\n',
    'order.py': 'from inventory import reserve\n\ndef fulfill(stock, quantity, unit_price):\n    remaining = reserve(stock, quantity)\n    return {"remaining": remaining, "total": unit_price}\n',
    'test_inventory.py': '''import unittest
from inventory import reserve
from order import fulfill

class InventoryTests(unittest.TestCase):
    def test_reserve(self):
        self.assertEqual(reserve(10, 3), 7)
    def test_empty(self):
        self.assertEqual(reserve(0, 0), 0)
    def test_exact(self):
        self.assertEqual(reserve(3, 3), 0)
    def test_insufficient(self):
        with self.assertRaises(ValueError):
            reserve(2, 3)
    def test_invalid_quantity(self):
        for value in (-1, 1.5, True, '1', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reserve(5, value)
    def test_invalid_stock(self):
        for value in (-1, 1.5, False, '1', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reserve(value, 0)
    def test_fulfill(self):
        self.assertEqual(fulfill(10, 3, 125), {'remaining': 7, 'total': 375})
    def test_zero_quantity(self):
        self.assertEqual(fulfill(0, 0, 125), {'remaining': 0, 'total': 0})
    def test_large_integer(self):
        self.assertEqual(fulfill(10**30, 3, 10**30), {'remaining': 10**30-3, 'total': 3*10**30})
    def test_invalid_price(self):
        for value in (-1, False, 1.5, '1', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                fulfill(4, 2, value)
    def test_order_rejects_insufficient(self):
        with self.assertRaises(ValueError):
            fulfill(2, 3, 10)
    def test_order_rejects_invalid_quantity(self):
        with self.assertRaises(ValueError):
            fulfill(2, True, 10)
'''
}
TASK = ('Implement inventory.py reserve(stock, quantity) and order.py fulfill(stock, quantity, unit_price). '
        'All arguments must be exact nonnegative Python integers (reject bool and other types with ValueError). '
        'reserve rejects quantity exceeding stock with ValueError; otherwise return stock minus quantity. '
        'fulfill validates unit_price, calls reserve to validate stock and quantity and compute remaining, '
        'and returns exactly {"remaining": remaining, "total": quantity * unit_price}. '
        'Use integer arithmetic, preserve signatures and existing import. No additional imports, no file access or other effects.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true', required=True, help='Authorize one local generation, not candidate execution')
    args = parser.parse_args()
    directory = ROOT / '.localcrew' / 'project_reviews' / uuid.uuid4().hex[:12]
    original = directory / 'original'
    original.mkdir(parents=True)
    for name, content in SOURCES.items():
        (original / name).write_bytes(content.encode('utf-8'))
    server.ROOT = str(original)
    server.METRICS = directory / 'local-metrics.jsonl'
    result = server.propose_package([{'path': n, 'action': 'edit'} for n in ('inventory.py', 'order.py')], TASK)
    meta = {k: result.get(k) for k in ('job_id', 'proposal_valid', 'elapsed_seconds', 'prompt_tokens', 'completion_tokens', 'finish_reason')}
    print(json.dumps(meta, indent=2), flush=True)
    if not result.get('proposal_valid') or result['job_id'] not in server.PACKAGES:
        print('Stopped: no valid changed proposal'); return 1
    manifest = {'sources': ['inventory.py', 'order.py'], 'tests': ['test_inventory.py'], 'support': [],
                'changes': project_review.package_changes(server.PACKAGES[result['job_id']]), 'min_tests': 12}
    report = project_review.prepare(original, manifest, directory / 'review')
    (directory / 'generation.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2), flush=True)
    print('Inspect both source snapshots and the independent test file before verification.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
