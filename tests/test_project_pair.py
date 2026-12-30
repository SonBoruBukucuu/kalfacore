import tempfile
import unittest
from pathlib import Path

from benchmarks import project_pair


class ProjectPairTests(unittest.TestCase):
    def test_independent_oracle_accepts_expected_functions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'project'
            project_pair.prepare(root)
            (root / 'pricing.py').write_text('def subtotal(items):\n    return sum(p*q for p,q in items)\n\ndef discounted_total(amount, percent=0):\n    if type(percent) is not int or not 0 <= percent <= 100:\n        raise ValueError("percent")\n    return amount - amount*percent//100\n', encoding='utf-8')
            (root / 'shipping.py').write_text('def shipping_fee(amount, has_items):\n    return 499 if has_items and amount < 5000 else 0\n', encoding='utf-8')
            (root / 'checkout.py').write_text('from pricing import subtotal, discounted_total\nfrom shipping import shipping_fee\ndef checkout(items, percent=0):\n    amount = subtotal(items)\n    net = discounted_total(amount, percent)\n    fee = shipping_fee(net, bool(items))\n    return {"subtotal": amount, "discount": amount-net, "shipping": fee, "total": net+fee}\n', encoding='utf-8')
            self.assertGreater(project_pair.oracle(root), 600)
            self.assertEqual(project_pair.verify(root)['validation'], 'pass')
            # A subtle cross-module error must not pass.
            text = (root / 'checkout.py').read_text(encoding='utf-8').replace('shipping_fee(net,', 'shipping_fee(amount,')
            (root / 'checkout.py').write_text(text, encoding='utf-8')
            self.assertEqual(project_pair.verify(root)['validation'], 'fail')

    def test_reject_unsafe_or_unexpected_code_without_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'project'
            project_pair.prepare(root)
            (root / 'shipping.py').write_text('def shipping_fee(amount, has_items):\n    return open("secret")\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                project_pair.restricted_load(root)
