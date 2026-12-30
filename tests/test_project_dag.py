import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import project_dag
import server
from benchmarks.dag_demo import FILES, MANIFEST


def response(files):
    return {'choices': [{'message': {'content': json.dumps({'files': files})}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 5}}


GOOD = [
    response({'tax.py': 'def tax(amount, rate):\n    if type(amount) is not int or type(rate) is not int or amount < 0 or not 0 <= rate <= 100:\n        raise ValueError("bad")\n    return amount*rate//100\n'}),
    response({'shipping.py': 'def shipping(amount, express=False):\n    if type(amount) is not int or amount < 0 or type(express) is not bool:\n        raise ValueError("bad")\n    return (500 if amount < 5000 else 0)+(900 if express else 0)\n'}),
    response({'invoice.py': 'from tax import tax\nfrom shipping import shipping\ndef invoice(amount, rate, express=False):\n    t=tax(amount,rate)\n    s=shipping(amount,express)\n    return {"amount":amount,"tax":t,"shipping":s,"total":amount+t+s}\n'})
]


class DAGTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name) / 'original'
        self.root.mkdir()
        self.directory = Path(t.name) / 'run'
        for n, raw in FILES.items():
            (self.root/n).write_bytes(raw.encode())
        self.manifest = copy.deepcopy(MANIFEST)

    def run_dag(self, reviewer=lambda p: p['review_sha256']):
        return project_dag.run(self.root,self.manifest,self.directory,reviewer=reviewer)

    @patch('server.api')
    def test_order_context_and_final_tests(self, api):
        api.side_effect = GOOD
        approvals = []
        def reviewer(p):
            approvals.append(p['task'])
            return p['review_sha256']
        result=self.run_dag(reviewer)
        self.assertEqual(result['status'], 'verified_project_candidate')
        self.assertEqual(approvals, ['tax','shipping','invoice','final_integration'])
        self.assertEqual(result['final']['candidate']['tests'],16)
        self.assertEqual(result['local_input_tokens'],30)
        self.assertEqual(api.call_count,3)
        prompt=api.call_args.args[1]['messages'][0]['content']
        self.assertIn('Read-only dependency context',prompt)
        self.assertIn('return amount*rate//100',prompt)
        self.assertNotIn('self.assertEqual',prompt)
        self.assertTrue(result['originals_unchanged'])

    @patch('server.api')
    def test_dependencies_block_after_failed_task(self, api):
        self.manifest['max_repairs']=0
        api.return_value=response({'tax.py':'def tax(amount,rate):\n    return 1\n'})
        r=self.run_dag()
        self.assertEqual(r['status'],'stopped')
        self.assertEqual(api.call_count,1)
        self.assertNotIn('candidate',r)

    @patch('server.api')
    def test_cycle_rejected_before_generation(self, api):
        self.manifest['tasks'][1]['depends_on']=['invoice']
        with self.assertRaises(ValueError):
            self.run_dag()
        api.assert_not_called()
        self.assertFalse(self.directory.exists())

    @patch('server.api')
    def test_overlapping_edits_rejected(self, api):
        self.manifest['tasks'][2]['edits']=['tax.py']
        with self.assertRaises(ValueError):
            self.run_dag()
        api.assert_not_called()

    @patch('server.api')
    def test_missing_read_dependency_rejected(self, api):
        self.manifest['tasks'][0]['depends_on']=['tax']
        with self.assertRaises(ValueError):
            self.run_dag()
        api.assert_not_called()

    @patch('server.api')
    def test_test_file_not_editable(self, api):
        self.manifest['tasks'][0]['edits']=['test_invoice.py']
        with self.assertRaises(ValueError):
            self.run_dag()
        api.assert_not_called()

    @patch('server.api')
    def test_final_review_decline_not_verified(self, api):
        api.side_effect=GOOD
        r=self.run_dag(lambda p: None if p['task']=='final_integration' else p['review_sha256'])
        self.assertEqual(r['status'],'review_required')
        self.assertNotIn('candidate',r)

    @patch('server.api')
    def test_final_regression_rejected(self, api):
        api.side_effect=GOOD
        # Last task claims only upstream tax tests; broken last behavior escapes its task check.
        self.manifest['tasks'][0]['tests']=['test_tax.py']
        self.manifest['tasks'][0]['min_tests']=5
        api.side_effect=GOOD[:2]+[response({'invoice.py':'from tax import tax\nfrom shipping import shipping\ndef invoice(amount,rate,express=False):\n    return {}\n'})]
        r=self.run_dag()
        self.assertEqual(r['status'],'stopped')
        self.assertEqual(r['final']['status'],'candidate_failed')
        self.assertNotIn('candidate',r)

    @patch('server.api')
    def test_original_change_stops(self, api):
        api.side_effect=GOOD
        def reviewer(p):
            (self.root/'test_invoice.py').write_text('changed')
            return p['review_sha256']
        r=self.run_dag(reviewer)
        self.assertEqual(r['status'],'stopped')
        self.assertFalse(r['originals_unchanged'])
        self.assertEqual(api.call_count,1)
