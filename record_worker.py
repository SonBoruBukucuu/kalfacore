"""One-call, local-only record extraction with explicit input and new output."""
import argparse
import hashlib
import json
import re
import uuid
from pathlib import Path

import local_queue
import server

HEADER = re.compile(r"^([A-Za-z0-9_.-]{1,80}):\s*\S")


def build_plan(root, files, fields, task, output):
    root = Path(root).resolve(strict=True)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}\.json", output):
        raise ValueError("Output must be a new, simple JSON filename in the approved root")
    target = root / output
    if target.exists() or target.is_symlink():
        raise ValueError("Output already exists; no overwrite")
    if not 1 <= len(files) <= 8 or len(set(files)) != len(files):
        raise ValueError("Provide one to eight distinct input files")
    previous = server.ROOT
    server.ROOT = str(root)
    try:
        seen = set()
        jobs = []
        for number, name in enumerate(files, 1):
            if Path(name).suffix.lower() != ".txt":
                raise ValueError("This worker accepts plain-text records")
            _, raw = server.read_project_file(name)
            body = raw.decode("utf-8-sig")
            keys = []
            for line in body.splitlines():
                if not line.strip():
                    continue
                match = HEADER.match(line)
                if not match:
                    raise ValueError("Each nonempty line needs a unique ID followed by a colon")
                key = match.group(1)
                if key in seen:
                    raise ValueError("Duplicate record ID")
                seen.add(key)
                keys.append(key)
            if not 1 <= len(keys) <= 16:
                raise ValueError("Use one to sixteen records per file")
            jobs.append({"id": f"batch-{number}", "task": task, "files": [name],
                         "keys": keys, "fields": fields, "max_tokens": 1536})
        prepared = local_queue.prepare({"jobs": jobs})
        # Ensure the dispatched text is consistent with the keys we just parsed.
        for job in prepared:
            actual = [m.group(1) for line in job["context"].splitlines() if (m := HEADER.match(line))]
            if actual != job["keys"]:
                raise ValueError("Input changed during preflight")
        return root, target, prepared, seen
    finally:
        server.ROOT = previous


def run_records(root, files, fields, task, output):
    root, target, prepared, keys = build_plan(root, files, fields, task, output)
    staging = root / ".localcrew"
    staging.mkdir(exist_ok=True)
    if staging.resolve() != staging:
        raise ValueError("Unexpected staging directory")
    directory = staging / ("records-" + uuid.uuid4().hex[:12])
    summary = local_queue.execute(prepared, directory)
    if summary["attempted"] != len(prepared) or any(j["status"] != "staged_unverified" for j in summary["jobs"]):
        raise ValueError("A local batch failed; no merged output created")
    merged = {}
    local_in = local_out = 0
    for row in summary["jobs"]:
        receipt = row["receipt"]
        artifact = Path(receipt["artifact"])
        raw = artifact.read_bytes()
        if hashlib.sha256(raw).hexdigest() != receipt["sha256"]:
            raise ValueError("Artifact changed")
        data = json.loads(raw, object_pairs_hook=local_queue.unique)
        if set(data) & set(merged):
            raise ValueError("Duplicate output key")
        merged.update(data)
        local_in += receipt.get("prompt_tokens") or 0
        local_out += receipt.get("completion_tokens") or 0
    if set(merged) != keys:
        raise ValueError("Output keys do not match input")
    raw = (json.dumps(merged, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
    with target.open("xb") as handle:
        handle.write(raw)
    return {"output": output, "records": len(merged), "sha256": hashlib.sha256(raw).hexdigest(),
            "local_jobs": len(prepared), "local_input_tokens": local_in, "local_output_tokens": local_out,
            "summary": str(directory / "summary.json"), "verified": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--files", nargs="+", required=True)
    p.add_argument("--fields", nargs="+", required=True)
    p.add_argument("--task", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--run", action="store_true")
    args = p.parse_args()
    try:
        if not args.run:
            _, _, jobs, keys = build_plan(args.root, args.files, args.fields, args.task, args.output)
            print(json.dumps({"dry_run": True, "batches": len(jobs), "records": len(keys)}))
            return 0
        print(json.dumps(run_records(args.root, args.files, args.fields, args.task, args.output)), flush=True)
        return 0
    except (OSError, ValueError, UnicodeError, TypeError) as exc:
        p.exit(1, f"Record worker stopped: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
