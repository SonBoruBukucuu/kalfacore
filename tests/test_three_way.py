import copy
import json
import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks import three_way as bench
from benchmarks import dag_demo
from test_project_dag import GOOD


class ThreeWayTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.work=self.root/'candidate'
        bench.prepare(self.work)
        self.plan=copy.deepcopy(dag_demo.MANIFEST)
        self.plan['max_repairs']=1

    def good(self):
        for response in GOOD:
            for n,v in json.loads(response['choices'][0]['message']['content'])['files'].items():
                (self.work/n).write_bytes(v.encode())

    def test_same_external_oracle_passes_known_good(self):
        self.good()
        report=bench.evaluate(self.work,self.root/'eval')
        self.assertEqual(report['validation'],'pass')
        self.assertEqual(report['test_methods'],17)
        self.assertEqual(report['randomized_cases'],250)

    def test_modified_tests_fail(self):
        self.good()
        (self.work/'test_tax.py').write_text('import unittest')
        self.assertEqual(bench.evaluate(self.work,self.root/'eval')['validation'],'fail')

    def test_hidden_case_failure(self):
        self.good()
        p=self.work/'tax.py'
        s=p.read_text().replace('return amount*rate//100','return 0 if amount == 5001 else amount*rate//100')
        p.write_text(s)
        self.assertEqual(bench.evaluate(self.work,self.root/'eval')['validation'],'fail')

    def test_unsafe_source_is_rejected_before_execution(self):
        self.good()
        (self.work/'tax.py').write_text('def tax(amount, rate):\n    return open("file").read()\n')
        with patch('project_review.verify') as verify:
            self.assertEqual(bench.evaluate(self.work,self.root/'eval')['validation'],'fail')
            verify.assert_not_called()

    def test_plan_requires_correct_owned_tests_and_dependencies(self):
        bench.valid_plan(self.work,self.plan)
        self.plan['tasks'][0]['tests']=['test_tax.py']
        with self.assertRaises(ValueError):
            bench.valid_plan(self.work,self.plan)

    def test_usage_requires_all_accepted_and_valid_cache_counts(self):
        reports={m:{'accepted':True,'cloud_usage':{'input_tokens':120,'cached_input_tokens':100,'output_tokens':10}} for m in bench.MODES}
        self.assertEqual(bench.counts(reports)['counts']['dag']['uncached_input'],20)
        reports['mcp']['accepted']=False
        self.assertIsNone(bench.counts(reports))
        reports['mcp']['accepted']=True
        reports['mcp']['cloud_usage']['cached_input_tokens']=121
        self.assertIsNone(bench.counts(reports))


    def test_planner_cloud_turn_and_local_work_both_measured(self):
        real_run=subprocess.run
        def fake(args, **kwargs):
            if args[0]!='fake-codex':
                return real_run(args,**kwargs)
            work=Path(kwargs['cwd'])
            (work/'plan.json').write_text(json.dumps(self.plan),encoding='utf-8')
            kwargs['stdout'].write(b'{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":20,"output_tokens":30}}\n')
            self.assertIn('mcp_servers.localcrew.enabled=false',args)
            return subprocess.CompletedProcess(args,0)
        with patch('benchmarks.three_way.subprocess.run',side_effect=fake), patch('server.api',side_effect=GOOD):
            result=bench.cloud_case('fake-codex',self.root,'dag',None,None)
        self.assertTrue(result['accepted'])
        self.assertEqual(result['cloud_usage']['output_tokens'],30)
        self.assertEqual(len(result['local_jobs']),3)
        self.assertGreaterEqual(result['elapsed_seconds'],result['cloud_elapsed_seconds'])

    def test_failed_mcp_treatment_stops_before_evaluation(self):
        def fake(args, **kwargs):
            kwargs['stdout'].write(b'{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":20,"output_tokens":30}}\n')
            return subprocess.CompletedProcess(args,0)
        with patch('benchmarks.three_way.subprocess.run',side_effect=fake), patch('benchmarks.three_way.evaluate') as validate:
            result=bench.cloud_case('fake-codex',self.root,'mcp',None,None)
        self.assertFalse(result['accepted'])
        validate.assert_not_called()
