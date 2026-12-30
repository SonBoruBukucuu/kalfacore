import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import record_worker
import server
from benchmarks import lean_pair


class RecordWorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "a.txt").write_text("A1: open\n", encoding="utf-8")
        (self.root / "b.txt").write_text("B1: fixed\n", encoding="utf-8")
        self.args = (self.root, ["a.txt", "b.txt"], ["status"], "Extract status", "answer.json")

    def test_plan(self):
        _, _, jobs, keys = record_worker.build_plan(*self.args)
        self.assertEqual(keys, {"A1", "B1"})
        self.assertEqual([j["keys"] for j in jobs], [["A1"], ["B1"]])
        (self.root / "b.txt").write_text("A1: fixed\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            record_worker.build_plan(*self.args)

    @patch("server.api")
    def test_result_and_no_overwrite(self, api):
        def response(data):
            return {"choices": [{"message": {"content": json.dumps(data)}, "finish_reason": "stop"}]}
        api.side_effect = [response({"A1": {"status": "open"}}), response({"B1": {"status": "fixed"}})]
        receipt = record_worker.run_records(*self.args)
        self.assertFalse(receipt["verified"])
        self.assertEqual(receipt["records"], 2)
        self.assertEqual(json.loads((self.root / "answer.json").read_text()), {"A1": {"status": "open"}, "B1": {"status": "fixed"}})
        with self.assertRaises(ValueError):
            record_worker.run_records(*self.args)
        self.assertEqual(api.call_count, 2)

    @patch("server.api")
    def test_no_output_on_failure(self, api):
        api.return_value = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
        with self.assertRaises(ValueError):
            record_worker.run_records(*self.args)
        self.assertFalse((self.root / "answer.json").exists())
        self.assertEqual(api.call_count, 1)

    def test_lean_fixture_and_oracle(self):
        work = self.root / "fixture"
        hashes = lean_pair.prepare(work)
        self.assertEqual(len(hashes), 3)
        _, _, jobs, keys = record_worker.build_plan(work, lean_pair.FILES, lean_pair.FIELDS, lean_pair.RULES, "answer.json")
        self.assertEqual(len(jobs), 3)
        self.assertEqual(len(keys), 36)
        self.assertEqual(keys, set(lean_pair.EXPECTED))
        candidate = work / "answer.json"
        candidate.write_text(json.dumps(lean_pair.EXPECTED), encoding="utf-8")
        self.assertTrue(lean_pair.verify(candidate))
        candidate.write_text("{}", encoding="utf-8")
        self.assertFalse(lean_pair.verify(candidate))

    @patch("server.api")
    def test_complete_lean_pipeline_without_network(self, api):
        work = self.root / "pipeline"
        lean_pair.prepare(work)
        keys = list(lean_pair.EXPECTED)
        api.side_effect = [
            {"choices": [{"message": {"content": json.dumps({k: lean_pair.EXPECTED[k] for k in keys[i:i+12]})},
                          "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 100}}
            for i in range(0, len(keys), 12)
        ]
        result = record_worker.run_records(work, lean_pair.FILES, lean_pair.FIELDS, lean_pair.RULES, "answer.json")
        self.assertEqual(api.call_count, 3)
        self.assertEqual(result["records"], 36)
        self.assertFalse(result["verified"])  # the worker itself only checks structure
        self.assertTrue(lean_pair.verify(work / "answer.json"))
