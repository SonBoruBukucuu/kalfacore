"""Execute an explicitly authorized queue of local JSON artifact jobs.

No cloud-model calls, generated-code execution, source edits, or automatic apply.
"""
import argparse
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path
import server


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("Duplicate manifest key")
        result[k] = v
    return result


def prepare(manifest):
    """Validate every job and snapshot approved input text before dispatch."""
    if not isinstance(manifest, dict) or set(manifest) != {"jobs"}:
        raise ValueError("Manifest must contain only jobs")
    jobs = manifest["jobs"]
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 8:
        raise ValueError("Provide one to eight jobs")
    seen = set()
    prepared = []
    required = {"id", "task", "files", "keys", "fields"}
    for job in jobs:
        if not isinstance(job, dict) or not required <= set(job) <= required | {"max_tokens"}:
            raise ValueError("Invalid job fields")
        job_id = job["id"]
        if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", job_id) or job_id in seen:
            raise ValueError("Job IDs must be unique simple names")
        seen.add(job_id)
        task = job["task"]
        if not isinstance(task, str) or not task.strip() or len(task) > 2500:
            raise ValueError("Invalid task")
        for name, limit in (("keys", 64), ("fields", 16)):
            values = job[name]
            if (not isinstance(values, list) or not 1 <= len(values) <= limit
                    or any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", v) for v in values)
                    or len(set(values)) != len(values)):
                raise ValueError("Invalid declared record keys or fields")
        budget = job.get("max_tokens", 1536)
        if type(budget) is not int or not 64 <= budget <= 1536:
            raise ValueError("Invalid token budget")
        files = job["files"]
        if (not isinstance(files, list) or not 1 <= len(files) <= 8
                or any(not isinstance(f, str) or Path(f).suffix.lower() not in {".txt", ".md", ".json", ".csv"} for f in files)):
            raise ValueError("Provide approved text, Markdown, JSON or CSV input files")
        context = server.read_context(files)
        # Conservative bound for task, schema, file text, and the bridge prompt.
        if len(task) + len(context) + len(json.dumps(job["keys"])) + len(json.dumps(job["fields"])) + 700 > server.LIMIT:
            raise ValueError("Job exceeds combined context budget")
        prepared.append({**job, "max_tokens": budget, "context": context})
    return prepared


def execute(prepared, directory):
    directory.mkdir(parents=True, exist_ok=False)
    old_metrics = server.METRICS
    server.METRICS = directory / "metrics.jsonl"
    receipts = []
    try:
        for job in prepared:
            try:
                receipt = server.delegate_json_artifact(job["task"], job["keys"], job["fields"],
                                                        context=job["context"], max_tokens=job["max_tokens"])
                if receipt.get("staged"):
                    artifact = Path(receipt["artifact"]).resolve()
                    if artifact.parent != (directory / "artifacts").resolve():
                        raise ValueError("Unexpected artifact path")
                    if hashlib.sha256(artifact.read_bytes()).hexdigest() != receipt["sha256"]:
                        raise ValueError("Artifact hash mismatch")
                row = {"id": job["id"], "status": "staged_unverified" if receipt.get("staged") else "invalid", "receipt": receipt}
            except Exception as exc:
                # Do not echo source text, model body or traceback.
                row = {"id": job["id"], "status": "error", "error_type": type(exc).__name__}
            receipts.append(row)
            summary = {"planned": len(prepared), "attempted": len(receipts), "cloud_calls": 0, "jobs": receipts,
                       "note": "Structural checks only. Review or independently validate facts before using drafts."}
            (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
            print(f"{job['id']}: {row['status']}", flush=True)
            if row["status"] != "staged_unverified":
                break  # no automatic retry or further dispatch after failure
        return summary
    finally:
        server.METRICS = old_metrics


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, help="Explicitly approved input root")
    p.add_argument("--manifest", required=True, help="Relative manifest JSON within that root")
    p.add_argument("--run", action="store_true", help="Authorize local-only API calls")
    args = p.parse_args()
    server.ROOT = str(Path(args.root).resolve(strict=True))
    try:
        _, raw = server.read_project_file(args.manifest, max_bytes=16000)
        jobs = prepare(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique))
    except (ValueError, OSError, TypeError, UnicodeError) as exc:
        p.error(str(exc))
    print("Validated jobs:", ", ".join(job["id"] for job in jobs), flush=True)
    if not args.run:
        print("Dry run only. Add --run to dispatch to the local model.")
        return 0
    directory = Path(__file__).resolve().parent / ".localcrew" / "queues" / uuid.uuid4().hex[:12]
    summary = execute(jobs, directory)
    print("Summary:", directory / "summary.json", flush=True)
    return 0 if all(j["status"] == "staged_unverified" for j in summary["jobs"]) and summary["attempted"] == summary["planned"] else 1


if __name__ == "__main__":
    sys.exit(main())
