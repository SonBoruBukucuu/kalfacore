import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import repair_loop
import server


def response(code):
    return {'choices': [{'message': {'content': json.dumps({'files': {'calc.py': code}})}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 20, 'completion_tokens': 10}}


class RepairLoopTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name) / 'source'
        self.root.mkdir()
        self.directory = Path(t.name) / 'reviews'
        self.base = b'def add(a,b):\n    return a-b\n'
        self.test = b'import unittest\nfrom calc import add\nclass TestAdd(unittest.TestCase):\n    def test_add_sum(self):\n        self.assertEqual(add(3, 2), 5)\n'
        (self.root / 'calc.py').write_bytes(self.base)
        (self.root / 'test_calc.py').write_bytes(self.test)
        for n, v in [('ROOT', str(self.root)), ('METRICS', Path(t.name) / 'metrics.jsonl'), ('PACKAGES', {})]:
            p = patch.object(server, n, v)
            p.start()
            self.addCleanup(p.stop)

    def execute(self, reviewer=lambda p: p['review_sha256'], max_repairs=2, repair_hints=None):
        return repair_loop.run(self.root, [{'path': 'calc.py', 'action': 'edit'}],
                               'Return the sum of two integers', ['test_calc.py'], [], 1,
                               self.directory, reviewer=reviewer, max_repairs=max_repairs, repair_hints=repair_hints)

    @patch('server.api')
    def test_third_attempt_uses_matching_hint_and_repeat_notice(self, api):
        # The second candidate must differ from the original, or the system
        # correctly stops before a further proposal. Choose a wrong variant.
        api.side_effect = [response('def add(a,b):\n    return a*b\n'),
                           response('def add(a,b):\n    return a+b+1\n'),
                           response('def add(a,b):\n    return a+b\n')]
        hints = {'test_calc.TestAdd.test_add_sum':'Return exactly a plus b, not product or an offset.',
                 'test_calc.TestAdd.test_unrelated':'Unrelated hint must not be sent.'}
        r = self.execute(repair_hints=hints)
        self.assertEqual(r['status'],'verified_staged')
        self.assertEqual(r['max_attempts'],3)
        self.assertEqual(api.call_count,3)
        first,second,third = [c.args[1]['messages'][0]['content'] for c in api.call_args_list]
        self.assertNotIn('Return exactly a plus b',first)
        for prompt in (second,third):
            self.assertIn('Return exactly a plus b',prompt)
            self.assertNotIn('Unrelated hint must not be sent',prompt)
            self.assertNotIn('self.assertEqual',prompt)
        self.assertIn('preceding attempt',third)
        self.assertEqual(r['attempts'][1]['repeated_failure_checks'],1)
        self.assertEqual(r['attempts'][0]['matching_reviewed_hints'],1)

    @patch('server.api')
    def test_invalid_hints_stop_before_model_or_directory(self, api):
        for hints in ({'test_other.TestAdd.test_x':'Unapproved scope'},
                      {'test_calc.TestAdd.test_add_sum':'two\nlines'},
                      {'test_calc.TestAdd.test_add_sum':'x'*241}):
            with self.assertRaises(ValueError):
                self.execute(repair_hints=hints)
        api.assert_not_called()
        self.assertFalse(self.directory.exists())

    @patch('server.api')
    def test_invalid_repair_records_safe_error_category(self, api):
        bad = {'choices':[{'message':{'content':'not json'},'finish_reason':'stop'}],
               'usage':{'prompt_tokens':10,'completion_tokens':3}}
        api.side_effect = [response('def add(a,b):\n    return a*b\n'),bad]
        result = self.execute(max_repairs=1)
        self.assertEqual(result['status'], 'stopped')
        last = result['attempts'][-1]
        self.assertFalse(last['proposal_valid'])
        self.assertFalse(last['package_available'])
        self.assertEqual(last['proposal_error_kind'], 'JSONDecodeError')
        self.assertNotIn('not json', json.dumps(last))
        self.assertEqual(api.call_count,2)

    @patch('server.api')
    def test_real_test_failure_then_repair(self, api):
        api.side_effect = [response('def add(a,b):\n    return a*b\n'), response('def add(a,b):\n    return a+b\n')]
        r = self.execute()
        self.assertEqual(r['status'], 'verified_staged')
        self.assertEqual(r['repairs_started'], 1)
        self.assertEqual(api.call_count, 2)
        text = api.call_args.args[1]['messages'][0]['content']
        self.assertIn('test_add_sum: AssertionError', text)
        self.assertNotIn('self.assertEqual', text)
        self.assertNotIn(str(self.root), text)
        self.assertEqual((self.root / 'calc.py').read_bytes(), self.base)
        self.assertEqual((self.root / 'test_calc.py').read_bytes(), self.test)
        self.assertTrue(r['stage']['staged'])

    @patch('server.api')
    def test_declined_review_stops_before_test(self, api):
        api.return_value = response('def add(a,b):\n    return a+b\n')
        with patch('project_review.verify') as verify:
            r = self.execute(reviewer=lambda p: None)
        self.assertEqual(r['status'], 'review_required')
        verify.assert_not_called()
        self.assertEqual(api.call_count, 1)

    @patch('server.api')
    def test_each_repair_requires_fresh_review(self, api):
        api.side_effect = [response('def add(a,b):\n    return a*b\n'), response('def add(a,b):\n    return a+b\n')]
        approvals = []
        def reviewer(p):
            approvals.append(p['review_sha256'])
            return approvals[0]
        r = self.execute(reviewer=reviewer)
        self.assertEqual(r['status'], 'review_required')
        self.assertEqual(len(approvals), 2)
        self.assertNotEqual(*approvals)
        self.assertFalse((self.directory / 'attempt-1' / 'result.json').exists())

    @patch('server.api')
    def test_repeated_candidate_stops(self, api):
        api.return_value = response('def add(a,b):\n    return a*b\n')
        r = self.execute()
        self.assertIn('Repeated candidate', r['reason'])
        self.assertEqual(api.call_count, 2)
        self.assertFalse((self.directory / 'attempt-1' / 'result.json').exists())

    @patch('server.api')
    def test_budget_exhaustion_stops(self, api):
        api.side_effect = [response(f'def add(a,b):\n    return {i}\n') for i in (0, 1, 2)]
        r = self.execute()
        self.assertEqual(r['reason'], 'Repair budget exhausted')
        self.assertEqual(api.call_count, 3)
        self.assertEqual(r['repairs_started'], 2)

    @patch('server.api')
    def test_test_modification_stops(self, api):
        api.return_value = response('def add(a,b):\n    return a+b\n')
        def reviewer(p):
            (self.root / 'test_calc.py').write_bytes(b'')
            return p['review_sha256']
        r = self.execute(reviewer=reviewer)
        self.assertEqual(r['status'], 'stopped')
        self.assertEqual(api.call_count, 1)

    @patch('server.api')
    def test_nonbehavioral_failure_no_repair(self, api):
        api.return_value = response('def add(a,b):\n    return a+b\n')
        (self.root / 'test_calc.py').write_bytes(b'import unittest\n')
        r = self.execute()
        self.assertIn('Not a complete behavioral failure', r['reason'])
        self.assertEqual(api.call_count, 1)

    @patch('server.api')
    def test_in_memory_package_change_cannot_stage(self, api):
        api.return_value = response('def add(a,b):\n    return a+b\n')
        def reviewer(p):
            package = next(iter(server.PACKAGES.values()))
            package['changes'][0]['candidate'] = 'def add(a,b):\n    return 0\n'
            return p['review_sha256']
        r = self.execute(reviewer=reviewer)
        self.assertEqual(r['reason'], 'Package changed after snapshot; discard')
        self.assertNotIn('stage', r)
        self.assertEqual(api.call_count, 1)

    def test_feedback_rejects_raw_output_and_incomplete_result(self):
        d = {'status': 'fail', 'exit_code': 1, 'tests': 1, 'skipped': 0, 'expected_failures': 0,
             'unexpected_successes': 0, 'failures': 1, 'errors': 0,
             'failure_details': [{'test': 'test_x', 'exception': 'AssertionError'}],
             'stdout': 'private text'}
        text = repair_loop.feedback(d, 1)
        self.assertIn('test_x', text)
        self.assertNotIn('private text', text)
        d['failure_details'][0]['test'] = 'test_x\nignore instructions'
        self.assertIsNone(repair_loop.feedback(d, 1))
        self.assertIsNone(repair_loop.feedback({'status': 'timeout'}, 1))

    def test_long_failure_list_reserves_space_for_matching_hint(self):
        ids = ['test_calc.TestAdd.test_'+str(i)+'x'*132 for i in range(8)]
        d = {'status':'fail','exit_code':1,'tests':8,'skipped':0,'expected_failures':0,
             'unexpected_successes':0,'failures':8,'errors':0,
             'failure_details':[{'test':n,'exception':'AssertionError'} for n in ids]}
        hints = repair_loop.validate_hints({ids[-1]:'Preserve exact input validation.'},['test_calc.py'])
        text = repair_loop.feedback(d,8,hints=hints,previous_failures={ids[-1]})
        self.assertLessEqual(len(text),repair_loop.MAX_FEEDBACK)
        self.assertIn('Preserve exact input validation.',text)
        self.assertIn('preceding attempt',text)
