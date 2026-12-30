"""Opt-in local-only receipt benchmark using the same 12-record oracle."""
import argparse
import hashlib
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
from run_pair import EXTRACTION_INPUT, EXTRACTION_ANSWER, check_extraction

TASK = ("For each issue note extract status (open/fixed/duplicate), priority (P0/P1/P2/P3), "
        "component (api/ui/storage/docs), owner (current name or null if unassigned), "
        "fixed_version (actual released fix version string, not proposed target, or null if none). "
        "Use latest stated priority or owner; do not infer missing fields.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", action="store_true")
    if not p.parse_args().run:
        p.error("Use --run to call the loopback model")
    directory = ROOT / ".localcrew" / "artifact_eval" / uuid.uuid4().hex[:12]
    directory.mkdir(parents=True)
    server.METRICS = directory / "metrics.jsonl"
    print("Running one local artifact request...", flush=True)
    receipt = server.delegate_json_artifact(TASK, list(EXTRACTION_ANSWER),
                                           list(next(iter(EXTRACTION_ANSWER.values()))),
                                           context=EXTRACTION_INPUT)
    passed = False
    if receipt["staged"]:
        path = Path(receipt["artifact"])
        passed = (hashlib.sha256(path.read_bytes()).hexdigest() == receipt["sha256"]
                  and check_extraction(path))
    # This direct benchmark is the independent verifier, not an MCP approval bypass.
    # Record its outcome only in isolated benchmark results, not operational metrics.
    result = {"receipt": receipt, "oracle_pass": passed,
              "receipt_bytes_utf8": len(json.dumps(receipt, separators=(",", ":")).encode("utf-8")),
              "cloud_calls": 0}
    (directory / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)
    print("Results:", directory, flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
