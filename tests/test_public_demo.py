import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks import public_demo as demo
import server


class PublicDemoTests(unittest.TestCase):
    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.directory = Path(storage.name).resolve() / 'demo'

    def test_offline_replay_has_real_tests_and_no_network(self):
        with patch.object(server, 'api', side_effect=AssertionError('No network')) as api:
            result = demo.execute(self.directory)
        api.assert_not_called()
        self.assertTrue(result['passed'])
        self.assertTrue(result['originals_unchanged'])
        self.assertFalse(result['applied'])
        self.assertEqual(result['live_generation_attempts_started'], 0)
        self.assertEqual(result['simulated_proposals'], 2)
        self.assertEqual([a['source'] for a in result['attempts']], ['handwritten', 'handwritten'])
        self.assertEqual(result['attempts'][0]['status'], 'candidate_failed')
        self.assertEqual(result['attempts'][1]['tests'], 5)
        self.assertEqual(result['attempts'][1]['failures'], 0)
        self.assertIsNone(result['model'])

    def test_seeded_live_mode_counts_only_actual_api_attempt(self):
        # Fake API in a unit test; not evidence of real inference.
        with patch.object(server, 'api', side_effect=[{'data': [{'id': server.MODEL}]}, demo.response(demo.CORRECT)]) as api:
            result = demo.execute(self.directory, live=True, seed_failure=True)
        self.assertTrue(result['passed'])
        self.assertEqual(api.call_count, 2)  # model list + generation
        self.assertEqual(result['simulated_proposals'], 1)
        self.assertEqual(result['live_generation_attempts_started'], 1)
        self.assertEqual([a['source'] for a in result['attempts']], ['handwritten', 'local_model'])

    def test_unavailable_model_no_generation_or_run_directory(self):
        with patch.object(server, 'api', return_value={'data': []}) as api:
            with self.assertRaises(ValueError):
                demo.execute(self.directory, live=True)
        api.assert_called_once_with('/models')
        self.assertFalse(self.directory.exists())

    def test_unsupported_candidate_stops_without_retry(self):
        candidate = 'import os\ndef basis_change(before, after):\n    return 0\n'
        with patch.object(server, 'api', side_effect=[{'data': [{'id': server.MODEL}]}, demo.response(candidate)]) as api:
            result = demo.execute(self.directory, live=True)
        self.assertFalse(result['passed'])
        self.assertEqual(result['status'], 'review_required')
        self.assertEqual(result['live_generation_attempts_started'], 1)
        self.assertEqual(api.call_count, 2)
        self.assertFalse((self.directory / 'execution' / 'attempt-0' / 'result.json').exists())
