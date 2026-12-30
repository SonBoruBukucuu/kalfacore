"""Offline replay of v0.8 through the existing queue and mocked API."""
import argparse
import json
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import local_queue
import server
import task_orchestrator

INPUT_ROOT = ROOT / "examples" / "queue_demo"


def fixture():
    def semantic(job, expected):
        return {"routing": {"id": job["id"], "kind": "extraction", "risk": "low", "check": "exact_oracle",
                            "batch_size": len(job["keys"]), "local_authorized": True, "mode": "validated_local_only"},
                "job": job, "expected": expected}
    jobs = json.loads((INPUT_ROOT / "manifest.json").read_text(encoding="utf-8"))["jobs"]
    return {"tasks": [
        {"routing": {"id": "count", "kind": "deterministic", "risk": "low", "operation": "count", "items": ["R1", "R2", "I1", "I2"]}},
        semantic(jobs[0], {"R1": {"version": "1.6.2", "fixed_count": 2, "has_known_issues": True},
                           "R2": {"version": "1.7.0", "fixed_count": 1, "has_known_issues": False}}),
        semantic(jobs[1], {"I1": {"service": "Search", "resolved": False, "current_owner": "Ece"},
                           "I2": {"service": "Billing", "resolved": True, "current_owner": None}}),
        {"routing": {"id": "design", "kind": "architecture", "risk": "low"}}
    ]}


def replay(directory, fail=False):
    # Handwritten synthetic responses, deliberately separate from the oracles.
    bodies = [
        '{"R2":{"has_known_issues":false,"fixed_count":1,"version":"1.7.0"},"R1":{"version":"1.6.2","has_known_issues":true,"fixed_count":2}}',
        '{"I2":{"current_owner":null,"resolved":true,"service":"Billing"},"I1":{"service":"Search","resolved":false,"current_owner":"Ece"}}'
    ]
    if fail:
        bodies[0] = bodies[0].replace('"fixed_count":2', '"fixed_count":3')
    responses = [{"choices": [{"message": {"content": body}, "finish_reason": "stop"}]} for body in bodies]
    with patch.object(server, "api", side_effect=responses) as fake:
        report = task_orchestrator.execute(fixture(), INPUT_ROOT, directory, local_runner=local_queue.execute)
        report.update(simulated_api_calls=fake.call_count, real_model_calls=0, simulation=True)
    (Path(directory) / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fail-demo", action="store_true", help="Replay a syntactically valid but factually wrong answer")
    args = p.parse_args()
    base = ROOT / ".localcrew" / "orchestrator_replay"
    if base.resolve() != base:
        p.error("Unexpected replay directory")
    directory = base / uuid.uuid4().hex[:12]
    report = replay(directory, args.fail_demo)
    print(json.dumps(report, indent=2))
    print("Results:", directory)
    statuses = [j["status"] for j in report["jobs"]]
    expected = (["completed_exact", "oracle_fail", "not_run", "not_run"] if args.fail_demo else
                ["completed_exact", "oracle_pass", "oracle_pass", "needs_parent_review"])
    return 0 if statuses == expected and report["simulated_api_calls"] == (1 if args.fail_demo else 2) else 1


if __name__ == "__main__":
    raise SystemExit(main())
