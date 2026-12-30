import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import project_pilot
import project_dag
import smart_router
from benchmarks import compact_demo, scale_pair
from test_scale_pair import GOOD, response


class ProjectPilotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'original'
        scale_pair.prepare(self.root)
        self.directory = self.root.parent / 'run'
        self.request = {'routing': {'id': 'pilot', 'kind': 'code_edit', 'risk': 'low',
                         'check': 'tests', 'batch_size': 6, 'mode': 'experiment',
                         'local_authorized': True, 'workflow': 'compact_dag',
                         'workload': 'bounded_python_project', 'catalog_reviewed': True},
                        'catalog': scale_pair.reviewed_catalog(), 'brief': compact_demo.brief()}

    def test_candidate_route_is_not_a_batch_dispatch(self):
        self.assertEqual(smart_router.decide(self.request['routing'])['route'], 'dag_candidate')
        for changes in ({'mode': 'production'}, {'check': 'none'}, {'catalog_reviewed': False},
                        {'local_authorized': False}, {'risk': 'high'}, {'batch_size': 5},
                        {'batch_size': 7}, {'independent_units': True}, {'kind': 'architecture'},
                        {'workflow': 'interactive_mcp'}):
            with self.subTest(changes=changes):
                req = copy.deepcopy(self.request)
                req['routing'].update(changes)
                with patch('compact_plan.compile_plan', side_effect=AssertionError('must not read')):
                    self.assertEqual(project_pilot.assess(self.root, req)['status'], 'not_eligible')

    def test_denial_and_failed_validation_stop(self):
        for outcome, route in (('blocked', 'stop'), ('failed', 'parent_review'), ('passed', 'complete')):
            self.request['routing']['outcome'] = outcome
            with patch('compact_plan.compile_plan', side_effect=AssertionError('must not read')):
                report = project_pilot.run(self.root, self.request, self.directory, '', reviewer=None)
            self.assertEqual(report['route']['route'], route)
            self.assertFalse(self.directory.exists())

    def test_dry_run_no_inference_or_writes(self):
        with patch('server.api', side_effect=AssertionError('no inference')):
            a = project_pilot.assess(self.root, self.request)
            b = project_pilot.assess(self.root, self.request)
        self.assertEqual(a['status'], 'review_required')
        self.assertEqual(a['plan_sha256'], b['plan_sha256'])
        self.assertEqual(a['local_calls'], 0)
        self.assertFalse(self.directory.exists())

    def test_approval_is_bound_to_inputs_and_routing(self):
        a = project_pilot.assess(self.root, self.request)
        with patch('project_dag.run', side_effect=AssertionError('must not dispatch')):
            with self.assertRaises(ValueError):
                project_pilot.run(self.root, self.request, self.directory, 'wrong', reviewer=lambda _: '')
            (self.root / 'test_tax.py').write_bytes((self.root / 'test_tax.py').read_bytes() + b'\n')
            with self.assertRaises(ValueError):
                project_pilot.run(self.root, self.request, self.directory, a['plan_sha256'], reviewer=lambda _: '')
        self.assertFalse(self.directory.exists())

    def test_reject_larger_repair_budget_and_mismatched_scope(self):
        self.request['catalog']['max_repairs'] = 2
        a = project_pilot.assess(self.root,self.request)
        self.assertEqual(a['template']['manifest']['max_repairs'],2)
        self.request['catalog']['max_repairs'] = 3
        with self.assertRaises(ValueError):
            project_pilot.assess(self.root, self.request)
        self.request['catalog']['max_repairs'] = 1
        self.request['catalog']['requirements']['extra.py'] = 'No effect'
        self.request['catalog']['tests']['extra.py'] = {'path': 'test_extra.py', 'min_tests': 1}
        (self.root / 'extra.py').write_text('pass\n')
        (self.root / 'test_extra.py').write_text('pass\n')
        self.request['brief']['groups'][0].append('extra.py')
        with self.assertRaises(ValueError):
            project_pilot.assess(self.root, self.request)

    def test_hints_are_bound_to_plan_and_scoped_to_approved_tests(self):
        hints = {'test_tax.Checks.test_floor_integer':'Compute tax with integer floor division.'}
        self.request['catalog']['repair_hints'] = hints
        a = project_pilot.assess(self.root,self.request)
        self.assertEqual(a['template']['repair_hints'], hints)
        self.request['catalog']['repair_hints']['test_tax.Checks.test_floor_integer'] = 'New requirement hint.'
        with patch('project_dag.run',side_effect=AssertionError('must not dispatch')):
            with self.assertRaises(ValueError):
                project_pilot.run(self.root,self.request,self.directory,a['plan_sha256'],reviewer=lambda _:None)
        self.request['catalog']['repair_hints'] = {'test_unknown.Checks.test_x':'Not an approved test.'}
        with self.assertRaises(ValueError):
            project_pilot.assess(self.root,self.request)

    def test_actual_review_pipeline_with_mock_worker(self):
        a = project_pilot.assess(self.root, self.request)
        order, _ = project_dag.validate(self.root, a['template']['manifest'])
        with patch('server.api') as api:
            api.side_effect = [response({n: GOOD[n] for n in t['edits']}) for t in order]
            r = project_pilot.run(self.root, self.request, self.directory, a['plan_sha256'],
                                  reviewer=scale_pair.fixture_review)
        self.assertEqual(r['status'], 'verified_project_candidate')
        self.assertEqual(api.call_count, 6)
        self.assertFalse(r['applied'])
        self.assertTrue(r['execution']['originals_unchanged'])
        self.assertEqual(r['execution']['final']['candidate']['tests'], 38)

    def test_candidate_review_rejection_halts(self):
        a = project_pilot.assess(self.root, self.request)
        order, _ = project_dag.validate(self.root, a['template']['manifest'])
        with patch('server.api') as api:
            api.return_value = response({n: GOOD[n] for n in order[0]['edits']})
            r = project_pilot.run(self.root, self.request, self.directory, a['plan_sha256'], reviewer=lambda _: None)
        self.assertNotEqual(r['status'], 'verified_project_candidate')
        self.assertEqual(api.call_count, 1)
        self.assertTrue(r['execution']['originals_unchanged'])
