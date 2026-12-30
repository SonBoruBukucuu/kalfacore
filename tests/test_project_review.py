import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import project_review as review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'root'
        self.root.mkdir()
        self.directory = Path(temp.name) / 'review'
        self.original = b'def add(a,b):\n    return a-b\n'
        self.candidate = b'def add(a,b):\n    return a+b\n'
        self.test = b'import unittest\nfrom calc import add\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(3, 2), 5)\n'
        (self.root / 'calc.py').write_bytes(self.original)
        (self.root / 'test_calc.py').write_bytes(self.test)
        self.manifest = {'sources': ['calc.py'], 'tests': ['test_calc.py'], 'support': [], 'min_tests': 1,
                         'changes': [{'path': 'calc.py', 'base_sha256': review.digest(self.original),
                                      'candidate': self.candidate.decode(), 'candidate_sha256': review.digest(self.candidate)}]}

    def prepare(self):
        return review.prepare(self.root, self.manifest, self.directory)

    def test_baseline_fails_candidate_passes(self):
        prepared = self.prepare()
        result = review.verify(self.directory, prepared['review_sha256'])
        self.assertEqual(result['baseline']['status'], 'fail')
        self.assertEqual(result['candidate']['status'], 'pass')
        self.assertEqual(result['status'], 'verified_candidate')
        self.assertEqual((self.root / 'calc.py').read_bytes(), self.original)
        self.assertEqual((self.root / 'test_calc.py').read_bytes(), self.test)

    def test_approval_mismatch_does_not_execute(self):
        self.prepare()
        with patch('project_review.run_tests') as runner, self.assertRaises(ValueError):
            review.verify(self.directory, 'wrong')
        runner.assert_not_called()

    def test_modified_test_does_not_execute(self):
        p = self.prepare()
        (self.directory / 'candidate' / 'test_calc.py').write_bytes(b'')
        with patch('project_review.run_tests') as runner, self.assertRaises(ValueError):
            review.verify(self.directory, p['review_sha256'])
        runner.assert_not_called()

    def test_stale_original_does_not_execute(self):
        p = self.prepare()
        (self.root / 'calc.py').write_bytes(self.candidate)
        with patch('project_review.run_tests') as runner, self.assertRaises(ValueError):
            review.verify(self.directory, p['review_sha256'])
        runner.assert_not_called()

    def test_cannot_edit_test(self):
        self.manifest['changes'][0]['path'] = 'test_calc.py'
        with self.assertRaises(ValueError):
            self.prepare()

    def test_test_cannot_be_labeled_editable(self):
        self.manifest['sources'].append('test_new.py')
        with self.assertRaises(ValueError):
            self.prepare()

    def test_zero_tests_cannot_pass(self):
        (self.root / 'test_calc.py').write_bytes(b'import unittest\n')
        p = self.prepare()
        result = review.verify(self.directory, p['review_sha256'])
        self.assertEqual(result['status'], 'candidate_failed')
        self.assertEqual(result['candidate']['tests'], 0)

    def test_unlisted_file_blocks_execution(self):
        p = self.prepare()
        (self.directory / 'candidate' / 'extra.py').write_bytes(b'')
        with patch('project_review.run_tests') as runner, self.assertRaises(ValueError):
            review.verify(self.directory, p['review_sha256'])
        runner.assert_not_called()

    def test_integrity_change_after_baseline_stops(self):
        p = self.prepare()
        def tamper(*args):
            (self.directory / 'candidate' / 'calc.py').write_bytes(b'')
            return {'status': 'pass'}, ''
        with patch('project_review.run_tests', side_effect=tamper) as runner:
            result = review.verify(self.directory, p['review_sha256'])
        self.assertEqual(result['status'], 'stopped')
        self.assertEqual(runner.call_count, 1)

    def test_invalid_candidate_digest(self):
        self.manifest['changes'][0]['candidate_sha256'] = 'bad'
        with self.assertRaises(ValueError):
            self.prepare()
