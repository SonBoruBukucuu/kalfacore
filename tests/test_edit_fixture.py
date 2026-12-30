import json
import tempfile
import unittest
from pathlib import Path

from benchmarks import edit_fixture, lean_pair


class MechanicalEditTests(unittest.TestCase):
    def answers(self):
        return {key: {"code": pair[1]} for key, pair in edit_fixture.RECORDS.items()}

    def test_exact_ast_and_formatting(self):
        answers = self.answers()
        self.assertTrue(edit_fixture.matches(answers))
        answers['EDIT-01']['code'] += '\n# formatting comment\n'
        self.assertTrue(edit_fixture.matches(answers))

    def test_reject_unchanged_and_unrelated_edits(self):
        for key, pair in edit_fixture.RECORDS.items():
            answers = self.answers()
            answers[key]['code'] = pair[0]
            self.assertFalse(edit_fixture.matches(answers), key)
        answers = self.answers()
        answers['EDIT-12']['code'] = answers['EDIT-12']['code'].replace('fetch(timeout=5)', 'fetch(timeout_s=15)')
        self.assertFalse(edit_fixture.matches(answers))

    def test_reject_missing_or_malformed(self):
        answers = self.answers()
        del answers['EDIT-01']
        self.assertFalse(edit_fixture.matches(answers))
        answers = self.answers()
        answers['EDIT-01']['code'] = 'def ('
        self.assertFalse(edit_fixture.matches(answers))

    def test_workload_prepares_three_batches_and_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'work'
            hashes = lean_pair.prepare(root, 'mechanical-edit')
            self.assertEqual(len(hashes), 3)
            for name in hashes:
                self.assertEqual(len((root / name).read_text(encoding='utf-8').splitlines()), 4)
            answer = root / 'answer.json'
            answer.write_text(json.dumps(self.answers()), encoding='utf-8')
            self.assertTrue(lean_pair.verify(answer, 'mechanical-edit'))
