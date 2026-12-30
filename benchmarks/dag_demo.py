"""Live local-only three-stage project demo, with separate review of each candidate."""
import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import project_dag
import repair_loop

FILES = {
'tax.py': 'def tax(amount, rate):\n    return 0\n',
'shipping.py': 'def shipping(amount, express=False):\n    return 500\n',
'invoice.py': 'from tax import tax\nfrom shipping import shipping\n\ndef invoice(amount, rate, express=False):\n    return {"amount": amount, "tax": 0, "shipping": 0, "total": amount}\n',
'test_tax.py': '''import unittest
from tax import tax
class DerivedInt(int):
    pass
class TaxTests(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(tax(1000, 18), 180)
    def test_floor_integer(self):
        self.assertEqual(tax(101, 18), 18)
    def test_large(self):
        self.assertEqual(tax(10**30+1, 19), (10**30+1)*19//100)
    def test_invalid_rate(self):
        for x in (-1, 101, True, 0.5, "5", None, DerivedInt(5)):
            with self.subTest(x=x), self.assertRaises(ValueError):
                tax(100, x)
    def test_invalid_amount(self):
        for x in (-1, False, 0.5, "5", None, DerivedInt(5)):
            with self.subTest(x=x), self.assertRaises(ValueError):
                tax(x, 5)
''',
'test_shipping.py': '''import unittest
from shipping import shipping
class DerivedInt(int):
    pass
class ShippingTests(unittest.TestCase):
    def test_regular(self):
        self.assertEqual(shipping(4999), 500)
    def test_free_threshold(self):
        self.assertEqual(shipping(5000), 0)
    def test_express(self):
        self.assertEqual(shipping(5000, True), 900)
        self.assertEqual(shipping(4999, True), 1400)
    def test_invalid_amount(self):
        for x in (-1, False, 0.5, "5", DerivedInt(5)):
            with self.subTest(x=x), self.assertRaises(ValueError):
                shipping(x)
    def test_invalid_express(self):
        for x in (1, 0, None, "yes"):
            with self.subTest(x=x), self.assertRaises(ValueError):
                shipping(100, x)
''',
'test_invoice.py': '''import unittest
from invoice import invoice
class InvoiceTests(unittest.TestCase):
    def test_regular(self):
        self.assertEqual(invoice(1000, 18), {"amount":1000,"tax":180,"shipping":500,"total":1680})
    def test_threshold_pre_tax(self):
        self.assertEqual(invoice(4999, 20), {"amount":4999,"tax":999,"shipping":500,"total":6498})
    def test_express(self):
        self.assertEqual(invoice(5000, 0, True), {"amount":5000,"tax":0,"shipping":900,"total":5900})
    def test_large(self):
        n=10**30+1
        self.assertEqual(invoice(n, 19), {"amount":n,"tax":n*19//100,"shipping":0,"total":n+n*19//100})
    def test_invalid_args(self):
        for args in ((True,0), (100,101), (100,5,1),(-1,0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                invoice(*args)
    def test_zero(self):
        self.assertEqual(invoice(0, 0), {"amount":0,"tax":0,"shipping":500,"total":500})
'''
}
MANIFEST = {
    'sources': ['tax.py','shipping.py','invoice.py'], 'tests': ['test_tax.py','test_shipping.py','test_invoice.py'],
    'support': [], 'final_min_tests': 16, 'max_repairs': 2,
    'tasks': [
        {'id': 'invoice', 'depends_on': ['tax', 'shipping'], 'edits': ['invoice.py'], 'reads': ['tax.py','shipping.py'],
         'tests': ['test_invoice.py'], 'min_tests': 6,
         'task': 'Implement invoice(amount, rate, express=False). Preserve imports and signature. Call tax(amount, rate) and shipping(amount, express) to validate and compute both values; shipping is based on the pre-tax amount. Return exactly amount, tax, shipping, total keys, with total = amount + tax + shipping. Integer cents only. No other imports or effects.'},
        {'id': 'tax', 'depends_on': [], 'edits': ['tax.py'], 'reads': [], 'tests': ['test_tax.py'], 'min_tests': 5,
         'task': 'Implement tax(amount, rate) using integer cents. Reject non-exact int (including bool and int subclasses; use type(x) is int), negative amount, or rate outside 0..100 with ValueError. Return floor(amount * rate / 100) using integer arithmetic. No imports or effects.'},
        {'id': 'shipping', 'depends_on': [], 'edits': ['shipping.py'], 'reads': [], 'tests': ['test_shipping.py'], 'min_tests': 5,
         'task': 'Implement shipping(amount, express=False). Amount must be exact nonnegative int (use type(amount) is int; reject bool and int subclasses); express must be bool, otherwise ValueError. Regular shipping is 500 cents if amount < 5000, else 0. Express adds 900 cents regardless of amount. No imports or effects.'}
    ]
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', required=True, help='Authorize local-only calls and individually reviewed tests')
    args = parser.parse_args()
    directory = ROOT / '.localcrew' / 'dag_demos' / uuid.uuid4().hex[:12]
    original = directory / 'original'
    original.mkdir(parents=True)
    for name, content in FILES.items():
        (original / name).write_bytes(content.encode('utf-8'))
    (directory / 'manifest.json').write_text(json.dumps(MANIFEST, indent=2), encoding='utf-8')
    print('Run:', directory, flush=True)
    result = project_dag.run(original, MANIFEST, directory / 'run', reviewer=repair_loop.interactive_review)
    print(json.dumps(result, indent=2), flush=True)
    return 0 if result['status'] == 'verified_project_candidate' else 1


if __name__ == '__main__':
    raise SystemExit(main())
