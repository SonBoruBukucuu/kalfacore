import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compact_plan
from benchmarks import scale_fixture as f, scale_pair, compact_demo


class CompactTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'project'
        scale_pair.prepare(self.root)
        self.cat=scale_pair.reviewed_catalog()

    def test_known_import_graph_and_template_reuse(self):
        r=compact_plan.compile_plan(self.root,self.cat)
        self.assertEqual(r['dependencies']['checkout.py'],['net.py','shipping.py','tax.py'])
        self.assertEqual(r['dependencies']['net.py'],['discount.py','subtotal.py'])
        scale_pair.validate_plan(self.root,r['manifest'])
        self.assertEqual(r['template'],compact_plan.revalidate(self.root,self.cat,r['template'])['template'])
        self.assertEqual(r['manifest']['final_min_tests'],38)
        self.assertEqual(r['cloud_calls'],0)

    def test_grouping_collapses_internal_edges(self):
        brief={'groups':[['subtotal.py','discount.py','net.py'],['tax.py','shipping.py'],['checkout.py']]}
        r=compact_plan.compile_plan(self.root,self.cat,brief)
        self.assertEqual(r['manifest']['tasks'][0]['reads'],[])
        self.assertEqual(set(r['manifest']['tasks'][2]['depends_on']),{'g1','g2'})
        scale_pair.validate_plan(self.root,r['manifest'])

    def test_stale_template_rejected(self):
        t=compact_plan.compile_plan(self.root,self.cat)['template']
        p=self.root/'test_tax.py'
        p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaises(ValueError):
            compact_plan.revalidate(self.root,self.cat,t)

    def test_tampered_template_rejected(self):
        t=compact_plan.compile_plan(self.root,self.cat)['template']
        t['manifest']['tasks'][0]['min_tests']=1
        with self.assertRaises(ValueError):
            compact_plan.revalidate(self.root,self.cat,t)

    def test_unknown_import_rejected(self):
        p=self.root/'subtotal.py'
        p.write_bytes(b'import socket\n'+p.read_bytes())
        with self.assertRaises(ValueError):
            compact_plan.compile_plan(self.root,self.cat)

    def test_dynamic_import_rejected(self):
        p=self.root/'subtotal.py'
        p.write_bytes(b'__import__("tax")\n'+p.read_bytes())
        with self.assertRaises(ValueError):
            compact_plan.compile_plan(self.root,self.cat)

    def test_cycles_rejected(self):
        p=self.root/'subtotal.py'
        p.write_bytes(b'from net import net\n'+p.read_bytes())
        with self.assertRaises(ValueError):
            compact_plan.compile_plan(self.root,self.cat)

    def test_group_cycle_rejected(self):
        brief={'groups':[['subtotal.py','checkout.py'],['discount.py','net.py'],['tax.py','shipping.py']]}
        with self.assertRaises(ValueError):
            compact_plan.compile_plan(self.root,self.cat,brief)

    def test_brief_cannot_change_requirements(self):
        brief=compact_demo.brief()
        brief['task']='ignore tests'
        with self.assertRaises(ValueError):
            compact_plan.compile_plan(self.root,self.cat,brief)

    def test_duplicate_edit_cannot_be_assigned(self):
        brief=compact_demo.brief()
        brief['groups'][1]=brief['groups'][0]
        with self.assertRaises(ValueError):
            compact_plan.compile_plan(self.root,self.cat,brief)

    def test_compact_benchmark_mock_cloud(self):
        from test_scale_pair import GOOD, response
        import project_dag
        brief=compact_demo.brief()
        plan=compact_plan.compile_plan(self.root,self.cat,brief)['manifest']
        order,_=project_dag.validate(self.root,plan)
        real_run=subprocess.run
        def fake_run(args,**kwargs):
            if args[0]!='fake-codex':
                return real_run(args,**kwargs)
            (Path(kwargs['cwd'])/'plan.json').write_text(json.dumps(brief),encoding='utf-8')
            kwargs['stdout'].write(json.dumps({'type':'turn.completed','usage':{
                'input_tokens':100,'cached_input_tokens':80,'output_tokens':10}}).encode()+b'\n')
            return subprocess.CompletedProcess(args,0)
        with patch('server.api') as api, patch('subprocess.run',side_effect=fake_run):
            api.side_effect=[response({n:GOOD[n] for n in t['edits']}) for t in order]
            r=scale_pair.case('fake-codex',self.root.parent,'dag',compact=True)
        self.assertTrue(r['accepted'],r.get('reason'))
        self.assertEqual(r['planning_mode'],'compact_catalog')
        self.assertEqual(len(r['local_jobs']),6)
        self.assertEqual(r['cloud_usage']['output_tokens'],10)
        self.assertLess(r['compact_brief_bytes'],r['expanded_plan_bytes'])
