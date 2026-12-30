import json
import unittest
from unittest.mock import patch

import smart_router as router


class SmartRouterTests(unittest.TestCase):
    def semantic(self, **updates):
        return {"id": "batch", "kind": "extraction", "risk": "low", "check": "exact_oracle",
                "batch_size": 36, "local_authorized": True, "mode": "experiment", "workflow": "compact_batch",
                "workload": "record_extraction", "independent_units": True, **updates}

    def exact(self, op="count", items=None, **updates):
        return {"id": "exact", "kind": "deterministic", "risk": "low", "operation": op,
                "items": [1, 2, 3] if items is None else items, **updates}

    def test_exact_operations(self):
        for operation, items, expected in [("count", [1, 1, None], 3), ("count", [], 0),
            ("sort_strings", ["z", "a", "a"], ["a", "a", "z"]),
            ("unique_strings", ["z", "a", "z"], ["z", "a"]),
            ("sum_ints", [2**63-1, 2**63-1, -1], 2**64-3), ("sum_ints", [], 0)]:
            with self.subTest(operation=operation):
                self.assertEqual(router.run_exact(self.exact(operation, items)), expected)

    def test_plan_default_never_executes(self):
        with patch.object(router, "run_exact", side_effect=AssertionError("unexpected execution")):
            report = router.plan({"tasks": [self.exact(), self.semantic()]})
        self.assertEqual([d["route"] for d in report["decisions"]], ["python", "local_candidate"])
        self.assertNotIn("result", report["decisions"][0])
        self.assertEqual((report["local_model_calls"], report["cloud_model_calls"]), (0, 0))

    def test_explicit_execution_only_pure_operations(self):
        report = router.plan({"tasks": [self.exact(), self.semantic()]}, True)
        self.assertEqual(report["decisions"][0]["result"], 3)
        self.assertNotIn("result", report["decisions"][1])

    def test_local_gates(self):
        self.assertEqual(router.decide(self.semantic())["route"], "local_candidate")
        for updates in ({"mode": "production"}, {"local_authorized": False}, {"risk": "high"},
                        {"risk": "unknown"}, {"batch_size": 1}, {"check": "human_review"},
                        {"check": "tests"}, {"check": "none"}, {"workflow": "interactive_mcp"},
                        {"workflow": "unspecified"}, {"independent_units": False}, {"batch_size": 35}):
            with self.subTest(updates=updates):
                self.assertEqual(router.decide(self.semantic(**updates))["route"], "parent_review")

    def test_supported_worker_kinds(self):
        self.assertEqual(router.decide(self.semantic(kind="classification"))["route"], "parent_review")
        self.assertEqual(router.decide(self.semantic(kind="code_edit", check="tests"))["route"], "parent_review")
        self.assertEqual(router.decide(self.semantic(kind="code_edit", workload="mechanical_migration", batch_size=12))["route"], "local_candidate")
        for kind in ("architecture", "code_review", "other"):
            self.assertEqual(router.decide(self.semantic(kind=kind))["route"], "parent_review")

    def test_validated_local_only_is_explicit_not_production(self):
        task = self.semantic(mode="validated_local_only", batch_size=1)
        self.assertEqual(router.decide(task)["route"], "local_candidate")
        self.assertEqual(router.decide({**task, "local_authorized": False})["route"], "parent_review")
        self.assertEqual(router.decide({**task, "risk": "high"})["route"], "parent_review")

    def test_replay_measured_workload_shapes(self):
        cases = [
            (self.semantic(), "local_candidate"),
            (self.semantic(kind="code_edit", workload="mechanical_migration", batch_size=12), "local_candidate"),
            (self.semantic(kind="code_edit", workload="mechanical_migration", batch_size=11), "parent_review"),
            (self.semantic(kind="code_edit", workload="general", batch_size=3, check="tests", workflow="interactive_mcp", independent_units=False), "parent_review"),
            (self.semantic(kind="code_edit", workload="general", batch_size=1, check="tests", workflow="interactive_mcp"), "parent_review"),
            (self.semantic(batch_size=36, workload="general"), "parent_review"),
        ]
        for task, expected in cases:
            with self.subTest(task=task):
                self.assertEqual(router.decide(task)["route"], expected)

    def test_blocked_failed_passed_take_precedence(self):
        for outcome, route in (("blocked", "stop"), ("failed", "parent_review"), ("passed", "complete")):
            for task in (self.semantic(outcome=outcome), self.exact(outcome=outcome)):
                self.assertEqual(router.decide(task)["route"], route)
                with self.assertRaises(ValueError):
                    router.run_exact(task)

    def test_safe_defaults(self):
        self.assertEqual(router.decide({"id": "x", "kind": "extraction"})["route"], "parent_review")
        self.assertEqual(router.decide(self.exact(risk="unknown"))["route"], "parent_review")

    def test_reject_invalid_tasks(self):
        invalid = [self.semantic(local_authorized="true"), self.semantic(batch_size=True),
                   self.semantic(batch_size=129), self.semantic(kind=[]), self.semantic(check={}),
                   self.semantic(command="echo unsafe"), self.semantic(items=[]), self.semantic(independent_units="true"),
                   self.semantic(workflow="unknown"), self.semantic(workload="invented"),
                   self.exact(op="eval"), self.exact("sum_ints", [True]),
                   self.exact("sum_ints", [2**63]), self.exact("sort_strings", [1]),
                   self.exact("count", [{}]), self.exact("count", list(range(4097))),
                   self.exact("count", ["x" * 1025]), self.semantic(id="../bad")]
        for task in invalid:
            with self.subTest(task=str(task)[:80]), self.assertRaises(ValueError):
                router.decide(task)

    def test_manifest_preflight_all_before_execution(self):
        for manifest in ({"tasks": []}, {"tasks": [self.exact(), self.exact()]},
                         {"tasks": [self.exact(), self.semantic(kind="invalid")]}, {"tasks": [], "extra": 1}):
            with patch.object(router, "run_exact", side_effect=AssertionError("must preflight")), self.assertRaises(ValueError):
                router.plan(manifest, True)

    def test_json_duplicate_and_nonfinite_rejected(self):
        with self.assertRaises(ValueError):
            json.loads('{"id":"a","id":"b"}', object_pairs_hook=router.unique_object)
        with self.assertRaises(ValueError):
            json.loads('{"value":NaN}', parse_constant=router.invalid_constant)


if __name__ == "__main__":
    unittest.main()
