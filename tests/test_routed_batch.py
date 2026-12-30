import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import local_queue
import routed_batch
from benchmarks import lean_pair, routed_demo


class RoutedBatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def prepare(self, workload='record-extraction'):
        work = self.root / 'input'
        lean_pair.prepare(work, workload)
        return work, routed_demo.fixture(workload)

    def test_parent_and_blocked_never_read_or_invoke(self):
        for updates in ({'workflow': 'interactive_mcp'}, {'outcome': 'blocked'}, {'mode': 'production'}):
            manifest = routed_demo.fixture('record-extraction')
            manifest['routing'].update(updates)
            with patch('record_worker.build_plan', side_effect=AssertionError('must not read')),\
                 patch('local_queue.execute', side_effect=AssertionError('must not execute')) as runner:
                result = routed_batch.run(self.root / 'missing', manifest, self.root / 'run', runner=runner)
            runner.assert_not_called()
            self.assertIn(result['status'], {'parent_review', 'stop'})
            self.assertFalse((self.root / 'run').exists())

    def responses(self, manifest, size):
        keys = list(manifest['expected'])
        return [{'choices': [{'message': {'content': json.dumps({k: manifest['expected'][k] for k in keys[i:i+size]})},
                              'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 7, 'completion_tokens': 5}}
                for i in range(0, len(keys), size)]

    def test_verified_extraction_and_no_oracle_in_prompt(self):
        work, manifest = self.prepare()
        responses = self.responses(manifest, 12)
        with patch('server.api', side_effect=responses) as api:
            result = routed_batch.run(work, manifest, self.root / 'run', runner=local_queue.execute)
        self.assertEqual(result['status'], 'verified_candidate')
        self.assertEqual(result['records'], 36)
        self.assertEqual(api.call_count, 3)
        for call in api.call_args_list:
            self.assertNotIn(json.dumps(manifest['expected']), json.dumps(call.args[1]))
        self.assertEqual(json.loads(Path(result['artifact']).read_text()), manifest['expected'])
        self.assertFalse((work / 'answer.json').exists())

    def test_stops_on_first_semantic_error_no_merged_artifact(self):
        work, manifest = self.prepare()
        first = self.responses(manifest, 12)[0]
        value = json.loads(first['choices'][0]['message']['content'])
        value[next(iter(value))]['owner'] = 'WRONG'
        first['choices'][0]['message']['content'] = json.dumps(value)
        with patch('server.api', return_value=first) as api:
            result = routed_batch.run(work, manifest, self.root / 'run', runner=local_queue.execute)
        self.assertEqual(api.call_count, 1)
        self.assertEqual(result['jobs'][0]['status'], 'oracle_fail')
        self.assertFalse((self.root / 'run' / 'verified-candidate.json').exists())

    def test_actual_batch_size_and_missing_oracle_rejected_before_model(self):
        work, manifest = self.prepare()
        manifest['routing']['batch_size'] = 37
        with patch('server.api') as api, self.assertRaises(ValueError):
            routed_batch.run(work, manifest, self.root / 'run', runner=local_queue.execute)
        api.assert_not_called()
        self.assertFalse((self.root / 'run').exists())

    def test_mechanical_ast_verification(self):
        work, manifest = self.prepare('mechanical-edit')
        responses = self.responses(manifest, 4)
        first = json.loads(responses[0]['choices'][0]['message']['content'])
        for val in first.values():
            val['code'] += '\n# benign formatting\n'
        responses[0]['choices'][0]['message']['content'] = json.dumps(first)
        with patch('server.api', side_effect=responses) as api:
            result = routed_batch.run(work, manifest, self.root / 'run', runner=local_queue.execute)
        self.assertEqual(result['status'], 'verified_candidate')
        self.assertEqual(result['records'], 12)
        self.assertEqual(api.call_count, 3)
