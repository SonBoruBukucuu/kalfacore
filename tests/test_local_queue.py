import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import local_queue as queue
import server


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "notes.txt").write_text("a: open", encoding="utf-8")
        self.job = {"id": "first", "task": "Extract status", "files": ["notes.txt"],
                    "keys": ["a"], "fields": ["status"]}

    def test_preflight_and_snapshot(self):
        with patch.object(server, "ROOT", str(self.root)):
            jobs = queue.prepare({"jobs": [self.job]})
            (self.root / "notes.txt").write_text("a: fixed", encoding="utf-8")
            self.assertIn("a: open", jobs[0]["context"])
            for bad in ({"jobs": [self.job, self.job]},
                        {"jobs": [{**self.job, "files": ["../notes.txt"]}]},
                        {"jobs": [{**self.job, "command": "do something"}]}):
                with self.assertRaises(ValueError):
                    queue.prepare(bad)

    def test_receipts_and_failure_stop(self):
        with patch.object(server, "ROOT", str(self.root)), patch.object(server, "api") as api:
            prepared = queue.prepare({"jobs": [self.job, {**self.job, "id": "second"}, {**self.job, "id": "third"}]})
            api.side_effect = [
                {"choices": [{"message": {"content": '{"a":{"status":"open"}}'}, "finish_reason": "stop"}]},
                {"choices": [{"message": {"content": '{"unexpected":{}}'}, "finish_reason": "stop"}]},
            ]
            original_metrics = server.METRICS
            summary = queue.execute(prepared, self.root / "run")
            self.assertEqual(server.METRICS, original_metrics)
            self.assertEqual(api.call_count, 2)
            self.assertEqual([j["status"] for j in summary["jobs"]], ["staged_unverified", "invalid"])
            self.assertFalse(summary["jobs"][0]["receipt"]["verified"])
            self.assertEqual(json.loads((self.root / "run" / "summary.json").read_text())["attempted"], 2)
            self.assertNotIn('"status": "open"', json.dumps(summary))

    def test_duplicate_manifest_keys(self):
        with self.assertRaises(ValueError):
            json.loads('{"jobs":[],"jobs":[]}', object_pairs_hook=queue.unique)
