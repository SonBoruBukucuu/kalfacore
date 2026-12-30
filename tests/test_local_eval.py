import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks import local_eval as ev
from benchmarks import run_pair


class LocalEvalTests(unittest.TestCase):
    def test_all_reference_answers(self):
        self.assertEqual(len(ev.CASES), 12)
        for c in ev.CASES:
            with self.subTest(c=c["name"]):
                value = json.dumps(c["expected"]) if c["kind"] == "json" else c["expected"]
                self.assertTrue(ev.validate(c, value))
                self.assertTrue(ev.validate(c, "```" + c["kind"] + "\n" + value + "\n```"))
                self.assertFalse(ev.validate(c, value + "\nThis is my answer."))

    def test_json_strict(self):
        c = {"kind": "json", "expected": {"active": True}}
        self.assertFalse(ev.validate(c, '{"active":1}'))
        self.assertFalse(ev.validate(c, '{"active":false,"active":true}'))
        self.assertFalse(ev.validate(c, '{"active":true,"extra":1}'))

    def test_batch_all_or_nothing(self):
        c = ev.batch_probe()
        self.assertEqual(len(c["expected"]), 4)
        self.assertTrue(ev.validate(c, json.dumps(c["expected"])))
        partial = dict(c["expected"])
        partial.pop("incident")
        self.assertFalse(ev.validate(c, json.dumps(partial)))

    def test_paired_extraction_oracle(self):
        self.assertEqual(len(run_pair.EXTRACTION_ANSWER), 12)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "answer.json"
            value = json.loads(json.dumps(run_pair.EXTRACTION_ANSWER))
            p.write_text(json.dumps(value), encoding="utf-8")
            self.assertTrue(run_pair.check_extraction(p))
            value["LC-101"]["fixed_version"] = "2.3"
            p.write_text(json.dumps(value), encoding="utf-8")
            self.assertFalse(run_pair.check_extraction(p))
            p.write_text('{"LC-101": {}, "LC-101": {}}', encoding="utf-8")
            self.assertFalse(run_pair.check_extraction(p))

    def test_ast_does_not_execute(self):
        c = {"kind": "python", "expected": "x = 1"}
        self.assertTrue(ev.validate(c, "x=1 # unchanged"))
        self.assertFalse(ev.validate(c, "x=1\nraise SystemExit(1)"))
        self.assertFalse(ev.validate(c, "x=("))

    def test_run_separates_metrics(self):
        c = ev.CASES[0]
        answer = {"output": json.dumps(c["expected"]), "job_id": "test", "model": "mock",
                  "elapsed_seconds": 0.1, "prompt_tokens": 5, "completion_tokens": 5,
                  "finish_reason": "stop", "metrics_saved": True}
        before = ev.server.METRICS
        try:
            with tempfile.TemporaryDirectory() as tmp, patch.object(ev.server, "delegate", return_value=answer), patch.object(ev.server, "report_result") as report:
                directory = Path(tmp) / "run"
                self.assertEqual(ev.run([c], directory), 0)
                self.assertEqual(ev.server.METRICS, directory / "metrics.jsonl")
                report.assert_called_once_with("test", "pass")
                self.assertEqual(json.loads((directory / "summary.json").read_text())["categories"]["extraction"]["pass"], 1)
        finally:
            ev.server.METRICS = before
