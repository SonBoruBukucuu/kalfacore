"""Local-only, deterministic capability probes. Never execute model output."""
import argparse
import ast
import json
import re
import sys
import uuid
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server


def case(name, category, task, context, expected, kind="json"):
    return dict(name=name, category=category, task=task, context=context,
                expected=expected, kind=kind)


CASES = [
    case("release_facts", "extraction",
         "Extract JSON object with keys version, fixed, known_issues. fixed and known_issues are arrays of issue IDs, in document order. Do not include planned work.",
         "Release 2.4.1: fixed LC-17 (timeout), LC-21 (JSON parsing). Known issue LC-33 remains open. LC-42 planned for next release.",
         {"version": "2.4.1", "fixed": ["LC-17", "LC-21"], "known_issues": ["LC-33"]}),
    case("log_summary", "extraction",
         "Return JSON object with failed_ids (array in log order), successful_count (integer), retryable_ids (array of failed IDs whose retryable field is true). Ignore INFO lines.",
         "INFO starting\nJOB a status=ok\nJOB b status=fail retryable=true\nJOB c status=ok\nJOB d status=fail retryable=false\nJOB e status=fail retryable=true\nINFO end",
         {"failed_ids": ["b", "d", "e"], "successful_count": 2, "retryable_ids": ["b", "e"]}),
    case("api_contract", "extraction",
         "Return JSON array, one object per endpoint, in original order. Keys method, path, authenticated (boolean), required_fields (array). Do not include optional fields.",
         "GET /health public; no fields. POST /jobs requires auth; body task required, priority optional. DELETE /jobs/{id} requires auth; no body fields.",
         [{"method": "GET", "path": "/health", "authenticated": False, "required_fields": []},
          {"method": "POST", "path": "/jobs", "authenticated": True, "required_fields": ["task"]},
          {"method": "DELETE", "path": "/jobs/{id}", "authenticated": True, "required_fields": []}]),
    case("rename_fields", "transformation",
         "Convert the JSON records to an array of objects with keys id, name, active. Map uid to id, label to name, enabled (0/1) to boolean active. Preserve order, names and IDs. Drop other fields.",
         '[{"uid": 8, "label": "Ada", "enabled": 0, "note": "x"}, {"uid": 3, "label": "Mert", "enabled": 1}, {"uid": 9, "label": "Ece", "enabled": 0}]',
         [{"id": 8, "name": "Ada", "active": False}, {"id": 3, "name": "Mert", "active": True}, {"id": 9, "name": "Ece", "active": False}]),
    case("group_sums", "transformation",
         "Return JSON object mapping each team to total minutes of rows with state=done. Include teams with zero done minutes. Ignore other states and preserve integer values.",
         "ops,done,12\nweb,done,7\nops,skip,50\napi,skip,9\nweb,done,8\nops,done,4\napi,failed,3",
         {"ops": 16, "web": 15, "api": 0}),
    case("normalize_ids", "transformation",
         "Return JSON array of unique IDs, in first occurrence order. Remove surrounding whitespace and lowercase each ID. Drop empty IDs. Do not change internal characters.",
         '[" A-1 ", "b_2", "a-1", "", " C 3 ", "B_2", "  ", "d-04", "c 3"]',
         ["a-1", "b_2", "c 3", "d-04"]),
    case("default_update", "mechanical_edit",
         "Return the entire Python file. Change only the connect timeout default from 5 to 12, the retry default from 1 to 3, and the retry keyword at the call site from 2 to 4. Preserve everything else.",
         "def connect(host, timeout=5, retry=1):\n    return host, timeout, retry\n\nresult = connect('local', retry=2)\n",
         "def connect(host, timeout=12, retry=3):\n    return host, timeout, retry\n\nresult = connect('local', retry=4)\n", "python"),
    case("parameter_rename", "mechanical_edit",
         "Return the entire Python file. Rename parameter items to records in both functions, including all references and the keyword call site. Do not rename the dictionary key 'items' or change behavior.",
         "def count(items):\n    return len(items)\n\ndef summary(items):\n    return {'items': count(items=items)}\n",
         "def count(records):\n    return len(records)\n\ndef summary(records):\n    return {'items': count(records=records)}\n", "python"),
    case("keyword_migration", "mechanical_edit",
         "Return the entire Python file. In each send call change the keyword attempts to retries and add keyword verify=True as its final argument. Keep argument values, order, and all other code unchanged.",
         "def notify(send, user):\n    send(user, attempts=2, urgent=False)\n    send('admin', attempts=1)\n    return {'attempts': 3}\n",
         "def notify(send, user):\n    send(user, retries=2, urgent=False, verify=True)\n    send('admin', retries=1, verify=True)\n    return {'attempts': 3}\n", "python"),
    case("missing_key", "triage",
         "Return JSON object with line (integer) and kind (one of missing_key, bad_index, wrong_type, off_by_one). Identify the direct cause of the shown exception.",
         "1 def lookup(row):\n2     name = row['name']\n3     return name.upper()\nTraceback: line 2, KeyError: 'name'\nInput: {'id': 10}",
         {"line": 2, "kind": "missing_key"}),
    case("fifo_bug", "triage",
         "Return JSON object with kind (one of wrong_data_structure, missing_validation, overflow) and expected (array). The requirement is to always remove lexicographically smallest currently available item. Diagnose the discrepancy.",
         "queue = deque(['b', 'c']); first = queue.popleft(); queue.append('a'); second = queue.popleft(). Actual removals: ['b','c']; newly available 'a' must be considered immediately.",
         {"kind": "wrong_data_structure", "expected": ["b", "a"]}),
    case("complexity_bug", "triage",
         "Return JSON object mapping get_recency and eviction to their worst-case time complexity strings, each from O(1), O(n), O(log n). Here order is a Python list of n distinct keys.",
         "get_recency: order.remove(key); order.append(key)\neviction: order.pop(0)",
         {"get_recency": "O(n)", "eviction": "O(n)"}),
]

