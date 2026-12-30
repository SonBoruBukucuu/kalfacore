import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks import report_pair as b
from test_scale_pair import response


GOOD={
    'uncached.py':'def uncached(input_count,cached_count):\n    if type(input_count) is not int or type(cached_count) is not int or not 0<=cached_count<=input_count:\n        raise ValueError\n    return input_count-cached_count\n',
    'raw_total.py':'def raw_total(input_count,output_count):\n    if type(input_count) is not int or type(output_count) is not int or input_count<0 or output_count<0:\n        raise ValueError\n    return input_count+output_count\n',
    'basis_change.py':'def basis_change(before,after):\n    if type(before) is not int or type(after) is not int or before<0 or after<0:\n        raise ValueError\n    return (before-after)*10000//before if before else None\n',
    'verified_pair.py':'def verified_pair(baseline_ok,hybrid_ok,equivalent):\n    if type(baseline_ok) is not bool or type(hybrid_ok) is not bool or type(equivalent) is not bool:\n        raise ValueError\n    return baseline_ok and hybrid_ok and equivalent\n',
    'direction.py':"def direction(cached_delta,uncached_delta,output_delta,verified):\n    if type(cached_delta) is not int or type(uncached_delta) is not int or type(output_delta) is not int or type(verified) is not bool:\n        raise ValueError\n    if not verified:\n        return 'unverified'\n    if cached_delta==uncached_delta==output_delta==0:\n        return 'equal'\n    if cached_delta>=0 and uncached_delta>=0 and output_delta>=0:\n        return 'lower'\n    if cached_delta<=0 and uncached_delta<=0 and output_delta<=0:\n        return 'higher'\n    return 'mixed'\n",
    'usage_report.py':'''from uncached import uncached
from raw_total import raw_total
from basis_change import basis_change
from verified_pair import verified_pair
from direction import direction
def usage_report(b_input,b_cached,b_output,h_input,h_cached,h_output,baseline_ok,hybrid_ok,equivalent):
    bt=raw_total(b_input,b_output)
    ht=raw_total(h_input,h_output)
    bu=uncached(b_input,b_cached)
    hu=uncached(h_input,h_cached)
    ok=verified_pair(baseline_ok,hybrid_ok,equivalent)
    return {'baseline_total':bt,'hybrid_total':ht,'baseline_uncached':bu,'hybrid_uncached':hu,'raw_savings_bp':basis_change(bt,ht),'cached_savings_bp':basis_change(b_cached,h_cached),'uncached_savings_bp':basis_change(bu,hu),'output_savings_bp':basis_change(b_output,h_output),'verified':ok,'direction':direction(b_cached-h_cached,bu-hu,b_output-h_output,ok)}
'''
}


class ReportPairTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def fake_cloud(self, *, changed=False, mcp=False):
        real_run=subprocess.run
        def run(args,**kwargs):
            if args[0]!='fake-codex':
                return real_run(args,**kwargs)
            work=Path(kwargs['cwd'])
            if work.name=='baseline':
                (work/'solution.json').write_text(json.dumps({'files':GOOD}),encoding='utf-8')
            else:
                (work/'plan.json').write_text(json.dumps({'groups':[['uncached.py','raw_total.py'],['basis_change.py','verified_pair.py'],['direction.py','usage_report.py']]}),encoding='utf-8')
            if changed:
                (work/'test_uncached.py').write_text('changed')
            if mcp:
                kwargs['stdout'].write(json.dumps({'type':'item.completed','item':{'type':'mcp_tool_call'}}).encode()+b'\n')
            kwargs['stdout'].write(json.dumps({'type':'turn.completed','usage':{'input_tokens':100,'cached_input_tokens':80,'output_tokens':10}}).encode()+b'\n')
            return subprocess.CompletedProcess(args,0)
        return run

    def test_both_arms_mocked_cloud_real_verification(self):
        with patch('subprocess.run',side_effect=self.fake_cloud()),patch('server.api') as api:
            baseline=b.case('fake-codex',self.root,'baseline',b.SAMPLE)
            self.assertTrue(baseline['accepted'],baseline.get('reason'))
            api.assert_not_called()
            api.side_effect=[response({n:GOOD[n] for n in group}) for group in
                   (['uncached.py','raw_total.py'],['basis_change.py','verified_pair.py'],['direction.py','usage_report.py'])]
            dag=b.case('fake-codex',self.root,'dag',b.SAMPLE)
        self.assertTrue(dag['accepted'],dag.get('reason'))
        self.assertEqual(api.call_count,3)
        self.assertEqual(baseline['test_methods'],30)
        self.assertEqual(dag['actual_sample'],baseline['actual_sample'])
        self.assertEqual(len(dag['local_jobs']),3)
        self.assertIsNotNone(b.compare({'baseline':baseline,'dag':dag}))
        self.assertIsNone(b.compare({'baseline':baseline,'dag':{**dag,'sample_sha256':'changed'}}))
        self.assertIsNone(b.compare({'baseline':baseline,'dag':{**dag,'fixture_sha256':'changed'}}))

    def test_missing_fingerprints_stop_comparison(self):
        self.assertIsNone(b.compare({'baseline':{},'dag':{}}))

    def test_changed_inputs_stop_before_model(self):
        with patch('subprocess.run',side_effect=self.fake_cloud(changed=True)),patch('server.api') as api:
            r=b.case('fake-codex',self.root,'dag',b.SAMPLE)
        self.assertFalse(r['accepted'])
        api.assert_not_called()

    def test_mcp_call_stops(self):
        with patch('subprocess.run',side_effect=self.fake_cloud(mcp=True)),patch('server.api') as api:
            r=b.case('fake-codex',self.root,'dag',b.SAMPLE)
        self.assertFalse(r['accepted'])
        api.assert_not_called()

    def test_forbidden_generator_stops_before_execution_or_repair(self):
        bad='def verified_pair(baseline_ok, hybrid_ok, equivalent):\n    return all(x for x in (baseline_ok, hybrid_ok, equivalent))\n'
        with patch('subprocess.run',side_effect=self.fake_cloud()),patch('server.api') as api:
            api.side_effect=[response({n:GOOD[n] for n in ('uncached.py','raw_total.py')}),
                             response({'basis_change.py':GOOD['basis_change.py'],'verified_pair.py':bad})]
            r=b.case('fake-codex',self.root,'dag',b.SAMPLE)
        self.assertFalse(r['accepted'])
        self.assertEqual(api.call_count,2)
        self.assertEqual(r['dag']['execution']['tasks'][-1]['status'],'review_required')
        self.assertEqual(r['dag']['execution']['repairs_started'],0)
        self.assertFalse((self.root/'dag-execution'/'task-2-g2'/'attempt-0'/'candidate-tests.txt').exists())

    def test_restricted_syntax_reaches_every_local_task(self):
        work=self.root/'workspace'
        request,_=b.prepare(work)
        plan=b.project_pilot.assess(work,request)
        for task in plan['template']['manifest']['tasks']:
            for name in task['edits']:
                self.assertIn(request['catalog']['requirements'][name],task['task'])
            for phrase in ('all()', 'any()', 'generators', 'comprehensions'):
                self.assertIn(phrase,task['task'])

    def test_split_report_rejected_before_local_dispatch(self):
        work=self.root/'workspace'
        request,protected=b.prepare(work)
        brief={'groups':[['uncached.py','raw_total.py','basis_change.py'],['verified_pair.py','direction.py'],['usage_report.py']]}
        with patch('server.api') as api, self.assertRaisesRegex(ValueError,'context budget policy'):
            b.local_run(work,request,brief,protected,self.root/'candidate')
        api.assert_not_called()

    def test_no_fixed_grouping_or_hidden_tests_in_inputs(self):
        work=self.root/'workspace'
        request,protected=b.prepare(work)
        self.assertIn('repair_hints',request['catalog'])
        self.assertNotIn('groups',json.loads((work/'catalog.json').read_text()))
        self.assertNotIn('test_independent.py',protected)
        self.assertFalse((work/'request.json').exists())

    def test_invalid_solution_not_materialized(self):
        work=self.root/'workspace'
        request,protected=b.prepare(work)
        with self.assertRaises(ValueError):
            b.baseline_candidate(work,self.root/'candidate',{'files':{**GOOD,'extra.py':'pass'}},protected,request)
        self.assertFalse((self.root/'candidate').exists())
