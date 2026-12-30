import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks import scale_pair as b, scale_fixture as f

GOOD={
'subtotal.py':'def subtotal(price,quantity):\n    if type(price) is not int or type(quantity) is not int or price<0 or quantity<0:\n        raise ValueError("invalid")\n    return price*quantity\n',
'discount.py':'def discount(amount,percent):\n    if type(amount) is not int or type(percent) is not int or amount<0 or not 0<=percent<=100:\n        raise ValueError("invalid")\n    return amount*percent//100\n',
'net.py':'from subtotal import subtotal\nfrom discount import discount\ndef net(price,quantity,percent):\n    a=subtotal(price,quantity)\n    return a-discount(a,percent)\n',
'tax.py':'def tax(amount,rate):\n    if type(amount) is not int or type(rate) is not int or amount<0 or not 0<=rate<=100:\n        raise ValueError("invalid")\n    return amount*rate//100\n',
'shipping.py':'def shipping(amount,express=False):\n    if type(amount) is not int or amount<0 or type(express) is not bool:\n        raise ValueError("invalid")\n    return (500 if amount<5000 else 0)+(900 if express else 0)\n',
'checkout.py':'from net import net\nfrom tax import tax\nfrom shipping import shipping\ndef checkout(price,quantity,percent,rate,express=False):\n    n=net(price,quantity,percent)\n    t=tax(n,rate)\n    s=shipping(n,express)\n    return {"net":n,"tax":t,"shipping":s,"total":n+t+s}\n'
}

def response(files):
    return {'choices':[{'message':{'content':json.dumps({'files':files})},'finish_reason':'stop'}],
            'usage':{'prompt_tokens':10,'completion_tokens':5}}

class ScaleTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.work=self.root/'candidate'
        b.prepare(self.work)
    def good(self):
        for n,s in GOOD.items():
            (self.work/n).write_bytes(s.encode())
    def test_evaluator_accepts_reference(self):
        self.good()
        r=b.evaluate(self.work,self.root/'eval')
        self.assertEqual(r['validation'],'pass')
        self.assertEqual(r['test_methods'],39)
        self.assertEqual(r['randomized_cases'],600)
    def test_extra_hidden_cases_detect_fault(self):
        self.good()
        p=self.work/'tax.py'
        p.write_text(p.read_text().replace('return amount*rate//100','return 0 if amount==5001 else amount*rate//100'))
        self.assertEqual(b.evaluate(self.work,self.root/'eval')['validation'],'fail')
    def test_modified_tests_rejected(self):
        self.good()
        (self.work/'test_tax.py').write_text('import unittest')
        self.assertEqual(b.evaluate(self.work,self.root/'eval')['validation'],'fail')
    def test_invalid_plan_rejected(self):
        plan=copy.deepcopy(f.PLAN)
        b.validate_plan(self.work,plan)
        plan['tasks'][-1]['depends_on']=[]
        with self.assertRaises(ValueError):
            b.validate_plan(self.work,plan)
    @patch('server.api')
    def test_six_stage_composition(self,api):
        # Expected stable topological order: independent prerequisites, net, checkout.
        order,_=__import__('project_dag').validate(self.work,f.PLAN)
        api.side_effect=[response({n:GOOD[n] for n in t['edits']}) for t in order]
        r=b.fresh_local(self.work,f.PLAN,self.root/'execution')
        self.assertEqual(r['status'],'verified_project_candidate')
        self.assertEqual(len(r['tasks']),6)
        self.assertEqual(api.call_count,6)
        self.assertEqual(b.evaluate(Path(r['candidate']),self.root/'eval')['validation'],'pass')
    def test_comparison_requires_both_acceptance(self):
        self.assertIsNone(b.compare({'baseline':{'accepted':True}}))
        r={m:{'accepted':True,'cloud_usage':{'input_tokens':100,'cached_input_tokens':20,'output_tokens':10}} for m in b.MODES}
        self.assertEqual(b.compare(r)['counts']['dag']['total_tokens'],110)
        r['dag']['accepted']=False
        self.assertIsNone(b.compare(r))
