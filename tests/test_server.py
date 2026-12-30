import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(server, 'METRICS', Path(tmp.name) / 'metrics.jsonl')
        p.start()
        self.addCleanup(p.stop)
        q = patch.object(server, 'PROPOSALS', {})
        q.start()
        self.addCleanup(q.stop)

    def test_handshake_and_tools(self):
        reply = server.dispatch({'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}})
        self.assertEqual(reply['result']['protocolVersion'], '2025-06-18')
        self.assertIsNone(server.dispatch({'method': 'notifications/initialized'}))
        tools = server.dispatch({'id': 2, 'method': 'tools/list'})['result']['tools']
        self.assertEqual({t['name'] for t in tools}, {'delegate', 'delegate_json_artifact', 'localcrew_status', 'localcrew_metrics', 'localcrew_report_result', 'propose_edit', 'stage_edit', 'repair_edit', 'propose_package', 'repair_package', 'stage_package'})

    @patch('server.api')
    def test_artifact_receipt_only(self, api):
        value = {"job-1": {"status": "open", "owner": "example-private-value"}}
        api.return_value = {'choices': [{'message': {'content': json.dumps(value)}, 'finish_reason': 'stop'}], 'usage': {}}
        reply = server.tool_call({'name': 'delegate_json_artifact', 'arguments': {
            'task': 'Extract', 'keys': ['job-1'], 'fields': ['status', 'owner']}})
        receipt = json.loads(reply['content'][0]['text'])
        self.assertTrue(receipt['staged'])
        self.assertFalse(receipt['verified'])
        self.assertNotIn('example-private-value', json.dumps(receipt))
        path = Path(receipt['artifact'])
        self.assertEqual(path.parent, server.METRICS.parent / 'artifacts')
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), value)
        import hashlib
        self.assertEqual(receipt['sha256'], hashlib.sha256(path.read_bytes()).hexdigest())

    @patch('server.api')
    def test_artifact_rejects_malformed(self, api):
        for output, finish in [
            ('{"a":{"x":1},"a":{"x":2}}', 'stop'),
            ('{"a":{"x":1,"y":2}}', 'stop'),
            ('{"a":{"x":[]}}', 'stop'),
            ('{"a":{"x":NaN}}', 'stop'),
            ('{"a":{"x":1}}', 'length'),
            ('{"b":{"x":1}}', 'stop'),
        ]:
            api.return_value = {'choices': [{'message': {'content': output}, 'finish_reason': finish}]}
            receipt = server.delegate_json_artifact('Extract', ['a'], ['x'])
            self.assertFalse(receipt['staged'])
            self.assertFalse(receipt['structural_valid'])
            self.assertNotIn('artifact', receipt)
        self.assertFalse((server.METRICS.parent / 'artifacts').exists())
        with self.assertRaises(ValueError):
            server.delegate_json_artifact('Extract', ['../unsafe'], ['x'])

    @patch('server.api')
    def test_delegate(self, api):
        api.return_value = {'choices': [{'message': {'content': 'result'}, 'finish_reason': 'stop'}],
                            'usage': {'prompt_tokens': 12, 'completion_tokens': 3}}
        res = server.delegate('draft a test')
        self.assertEqual(res['output'], 'result')
        self.assertEqual(res['completion_tokens'], 3)
        self.assertFalse(res['verified'])
        self.assertEqual(api.call_args.args[1]['stream'], False)
        self.assertTrue(res['metrics_saved'])
        self.assertEqual(server.metrics()['local_completion_tokens'], 3)
        server.report_result(res['job_id'], 'pass')
        self.assertEqual(server.metrics()['verified_pass'], 1)
        self.assertEqual(server.metrics()['unverified'], 0)
        self.assertNotIn('draft a test', server.METRICS.read_text())
        self.assertNotIn('result', server.METRICS.read_text())

    @patch('server.api', side_effect=TimeoutError)
    def test_failed_request_metrics(self, api):
        with self.assertRaises(TimeoutError):
            server.delegate('x')
        self.assertEqual(server.metrics()['failed'], 1)
        with self.assertRaises(ValueError):
            server.report_result('unknown', 'pass')

    @patch('server.api')
    def test_optional_reasoning_effort(self, api):
        api.return_value = {'choices': [{'message': {'content': 'result'}, 'finish_reason': 'stop'}]}
        with patch.object(server, 'REASONING_EFFORT', ''):
            server.delegate('draft')
            self.assertNotIn('reasoning_effort', api.call_args.args[1])
        with patch.object(server, 'REASONING_EFFORT', 'none'):
            server.delegate('draft')
            self.assertEqual(api.call_args.args[1]['reasoning_effort'], 'none')
        with patch.object(server, 'REASONING_EFFORT', 'off'):
            with self.assertRaises(ValueError):
                server.delegate('draft')
        self.assertEqual(api.call_count, 2)

    def test_bounds(self):
        for kwargs in ({'max_tokens': 2000}, {'context': 'x' * 18001}, {'task': ''}):
            with self.assertRaises(ValueError):
                server.delegate(**({'task': 'x'} | kwargs))

    def test_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'project'; root.mkdir()
            (root / 'code.py').write_text('print(1)', encoding='utf-8')
            (root / '.env').write_text('secret', encoding='utf-8')
            (Path(tmp) / 'outside.txt').write_text('outside', encoding='utf-8')
            with patch.object(server, 'ROOT', str(root)):
                self.assertIn('print(1)', server.read_context(['code.py']))
                for names in (['.env'], ['../outside.txt'], [str(root / 'code.py')]):
                    with self.assertRaises(ValueError):
                        server.read_context(names)
        with patch.object(server, 'ROOT', None):
            with self.assertRaises(ValueError):
                server.read_context(['code.py'])

    def test_remote_blocked(self):
        with patch.object(server, 'BASE', 'https://example.com/v1'):
            with self.assertRaises(ValueError):
                server.api('/models')

    def test_tool_error(self):
        result = server.tool_call({'name': 'delegate', 'arguments': {'task': '', 'max_tokens': 0}})
        self.assertTrue(result['isError'])

    @patch('server.delegate')
    def test_proposal_is_preview(self, delegate):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'
            for old in (b'print(1)\n', b'print(1)\r\n'):
                f.write_bytes(old)
                delegate.return_value = {'output': json.dumps({'content': 'print(2)\n'}), 'finish_reason': 'stop', 'job_id': 'test'}
                result = server.propose_edit('sample.py', 'Change 1 to 2')
                self.assertTrue(result['proposal_valid'])
                self.assertFalse(result['applied'])
                self.assertIn('+print(2)', result['diff'])
                self.assertEqual(f.read_bytes(), old)

    @patch('server.delegate')
    def test_proposal_rejects_invalid_output(self, delegate):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'
            f.write_bytes(b'print(1)\n')
            for output, finish in [('not JSON', 'stop'), ('{"content":"def ("}', 'stop'), ('{"content":"print(2)"}', 'length')]:
                delegate.return_value = {'output': output, 'finish_reason': finish, 'job_id': 'bad'}
                result = server.propose_edit('sample.py', 'Edit')
                self.assertFalse(result['proposal_valid'])
                self.assertEqual(result['diff'], '')
                self.assertEqual(f.read_bytes(), b'print(1)\n')
            with self.assertRaises(ValueError):
                server.propose_edit('../sample.py', 'Edit')

    @patch('server.delegate')
    def test_proposal_rejects_concurrent_change(self, delegate):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'
            f.write_bytes(b'print(1)\n')
            def changed(*args, **kwargs):
                f.write_bytes(b'print(3)\n')
                return {'output': '{"content":"print(2)"}', 'finish_reason': 'stop'}
            delegate.side_effect = changed
            result = server.propose_edit('sample.py', 'Edit')
            self.assertFalse(result['proposal_valid'])
            self.assertEqual(f.read_bytes(), b'print(3)\n')

    @patch('server.delegate')
    def test_stage_and_approve(self, delegate):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'
            f.write_bytes(b'print(1)\n')
            job = 'a' * 32
            delegate.return_value = {'output': '{"content":"print(2)"}', 'finish_reason': 'stop', 'job_id': job}
            server.propose_edit('sample.py', 'Change 1 to 2')
            self.assertTrue(server.stage_edit(job)['staged'])
            self.assertEqual(f.read_bytes(), b'print(1)\n')
            self.assertFalse(server.apply_staged(job, lambda _: 'no')['applied'])
            self.assertEqual(f.read_bytes(), b'print(1)\n')
            self.assertTrue(server.apply_staged(job, lambda _: 'APPLY ' + job)['applied'])
            self.assertEqual(f.read_bytes(), b'print(2)\n')
            with self.assertRaises(ValueError):
                server.apply_staged(job, lambda _: 'APPLY ' + job)

    @patch('server.delegate')
    def test_approval_rejects_stale_source(self, delegate):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'
            f.write_bytes(b'print(1)\n')
            job = 'b' * 32
            delegate.return_value = {'output': '{"content":"print(2)"}', 'finish_reason': 'stop', 'job_id': job}
            server.propose_edit('sample.py', 'Change 1 to 2')
            server.stage_edit(job)
            def change_during_approval(_):
                f.write_bytes(b'print(3)\n')
                return 'APPLY ' + job
            with self.assertRaises(ValueError):
                server.apply_staged(job, change_during_approval)
            self.assertEqual(f.read_bytes(), b'print(3)\n')

    @patch('server.api')
    def test_repair_chain_and_metrics(self, api):
        def response(code):
            return {'choices': [{'message': {'content': json.dumps({'content': code})}, 'finish_reason': 'stop'}]}
        api.side_effect = [response('print(2)\n'), response('print(3)\n'), response('print(4)\n')]
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'; f.write_bytes(b'print(1)\n')
            initial = server.propose_edit('sample.py', 'Print 4')
            j = initial['job_id']
            with self.assertRaises(ValueError):
                server.repair_edit(j, 'Expected 4, got 2')
            server.report_result(j, 'fail')
            with self.assertRaises(ValueError):
                server.stage_edit(j)
            r1 = server.repair_edit(j, 'Expected 4, got 2')
            self.assertEqual(r1['parent_job_id'], j)
            self.assertEqual(r1['repair_remaining'], 1)
            self.assertIn('print(2)', api.call_args.args[1]['messages'][0]['content'])
            self.assertIn('Expected 4, got 2', api.call_args.args[1]['messages'][0]['content'])
            with self.assertRaises(ValueError):
                server.repair_edit(j, 'No branching')
            with self.assertRaises(ValueError):
                server.stage_edit(r1['job_id'])
            server.report_result(r1['job_id'], 'fail')
            r2 = server.repair_edit(r1['job_id'], 'Expected 4, got 3')
            self.assertEqual(r2['repair_remaining'], 0)
            self.assertIn('-print(1)', r2['diff'])
            self.assertIn('+print(4)', r2['diff'])
            server.report_result(r2['job_id'], 'fail')
            with self.assertRaises(ValueError):
                server.repair_edit(r2['job_id'], 'Budget exhausted')
            with self.assertRaises(ValueError):
                server.stage_edit(r2['job_id'])
            self.assertEqual(f.read_bytes(), b'print(1)\n')
            stats = server.metrics()
            self.assertEqual(stats['repair_attempts'], 2)
            self.assertEqual(stats['repair_verified_pass'], 0)
            self.assertEqual(stats['repair_verified_fail'], 2)
            self.assertNotIn('Expected 4', server.METRICS.read_text())

    @patch('server.api')
    def test_verified_repair_can_stage_but_later_rejection_blocks_apply(self, api):
        api.side_effect = [{'choices': [{'message': {'content': json.dumps({'content': code})}, 'finish_reason': 'stop'}]}
                           for code in ('print(2)\n', 'print(4)\n')]
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'; f.write_bytes(b'print(1)\n')
            j = server.propose_edit('sample.py', 'Print 4')['job_id']
            server.report_result(j, 'fail')
            r = server.repair_edit(j, 'Expected 4, got 2')
            self.assertIn('+print(4)', r['diff'])
            server.report_result(r['job_id'], 'pass')
            self.assertTrue(server.stage_edit(r['job_id'])['staged'])
            staged = json.loads(server.stage_path(r['job_id']).read_text())
            self.assertNotIn('task', staged)
            self.assertEqual(server.metrics()['repair_verified_pass'], 1)
            # A later independent check may find an additional unmet requirement.
            server.report_result(r['job_id'], 'fail')
            with self.assertRaises(ValueError):
                server.apply_staged(r['job_id'], lambda _: self.fail('Must not ask for approval'))
            self.assertEqual(f.read_bytes(), b'print(1)\n')

    @patch('server.api')
    def test_repair_rejects_stale_source(self, api):
        api.return_value = {'choices': [{'message': {'content': '{"content":"print(2)"}'}, 'finish_reason': 'stop'}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'; f.write_bytes(b'print(1)\n')
            j = server.propose_edit('sample.py', 'Edit')['job_id']
            server.report_result(j, 'fail')
            f.write_bytes(b'print(99)\n')
            with self.assertRaises(ValueError):
                server.repair_edit(j, 'Incorrect')
            self.assertEqual(api.call_count, 1)
            self.assertEqual(f.read_bytes(), b'print(99)\n')

    @patch('server.api')
    def test_repair_failed_call_consumes_attempt(self, api):
        api.side_effect = [{'choices': [{'message': {'content': '{"content":"print(2)"}'}, 'finish_reason': 'stop'}]}, TimeoutError()]
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'ROOT', tmp):
            f = Path(tmp) / 'sample.py'; f.write_bytes(b'print(1)\n')
            j = server.propose_edit('sample.py', 'Edit')['job_id']
            server.report_result(j, 'fail')
            with self.assertRaises(TimeoutError):
                server.repair_edit(j, 'Incorrect')
            with self.assertRaises(ValueError):
                server.repair_edit(j, 'Try again')
            self.assertEqual(server.metrics()['repair_attempts'], 1)
            self.assertEqual(api.call_count, 2)


if __name__ == '__main__':
    unittest.main()