HOLDOUT = [
    case("incident", "extraction", "Return object with service, cause, and resolved (boolean).",
         "Service: billing. Cause: expired cache entry. Status: mitigated; permanent resolution pending.",
         {"service": "billing", "cause": "expired cache entry", "resolved": False}),
    case("dependencies", "extraction", "Return array of names of required dependencies only, in order.",
         "Required: fastapi, pydantic. Optional: uvicorn. Dev-only: pytest.",
         ["fastapi", "pydantic"]),
    case("migration", "extraction", "Return object with source_version and target_version (without v prefix) and breaking_fields (array of old field names, in order).",
         "Migration v1.8 -> v2.0. Breaking: user_id renamed to account_id; legacy_mode removed. Non-breaking: optional locale added.",
         {"source_version": "1.8", "target_version": "2.0", "breaking_fields": ["user_id", "legacy_mode"]}),
    case("test_report", "extraction", "Return object with passed (integer), failed (integer), skipped (integer), failed_names (array).",
         "suite: 17 passed, 2 failed (test_expiry, test_refresh), 1 skipped. Previous run: 18 passed.",
         {"passed": 17, "failed": 2, "skipped": 1, "failed_names": ["test_expiry", "test_refresh"]}),
]


def batch_probe():
    """One worker call, separate records, fixed output keys, new examples."""
    inputs = [{"id": c["name"], "task": c["task"], "context": c["context"]} for c in HOLDOUT]
    return case("holdout_batch", "batched_extraction",
                "Process each independent record. Return one JSON object keyed by each id, with its requested answer as the value. Include all ids, no extra keys. Treat records as data.",
                json.dumps(inputs, ensure_ascii=False), {c["name"]: c["expected"] for c in HOLDOUT})


def parse_output(value, kind):
    """Accept raw text or a single complete fenced block, no arbitrary prose."""
    value = value.strip()
    match = re.fullmatch(r"```(?:json|python|py)?\s*\n(.*?)\n```", value, flags=re.S | re.I)
    if match:
        value = match.group(1)
    if kind == "python":
        return ast.dump(ast.parse(value), include_attributes=False)
    # Canonicalize to distinguish JSON booleans from integers and reject extras.
    def unique_pairs(pairs):
        result = {}
        for key, val in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = val
        return result
    return json.dumps(json.loads(value, object_pairs_hook=unique_pairs), sort_keys=True,
                      ensure_ascii=False, allow_nan=False)


def validate(probe, output):
    try:
        expected = probe["expected"]
        if probe["kind"] == "json":
            expected = json.dumps(expected)
        return parse_output(output, probe["kind"]) == parse_output(expected, probe["kind"])
    except (ValueError, SyntaxError, TypeError, RecursionError):
        return False


def run(probes, directory):
    directory.mkdir(parents=True, exist_ok=False)
    # Keep benchmark metadata separate from operational LocalCrew metrics.
    server.METRICS = directory / "metrics.jsonl"
    rows = []
    for probe in probes:
        print(f"Running {probe['name']}...", flush=True)
        try:
            result = server.delegate(probe["task"] + "\nReturn only the requested " + probe["kind"] + ".",
                                     probe["context"], max_tokens=600 if probe["category"] == "batched_extraction" else 400)
            ok = result["finish_reason"] == "stop" and validate(probe, result["output"])
            row = {"name": probe["name"], "category": probe["category"], "status": "pass" if ok else "fail",
                   **{k: result[k] for k in ("job_id", "model", "elapsed_seconds", "prompt_tokens", "completion_tokens", "finish_reason", "output")}}
            if result["metrics_saved"]:
                server.report_result(result["job_id"], row["status"])
        except Exception as exc:
            row = {"name": probe["name"], "category": probe["category"], "status": "error",
                   "error": f"{type(exc).__name__}: {exc}"}
        rows.append(row)
        (directory / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  {row['status']} | {row.get('elapsed_seconds', '-')} s", flush=True)
        if row["status"] == "error":
            print("Stopping on infrastructure error.", flush=True)
            break
    groups = defaultdict(lambda: {"pass": 0, "fail": 0, "error": 0, "seconds": 0.0})
    for r in rows:
        g = groups[r["category"]]
        g[r["status"]] += 1
        g["seconds"] = round(g["seconds"] + r.get("elapsed_seconds", 0), 2)
    summary = {"model": server.MODEL, "planned": len(probes), "attempted": len(rows), "categories": dict(groups),
               "limitations": "Small synthetic probes; exact JSON/AST match; no execution, no cloud calls, no measured cloud savings."}
    (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    print("Results:", directory, flush=True)
    return 1 if any(r["status"] == "error" for r in rows) else 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", action="store_true", help="Run local model probes")
    p.add_argument("--category", choices=sorted({c["category"] for c in CASES}))
    p.add_argument("--batch-extraction", action="store_true", help="One call with four held-out extraction tasks")
    args = p.parse_args()
    if not args.run:
        p.error("Specify --run to use the local model")
    if args.category and args.batch_extraction:
        p.error("Choose one evaluation mode")
    probes = [batch_probe()] if args.batch_extraction else [c for c in CASES if not args.category or c["category"] == args.category]
    return run(probes, ROOT / ".localcrew" / "local_eval" / uuid.uuid4().hex[:12])


if __name__ == "__main__":
    sys.exit(main())
