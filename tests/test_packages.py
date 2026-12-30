import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server


def response(files, finish='stop'):
    return {'choices': [{'message': {'content': json.dumps({'files': files})}, 'finish_reason': finish}]}


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'project'
        self.root.mkdir()
        for name, value in [('ROOT', str(self.root)), ('METRICS', Path(tmp.name) / 'metrics.jsonl'), ('PACKAGES', {})]:
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.a = self.root / 'a.py'
        self.b = self.root / 'b.py'
        self.a.write_bytes(b'VALUE = 1\r\n')
        self.specs = [{'path': 'a.py', 'action': 'edit'}, {'path': 'b.py', 'action': 'create'}]

    def assert_unchanged(self):
        self.assertEqual(self.a.read_bytes(), b'VALUE = 1\r\n')
        self.assertFalse(self.b.exists())

    @patch('server.api')
    def test_stage_whole_verified_package(self, api):
        api.return_value = response({'a.py': 'VALUE = 2\n', 'b.py': 'from a import VALUE\n'})
        r = server.propose_package(self.specs, 'Coordinate two files')
        self.assertTrue(r['proposal_valid'])
        self.assertIn('--- /dev/null', r['files'][1]['diff'])
        self.assertIsNone(r['files'][1]['base_sha256'])
        self.assert_unchanged()
        with self.assertRaises(ValueError):
            server.stage_package(r['job_id'])
        server.report_result(r['job_id'], 'pass')
        self.assertTrue(server.stage_package(r['job_id'])['staged'])
        path = server.METRICS.parent / 'staged_packages' / (r['job_id'] + '.json')
        staged = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(staged['files'][0]['candidate'], 'VALUE = 2\r\n')
        self.assertNotIn('task', staged)
        self.assert_unchanged()

    @patch('server.api')
    def test_reject_unknown_paths_invalid_syntax_and_truncation(self, api):
        for out in (response({'a.py': 'VALUE=2', 'outside.py': 'x=1'}),
                    response({'a.py': 'VALUE=2', 'b.py': 'def ('}),
                    response({'a.py': 'VALUE=2', 'b.py': 'x=1'}, 'length'),
                    response({'a.py': 'VALUE=2', 'b.py': ''}),
                    response({'a.py': 'VALUE=2', 'b.py': 'x=' + '1' * 6100}),
                    {'choices': [{'message': {'content': '{"files":{"a.py":"x=2","a.py":"x=3","b.py":"y=1"}}'}, 'finish_reason': 'stop'}]}):
            api.return_value = out
            r = server.propose_package(self.specs, 'Edit')
            self.assertFalse(r['proposal_valid'])
            self.assertEqual(r['files'], [])
            self.assertEqual(server.PACKAGES, {})
            self.assert_unchanged()

    @patch('server.api')
    def test_explicit_safe_paths_only(self, api):
        for name in ('../x.py', '/x.py', '.git/config.txt', 'a.py', 'A.PY', 'x/../b.py', 'missing/b.py', 'CON.py', 'secrets.txt', 'foo..py.' , 'x.exe'):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                server.propose_package([{'path': name, 'action': 'create'}], 'Edit')
        with self.assertRaises(ValueError):
            server.propose_package(self.specs + [{'path': 'A.py', 'action': 'edit'}], 'Edit')
        self.assertEqual(api.call_count, 0)

    @patch('server.api')
    def test_new_path_appears_during_generation(self, api):
        def change(*args, **kwargs):
            self.b.write_text('EXTERNAL = True\n', encoding='utf-8')
            return response({'a.py': 'VALUE=2', 'b.py': 'x=1'})
        api.side_effect = change
        r = server.propose_package(self.specs, 'Edit')
        self.assertFalse(r['proposal_valid'])
        self.assertIn('EXTERNAL', self.b.read_text())
        self.assertEqual(self.a.read_bytes(), b'VALUE = 1\r\n')

    @patch('server.api')
    def test_stale_source_blocks_stage_and_repair(self, api):
        api.return_value = response({'a.py': 'VALUE=2', 'b.py': 'x=1'})
        r = server.propose_package(self.specs, 'Edit')
        self.a.write_bytes(b'VALUE = 99\n')
        server.report_result(r['job_id'], 'pass')
        with self.assertRaises(ValueError):
            server.stage_package(r['job_id'])
        server.report_result(r['job_id'], 'fail')
        with self.assertRaises(ValueError):
            server.repair_package(r['job_id'], 'Failure')
        self.assertEqual(api.call_count, 1)

    @patch('server.api')
    def test_package_repair_budget_and_linkage(self, api):
        api.side_effect = [response({'a.py': f'VALUE={x}', 'b.py': 'from a import VALUE\n'}) for x in (2, 3, 4)]
        r = server.propose_package(self.specs, 'Set VALUE to 4')
        with self.assertRaises(ValueError):
            server.repair_package(r['job_id'], 'Not yet verified')
        server.report_result(r['job_id'], 'fail')
        r1 = server.repair_package(r['job_id'], 'Expected 4, got 2')
        self.assertEqual(r1['parent_job_id'], r['job_id'])
        self.assertIn('Expected 4, got 2', api.call_args.args[1]['messages'][0]['content'])
        with self.assertRaises(ValueError):
            server.repair_package(r['job_id'], 'No branches')
        server.report_result(r1['job_id'], 'fail')
        r2 = server.repair_package(r1['job_id'], 'Expected 4, got 3')
        self.assertEqual(r2['repair_remaining'], 0)
        self.assertIn('-VALUE = 1', r2['files'][0]['diff'])
        server.report_result(r2['job_id'], 'fail')
        with self.assertRaises(ValueError):
            server.repair_package(r2['job_id'], 'Exhausted')
        self.assertEqual(server.metrics()['repair_attempts'], 2)
        self.assert_unchanged()

    @patch('server.api')
    def test_repaired_package_stage_and_creation_collision(self, api):
        api.side_effect = [response({'a.py': 'VALUE=2', 'b.py': 'x=1'}),
                           response({'a.py': 'VALUE=4', 'b.py': 'from a import VALUE'})]
        first = server.propose_package(self.specs, 'Use VALUE=4')
        server.report_result(first['job_id'], 'fail')
        repaired = server.repair_package(first['job_id'], 'Incorrect value')
        with self.assertRaises(ValueError):
            server.stage_package(repaired['job_id'])
        server.report_result(repaired['job_id'], 'pass')
        self.b.write_bytes(b'created independently\n')
        with self.assertRaises(ValueError):
            server.stage_package(repaired['job_id'])
        self.assertEqual(self.b.read_bytes(), b'created independently\n')
        self.b.unlink()  # disposable test fixture only
        self.assertTrue(server.stage_package(repaired['job_id'])['staged'])
        self.assertEqual(server.metrics()['repair_verified_pass'], 1)
        self.assert_unchanged()


if __name__ == '__main__':
    unittest.main()
