"""Opt-in comparison of a known-schema local record worker vs direct Codex.

Both cloud arms disable LocalCrew MCP. The local arm uses one ordinary CLI
command; the same external oracle checks both outputs. No automatic fallback.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import record_worker
from benchmarks import run_pair
from benchmarks import edit_fixture

FIELDS = ["status", "priority", "component", "owner", "fixed_version"]
RULES = ("Extract status (open/fixed/duplicate), priority (P0/P1/P2/P3), component (api/ui/storage/docs), "
         "owner (current name or JSON null if unassigned), fixed_version (actual released fix version string, "
         "or JSON null if none). Use latest stated priority and owner; ignore targets, affected and planned versions.")
# Additional independent notes, different owners, status changes and versions.
NEW = [
    ("LC-201", "Docs examples are outdated; ticket remains open at P2. Owner Cem. Planned for 4.4.", "open", "P2", "docs", "Cem", None),
    ("LC-202", "Storage cleanup: resolved in 4.1.3. P1. Unassigned after closure.", "fixed", "P1", "storage", None, "4.1.3"),
    ("LC-203", "API endpoint P3. Closed as duplicate; current owner Selin. No release for this issue.", "duplicate", "P3", "api", "Selin", None),
    ("LC-204", "UI focus regression was P0, now P1. Open. Assigned to Bora.", "open", "P1", "ui", "Bora", None),
    ("LC-205", "API ABI issue: P0, fix shipped in 4.2.0. Owner switched from Cem to Selin.", "fixed", "P0", "api", "Selin", "4.2.0"),
    ("LC-206", "Docs: duplicate, P3, no owner and no released fix.", "duplicate", "P3", "docs", None, None),
    ("LC-207", "Storage read defect: P2 still open. Owner Bora, tentative version 5.0.", "open", "P2", "storage", "Bora", None),
    ("LC-208", "UI layout issue fixed in 4.0.2; P3 and owned by Cem.", "fixed", "P3", "ui", "Cem", "4.0.2"),
    ("LC-209", "API rate limit still open. P1 now, previously P2. No assignee.", "open", "P1", "api", None, None),
    ("LC-210", "Storage P1: duplicate of another ticket. Owner Selin. No fix release stated.", "duplicate", "P1", "storage", "Selin", None),
    ("LC-211", "Docs typo fixed in 4.2.1, P3. Previously Bora, current owner Cem.", "fixed", "P3", "docs", "Cem", "4.2.1"),
    ("LC-212", "UI P2, open. Assigned to Selin; 4.1 affected, 4.3 target only.", "open", "P2", "ui", "Selin", None),
    ("LC-301", "UI keyboard P0 still open. Moved from Mira to Can. Release 6.1 planned.", "open", "P0", "ui", "Can", None),
    ("LC-302", "API parsing P2: fixed in 5.8.1. No current owner.", "fixed", "P2", "api", None, "5.8.1"),
    ("LC-303", "Docs: P1 reduced to P3. Closed as duplicate. Owner Mira, no released fix.", "duplicate", "P3", "docs", "Mira", None),
    ("LC-304", "Storage compaction P1. Open, assigned to Elif; target 6.0.", "open", "P1", "storage", "Elif", None),
    ("LC-305", "UI animation P2 fixed in 5.7.9. Owner Can, previous owner Mira.", "fixed", "P2", "ui", "Can", "5.7.9"),
    ("LC-306", "API P1 duplicate; unassigned, no shipped fix.", "duplicate", "P1", "api", None, None),
    ("LC-307", "Storage corruption P0, fixed in 5.9.4. Owner Mira.", "fixed", "P0", "storage", "Mira", "5.9.4"),
    ("LC-308", "Docs build P2 still open. Owner Elif. 6.2 only a proposed release.", "open", "P2", "docs", "Elif", None),
    ("LC-309", "UI contrast P3 closed as duplicate. Can currently owns the issue. No released fix.", "duplicate", "P3", "ui", "Can", None),
    ("LC-310", "API client P2 remains open. Old owner Elif; current owner Mira. Not released.", "open", "P2", "api", "Mira", None),
    ("LC-311", "Docs missing link P3. Fix released in 5.8; affected version 5.6. Unassigned.", "fixed", "P3", "docs", None, "5.8"),
    ("LC-312", "Storage delay P2 open, owner Can. Tentative fix target 6.0.", "open", "P2", "storage", "Can", None),
]
RECORDS = run_pair.EXTRACTION_RECORDS + NEW
FILES = ["records-1.txt", "records-2.txt", "records-3.txt"]
EXPECTED = {r[0]: dict(zip(FIELDS, r[2:])) for r in RECORDS}


def prepare(root, workload="record-extraction"):
    root.mkdir(parents=True, exist_ok=False)
    if workload == "mechanical-edit":
        lines = edit_fixture.input_lines()
        for i, name in enumerate(FILES):
            (root / name).write_text("\n".join(lines[i*4:(i+1)*4]) + "\n", encoding="utf-8")
        return {name: run_pair.digest(root / name) for name in FILES}
    for i, name in enumerate(FILES):
        (root / name).write_text("\n".join(f"{r[0]}: {r[1]}" for r in RECORDS[i*12:(i+1)*12]) + "\n", encoding="utf-8")
    return {name: run_pair.digest(root / name) for name in FILES}


def verify(path, workload="record-extraction"):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=record_worker.local_queue.unique)
        if workload == "mechanical-edit":
            return edit_fixture.matches(value)
        return value == EXPECTED
    except (OSError, ValueError, TypeError):
        return False


def case(codex, root, mode, workload="record-extraction"):
    work = root / mode
    before = prepare(work, workload)
    fields, rules = (edit_fixture.FIELDS, edit_fixture.RULES) if workload == "mechanical-edit" else (FIELDS, RULES)
    common = ("Convert the 36 issue notes in records-1.txt, records-2.txt, records-3.txt to one JSON object in answer.json, "
              "keyed by issue IDs. Exact five fields per record: " + RULES +
              " Include all IDs exactly once. Do not modify inputs or inspect other workspaces. An external oracle will verify the output; "
              "report only a short completion status, not the output. No internet or other cloud models.")
    if workload == "mechanical-edit":
        common = ("Process the 12 Python module records in records-1.txt, records-2.txt, records-3.txt into answer.json. "
                  + rules + " Include all IDs exactly once. Do not modify inputs or inspect other workspaces. "
                  "An external AST oracle will verify the output; report only a short completion status. No internet or other cloud models.")
    if mode == "hybrid":
        # The known schema is shared by both arms. Compose the fixed command locally;
        # Codex's one-time request/command cost is included, no separate planning turn.
        command = f'python -B "{ROOT / "record_worker.py"}" --root . --files {" ".join(FILES)} --fields {" ".join(fields)} --task "{rules}" --output answer.json --run'
        prompt = common + "\nUse this one ordinary shell command, without reading the input files or output into your context. Do not retry or bypass a denied call. Do not claim semantic verification.\n" + command
    else:
        prompt = common + "\nUse only ordinary workspace tools and the primary model, no local worker or other models."
    args = [codex, "exec", "--json", "--ephemeral", "--no-subagents", "--skip-git-repo-check", "--sandbox",
            "workspace-write", "--cd", str(work), "--color", "never", "-c", "mcp_servers.localcrew.enabled=false", prompt]
    events_path = root / (mode + ".jsonl")
    start = time.monotonic()
    with events_path.open("wb") as out, (root / (mode + ".stderr.txt")).open("wb") as err:
        try:
            code = subprocess.run(args, stdout=out, stderr=err, cwd=work, timeout=300, check=False).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    unchanged = all((work / name).is_file() and run_pair.digest(work / name) == digest for name, digest in before.items())
    local = []
    for p in (work / ".localcrew").glob("records-*/metrics.jsonl"):
        for line in p.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry.get("type") == "job":
                local.append(entry)
    events = run_pair.read_events(events_path)
    mcp = [e["item"] for e in events if e.get("type") == "item.completed" and e.get("item", {}).get("type") == "mcp_tool_call"]
    result = {"mode": mode, "workload": workload, "exit_code": code, "elapsed_seconds": round(time.monotonic() - start, 2),
              "cloud_usage": run_pair.summarize_usage(events), "local_jobs": local,
              "mcp_tools": [i.get("server") for i in mcp], "inputs_unchanged": unchanged,
              "validation": "pass" if verify(work / "answer.json", workload) else "fail"}
    print(json.dumps(result, indent=2), flush=True)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local-check", action="store_true", help="Only use the local model; no Codex tasks")
    mode.add_argument("--run", action="store_true", help="Explicitly use up to two cloud Codex tasks")
    p.add_argument("--workload", choices=("record-extraction", "mechanical-edit"), default="record-extraction")
    args = p.parse_args()
    root = ROOT / ".localcrew" / "lean_benchmarks" / uuid.uuid4().hex[:12]
    root.mkdir(parents=True)
    print("Results:", root, flush=True)
    if args.local_check:
        work = root / "local"
        prepare(work, args.workload)
        fields, rules = (edit_fixture.FIELDS, edit_fixture.RULES) if args.workload == "mechanical-edit" else (FIELDS, RULES)
        start = time.monotonic()
        receipt = record_worker.run_records(work, FILES, fields, rules, "answer.json")
        result = {"receipt": receipt, "elapsed_seconds": round(time.monotonic() - start, 2),
                  "workload": args.workload, "oracle_pass": verify(work / "answer.json", args.workload), "cloud_calls": 0}
        (root / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2), flush=True)
        return 0 if result["oracle_pass"] else 1
    codex = shutil.which("codex")
    if not codex:
        p.error("codex not available")
    reports = {}
    for kind in ("hybrid", "baseline"):
        reports[kind] = case(codex, root, kind, args.workload)
        r = reports[kind]
        valid_local = len(r["local_jobs"]) == 3 and all(j["status"] == "completed" for j in r["local_jobs"]) if kind == "hybrid" else not r["local_jobs"]
        if (r["exit_code"] != 0 or not r["cloud_usage"] or not r["inputs_unchanged"]
                or r["validation"] != "pass" or not valid_local or r["mcp_tools"]):
            print("Stopped before any further cloud run: check oracle, local execution and permissions.", flush=True)
            break
    (root / "summary.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")
    print(json.dumps(run_pair.compare_usage(reports), indent=2), flush=True)
    print("Summary:", root / "summary.json", flush=True)
    return 0 if len(reports) == 2 and all(r["validation"] == "pass" for r in reports.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
