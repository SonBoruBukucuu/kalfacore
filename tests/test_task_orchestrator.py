import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import local_queue
import server
import task_orchestrator as orchestration
from benchmarks import orchestrator_replay


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / "run"
        self.inputs = orchestrator_replay.INPUT_ROOT

    def test_successful_replay(self):
        report = orchestrator_replay.replay(self.target)
        self.assertEqual(report["status"], "needs_review")
        self.assertEqual([j["status"] for j in report["jobs"]],
                         ["completed_exact", "oracle_pass", "oracle_pass", "needs_parent_review"])
        self.assertEqual(report["simulated_api_calls"], 2)
        self.assertEqual(report["real_model_calls"], 0)
        for row in report["jobs"][:3]:
            self.assertEqual(hashlib.sha256((self.target / row["artifact"]).read_bytes()).hexdigest(), row["sha256"])
        self.assertNotIn("Ece", json.dumps(report))
        self.assertEqual(json.loads((self.target / "exact-1.json").read_text()), 4)

    def test_wrong_answer_stops_before_next_job(self):
        report = orchestrator_replay.replay(self.target, fail=True)
        self.assertEqual(report["status"], "stopped")
        self.assertEqual(report["simulated_api_calls"], 1)
        self.assertEqual([j["status"] for j in report["jobs"]], ["completed_exact", "oracle_fail", "not_run", "not_run"])

    def test_no_default_local_runner(self):
        with patch.object(server, "api", side_effect=AssertionError("no live calls")) as api:
            report = orchestration.execute(orchestrator_replay.fixture(), self.inputs, self.target)
        api.assert_not_called()
        self.assertEqual(report["jobs"][1]["status"], "runner_unavailable")
        self.assertEqual(report["local_runner_attempts"], 0)

    def test_blocked_batch_does_not_read_inputs_or_dispatch(self):
        manifest = orchestrator_replay.fixture()
        manifest["tasks"].append({"routing": {"id": "denied", "kind": "other", "outcome": "blocked"}})
        with patch.object(local_queue, "prepare", side_effect=AssertionError("no file access")), patch.object(local_queue, "execute") as runner:
            report = orchestration.execute(manifest, self.inputs, self.target, local_runner=runner)
        runner.assert_not_called()
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(all(j["status"] == "not_run" for j in report["jobs"][:-1]))
        self.assertFalse((self.target / "exact-1.json").exists())

    def test_all_preflight_before_work(self):
        manifest = orchestrator_replay.fixture()
        manifest["tasks"][2]["expected"] = {"fake": {}}
        with patch.object(local_queue, "execute") as runner, self.assertRaises(ValueError):
            orchestration.execute(manifest, self.inputs, self.target, local_runner=runner)
        runner.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_batch_size_and_job_id_match(self):
        for field, value in (("batch_size", 10), ("id", "mismatch")):
            manifest = orchestrator_replay.fixture()
            manifest["tasks"][1]["routing"][field] = value
            with self.assertRaises(ValueError):
                orchestration.prepare(manifest, self.inputs)

    def test_receipt_tamper_halts(self):
        answer = '{"R1":{"version":"1.6.2","fixed_count":2,"has_known_issues":true},"R2":{"version":"1.7.0","fixed_count":1,"has_known_issues":false}}'
        def tampered(jobs, directory):
            result = local_queue.execute(jobs, directory)
            Path(result["jobs"][0]["receipt"]["artifact"]).write_text("{}", encoding="utf-8")
            return result
        with patch.object(server, "api", return_value={"choices": [{"message": {"content": answer}, "finish_reason": "stop"}]}) as api:
            report = orchestration.execute(orchestrator_replay.fixture(), self.inputs, self.target, local_runner=tampered)
        self.assertEqual(api.call_count, 1)
        self.assertEqual(report["jobs"][1]["status"], "error")
        self.assertEqual(report["jobs"][2]["status"], "not_run")

    def test_oracle_type_sensitive(self):
        folder = self.target / "artifacts"
        folder.mkdir(parents=True)
        path = folder / "draft.json"
        raw = b'{"a":{"x":true}}'
        path.write_bytes(raw)
        receipt = {"staged": True, "structural_valid": True, "artifact": str(path), "sha256": hashlib.sha256(raw).hexdigest()}
        self.assertFalse(orchestration.verify_receipt(receipt, self.target, orchestration.canonical({"a": {"x": 1}}))[0])
        self.assertTrue(orchestration.verify_receipt(receipt, self.target, orchestration.canonical({"a": {"x": True}}))[0])
        receipt["artifact"] = str(self.root / "outside.json")
        (self.root / "outside.json").write_bytes(raw)
        with self.assertRaises(ValueError):
            orchestration.verify_receipt(receipt, self.target, b"{}")

    def test_existing_directory_never_overwritten(self):
        self.target.mkdir()
        marker = self.target / "summary.json"
        marker.write_text("keep")
        with self.assertRaises(FileExistsError):
            orchestration.execute(orchestrator_replay.fixture(), self.inputs, self.target)
        self.assertEqual(marker.read_text(), "keep")

    def test_prior_failure_halts_without_model_calls(self):
        manifest = orchestrator_replay.fixture()
        manifest["tasks"].insert(0, {"routing": {"id": "prior-failure", "kind": "other", "outcome": "failed"}})
        with patch.object(local_queue, "execute") as runner:
            report = orchestration.execute(manifest, self.inputs, self.target, local_runner=runner)
        runner.assert_not_called()
        self.assertEqual(report["status"], "stopped")
        self.assertTrue(all(j["status"] == "not_run" for j in report["jobs"][1:]))


if __name__ == "__main__":
    unittest.main()
