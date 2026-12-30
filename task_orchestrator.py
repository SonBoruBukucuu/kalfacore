"""Coordinate reviewed independent tasks and validate staged artifacts.

No live model entry point: the local runner is injected by the offline replay
and tests. Never auto-call a cloud model or reroute a blocked task.
"""
import hashlib
import json
from pathlib import Path

import local_queue
import server
import smart_router


def canonical(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def check_oracle(expected, job):
    if not isinstance(expected, dict) or set(expected) != set(job["keys"]):
        raise ValueError("Oracle keys do not match job")
    for record in expected.values():
        if not isinstance(record, dict) or set(record) != set(job["fields"]):
            raise ValueError("Oracle fields do not match job")
        if any(type(v) not in (str, int, float, bool, type(None)) for v in record.values()):
            raise ValueError("Oracle values must be JSON scalars")
    if len(canonical(expected)) > 16000:
        raise ValueError("Oracle exceeds size limit")


def prepare(manifest, root):
    """Preflight all task metadata, file inputs and independent answer fixtures."""
    if not isinstance(manifest, dict) or set(manifest) != {"tasks"}:
        raise ValueError("Expected a tasks manifest")
    tasks = manifest["tasks"]
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 32:
        raise ValueError("Expected 1–32 independent tasks")
    entries = []
    seen = set()
    for entry in tasks:
        if not isinstance(entry, dict) or not {"routing"} <= set(entry) <= {"routing", "job", "expected"}:
            raise ValueError("Invalid orchestrator task")
        routing = smart_router.validate_task(entry["routing"])
        if routing["id"] in seen:
            raise ValueError("Duplicate task ID")
        seen.add(routing["id"])
        decision = smart_router.decide(routing)
        semantic = decision["route"] == "local_candidate" and routing["kind"] in {"extraction", "classification"}
        if semantic:
            if set(entry) != {"routing", "job", "expected"}:
                raise ValueError("Local semantic task needs a job and independent oracle")
            job = entry["job"]
            if not isinstance(job, dict) or job.get("id") != routing["id"]:
                raise ValueError("Job ID must match route")
        elif set(entry) != {"routing"}:
            raise ValueError("Only eligible semantic tasks accept local job payloads")
        entries.append({"routing": routing, "decision": decision, **({"job": entry["job"], "expected": entry["expected"]} if semantic else {})})
    # A known execution denial blocks the entire workflow before reading inputs.
    if any(e["decision"]["route"] == "stop" for e in entries):
        return entries
    semantic_jobs = [e["job"] for e in entries if "job" in e]
    if semantic_jobs:
        old_root = server.ROOT
        try:
            server.ROOT = str(Path(root).resolve(strict=True))
            jobs = local_queue.prepare({"jobs": semantic_jobs})
        finally:
            server.ROOT = old_root
        by_id = {j["id"]: j for j in jobs}
        for entry in entries:
            if "job" in entry:
                job = by_id[entry["routing"]["id"]]
                if len(job["keys"]) != entry["routing"]["batch_size"]:
                    raise ValueError("Declared batch size does not match job")
                check_oracle(entry["expected"], job)
                # Canonical copy freezes the caller-supplied answer fixture.
                entry["expected"] = canonical(entry["expected"])
                entry["job"] = job
    return entries


def verify_receipt(receipt, directory, expected):
    """Check a new, contained staged artifact, hash and type-sensitive exact oracle."""
    if not isinstance(receipt, dict) or receipt.get("staged") is not True:
        raise ValueError("Artifact not staged")
    if receipt.get("structural_valid") is not True:
        raise ValueError("Invalid artifact structure")
    folder = directory / "artifacts"
    path = Path(receipt["artifact"])
    if folder.resolve() != folder or path.is_symlink():
        raise ValueError("Unexpected artifact path")
    path = path.resolve(strict=True)
    if path.parent != folder or path.suffix != ".json" or not path.is_file():
        raise ValueError("Unexpected artifact path")
    with path.open("rb") as handle:
        raw = handle.read(16001)
    digest = hashlib.sha256(raw).hexdigest()
    if len(raw) > 16000 or digest != receipt.get("sha256"):
        raise ValueError("Artifact size or hash mismatch")
    candidate = json.loads(raw.decode("utf-8"), object_pairs_hook=smart_router.unique_object,
                           parse_constant=smart_router.invalid_constant)
    return canonical(candidate) == expected, digest


def execute(manifest, root, directory, *, local_runner=None):
    """Run a single isolated workflow. Inject a reviewed runner; no default API.

    The shipped CLI only supplies a synthetic replay runner. A parent route is
    a compact handoff, not an invocation. A failure halts further dispatch.
    """
    entries = prepare(manifest, root)
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    report = {"version": "0.8", "planned": len(entries), "jobs": [], "status": "running",
              "local_runner_attempts": 0, "automatic_cloud_calls": 0,
              "note": "Exact fixture verification only; no measured cloud savings."}

    def save():
        (directory / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if any(e["decision"]["route"] == "stop" for e in entries):
        report["status"] = "blocked"
        report["jobs"] = [{"id": e["routing"]["id"], "route": e["decision"]["route"],
                           "status": "blocked" if e["decision"]["route"] == "stop" else "not_run"} for e in entries]
        save()
        return report

    halted = False
    for i, entry in enumerate(entries, 1):
        task, decision = entry["routing"], entry["decision"]
        route = decision["route"]
        row = {"id": task["id"], "route": route, "reason": decision["reason"]}
        report["jobs"].append(row)
        try:
            if halted:
                row["status"] = "not_run"
            elif task["outcome"] == "failed":
                row["status"] = "needs_parent_review"
                halted = True
            elif route == "python":
                raw = canonical(smart_router.run_exact(task)) + b"\n"
                name = f"exact-{i}.json"
                with (directory / name).open("xb") as handle:
                    handle.write(raw)
                row.update(status="completed_exact", artifact=name, sha256=hashlib.sha256(raw).hexdigest())
            elif route == "complete":
                row["status"] = "caller_reported_pass"
            elif route != "local_candidate" or "job" not in entry:
                row["status"] = "needs_parent_review"
            elif local_runner is None:
                row["status"] = "runner_unavailable"
                halted = True
            else:
                run_dir = directory / f"local-{i}"
                report["local_runner_attempts"] += 1
                summary = local_runner([entry["job"]], run_dir)
                jobs = summary.get("jobs", [])
                if (summary.get("attempted") != 1 or len(jobs) != 1 or jobs[0].get("id") != task["id"]
                        or jobs[0].get("status") != "staged_unverified"):
                    raise ValueError("Local job did not stage a valid artifact")
                receipt = jobs[0]["receipt"]
                passed, digest = verify_receipt(receipt, run_dir, entry["expected"])
                row.update(status="oracle_pass" if passed else "oracle_fail", sha256=digest,
                           artifact=Path(receipt["artifact"]).resolve().relative_to(directory).as_posix())
                if not passed:
                    halted = True
        except Exception as exc:
            # Never retry or leak payloads from a failed runner.
            row.update(status="error", error_type=type(exc).__name__)
            halted = True
        save()
    statuses = {row["status"] for row in report["jobs"]}
    report["status"] = ("stopped" if halted else "needs_review" if statuses & {"needs_parent_review", "caller_reported_pass"} else "completed")
    save()
    return report
