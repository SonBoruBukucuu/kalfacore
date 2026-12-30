"""Offline, evidence-informed advisory task router; no model calls or file edits."""
import argparse
import json
import re
from pathlib import Path


KINDS = {"deterministic", "extraction", "classification", "code_edit", "code_review", "architecture", "other"}
OPERATIONS = {"count", "sort_strings", "unique_strings", "sum_ints"}
CHECKS = {"none", "exact_oracle", "tests", "human_review"}
MODES = {"production", "experiment", "validated_local_only"}
OUTCOMES = {"new", "failed", "passed", "blocked"}
WORKFLOWS = {"unspecified", "compact_batch", "interactive_mcp", "compact_dag"}
WORKLOADS = {"general", "record_extraction", "mechanical_migration", "bounded_python_project"}
# Conservative experimental eligibility gates, not learned break-even points.
MIN_EXTRACTION_UNITS = 36
MIN_MIGRATION_UNITS = 12
PILOT_PROJECT_FILES = 6  # observed scale, not a profitability threshold
REQUIRED = {"id", "kind"}
OPTIONAL = {"risk", "check", "batch_size", "local_authorized", "mode", "outcome", "operation", "items",
            "workflow", "workload", "independent_units", "catalog_reviewed"}
MAX_MANIFEST_BYTES = 256 * 1024


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError("Non-finite JSON number")


def choice(value, choices, name):
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"Invalid {name}")
    return value


def validate_task(task):
    if not isinstance(task, dict) or not REQUIRED <= set(task) <= REQUIRED | OPTIONAL:
        raise ValueError("Invalid task fields")
    task_id = task["id"]
    if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", task_id):
        raise ValueError("Invalid task ID")
    kind = choice(task["kind"], KINDS, "kind")
    risk = choice(task.get("risk", "unknown"), {"low", "high", "unknown"}, "risk")
    check = choice(task.get("check", "none"), CHECKS, "check")
    mode = choice(task.get("mode", "production"), MODES, "mode")
    outcome = choice(task.get("outcome", "new"), OUTCOMES, "outcome")
    workflow = choice(task.get("workflow", "unspecified"), WORKFLOWS, "workflow")
    workload = choice(task.get("workload", "general"), WORKLOADS, "workload")
    independent_units = task.get("independent_units", False)
    if type(independent_units) is not bool:
        raise ValueError("independent_units must be a boolean")
    catalog_reviewed = task.get("catalog_reviewed", False)
    if type(catalog_reviewed) is not bool:
        raise ValueError("catalog_reviewed must be a boolean")
    batch_size = task.get("batch_size", 1)
    if type(batch_size) is not int or not 1 <= batch_size <= 128:
        raise ValueError("Invalid batch_size")
    local_authorized = task.get("local_authorized", False)
    if type(local_authorized) is not bool:
        raise ValueError("local_authorized must be a boolean")
    if kind == "deterministic":
        op = choice(task.get("operation"), OPERATIONS, "operation")
        items = task.get("items")
        if not isinstance(items, list) or len(items) > 4096:
            raise ValueError("Expected up to 4096 items")
        if op in {"sort_strings", "unique_strings"}:
            if any(not isinstance(x, str) or len(x) > 1024 for x in items):
                raise ValueError("Expected bounded strings")
        elif op == "sum_ints":
            if any(type(x) is not int or not -(2**63) <= x < 2**63 for x in items):
                raise ValueError("Expected signed 64-bit integers, not booleans")
        elif any(type(x) not in {str, int, bool, type(None)} or
                 (type(x) is str and len(x) > 1024) or
                 (type(x) is int and not -(2**63) <= x < 2**63) for x in items):
            raise ValueError("Count accepts bounded JSON scalar items")
    elif "operation" in task or "items" in task:
        raise ValueError("Operation and items are only for deterministic tasks")
    return {**task, "risk": risk, "check": check, "mode": mode, "outcome": outcome,
            "batch_size": batch_size, "local_authorized": local_authorized, "workflow": workflow,
            "workload": workload, "independent_units": independent_units, "catalog_reviewed": catalog_reviewed}


def decide(task):
    """Return an advisory route, never dispatch a model. Caller supplies trusted labels."""
    t = validate_task(task)
    def result(route, reason, action):
        return {"id": t["id"], "route": route, "reason": reason, "next_action": action}
    if t["outcome"] == "blocked":
        return result("stop", "execution_blocked", "resolve_authorization_or_runtime_issue")
    if t["outcome"] == "failed":
        return result("parent_review", "verification_failed", "review_failure_no_automatic_retry")
    if t["outcome"] == "passed":
        return result("complete", "caller_reports_verified", "no_further_dispatch")
    if t["risk"] != "low":
        return result("parent_review", "risk_not_low", "review_scope_and_risk")
    if t["kind"] == "deterministic":
        return result("python", "known_exact_operation", "run_allowlisted_operation")
    if t["kind"] in {"architecture", "other"}:
        return result("parent_review", "not_a_bounded_worker_task", "parent_handle")
    if not t["local_authorized"]:
        return result("parent_review", "local_not_authorized", "parent_handle_or_request_authorization")
    if t["mode"] == "production":
        return result("parent_review", "cloud_savings_unproven", "parent_handle")
    if t["mode"] == "validated_local_only":
        if t["kind"] in {"extraction", "classification"} and t["check"] == "exact_oracle":
            return result("local_candidate", "caller_reports_validated_local_only", "use_existing_reviewed_local_worker_when_authorized")
        return result("parent_review", "local_only_workload_not_supported", "parent_handle")
    if t["workflow"] == "compact_dag":
        # One favorable synthetic compact-DAG pair: allow a narrowly matched
        # pilot, never a production savings promise or a generic batch dispatch.
        if (t["kind"] == "code_edit" and t["workload"] == "bounded_python_project"
                and t["batch_size"] == PILOT_PROJECT_FILES and t["check"] == "tests"
                and t["catalog_reviewed"] and not t["independent_units"]):
            return result("dag_candidate", "matched_compact_dag_pilot", "compile_and_review_project_plan")
        return result("parent_review", "outside_compact_dag_pilot_scope", "parent_handle")
    # A behavioral test pass is not evidence that interactive delegation saves cloud tokens.
    if t["workflow"] != "compact_batch":
        return result("parent_review", "interactive_or_unknown_transport_overhead", "parent_handle")
    if t["check"] != "exact_oracle":
        return result("parent_review", "no_cheap_exact_verifier", "parent_handle")
    if not t["independent_units"]:
        return result("parent_review", "dependent_or_unknown_units", "parent_handle")
    if t["kind"] == "extraction" and t["workload"] == "record_extraction":
        if t["batch_size"] < MIN_EXTRACTION_UNITS:
            return result("parent_review", "below_observed_extraction_scale", "parent_handle")
        return result("local_candidate", "matched_compact_extraction_experiment", "use_existing_reviewed_local_worker_when_authorized")
    if t["kind"] == "code_edit" and t["workload"] == "mechanical_migration":
        if t["batch_size"] < MIN_MIGRATION_UNITS:
            return result("parent_review", "below_observed_migration_scale", "parent_handle")
        return result("local_candidate", "matched_compact_migration_experiment", "use_reviewed_batch_edit_worker_if_available")
    return result("parent_review", "no_matching_paired_evidence", "parent_handle")


def run_exact(task):
    """Execute only a documented pure operation, after routing authorization checks."""
    if decide(task)["route"] != "python":
        raise ValueError("Task is not eligible for deterministic execution")
    items, op = task["items"], task["operation"]
    if op == "count":
        return len(items)
    if op == "sort_strings":
        return sorted(items)
    if op == "unique_strings":
        return list(dict.fromkeys(items))
    if op == "sum_ints":
        return sum(items)
    raise ValueError("Unsupported operation")


def plan(manifest, run_deterministic=False):
    if not isinstance(manifest, dict) or set(manifest) != {"tasks"}:
        raise ValueError("Manifest must contain only tasks")
    tasks = manifest["tasks"]
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 32:
        raise ValueError("Expected one to 32 tasks")
    prepared = [validate_task(t) for t in tasks]
    if len({t["id"] for t in prepared}) != len(prepared):
        raise ValueError("Duplicate task ID")
    decisions = [decide(t) for t in prepared]
    for task, decision in zip(prepared, decisions):
        if run_deterministic and decision["route"] == "python":
            decision["result"] = run_exact(task)
    return {"policy_version": "0.10", "decisions": decisions, "local_model_calls": 0,
            "cloud_model_calls": 0, "note": "Advisory routes only; no measured cloud savings."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="Explicitly reviewed task JSON")
    parser.add_argument("--run-deterministic", action="store_true", help="Return allowlisted pure-operation results")
    args = parser.parse_args()
    try:
        with args.manifest.open("rb") as handle:
            raw = handle.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ValueError("Manifest too large")
        manifest = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object,
                              parse_constant=invalid_constant)
        print(json.dumps(plan(manifest, args.run_deterministic), ensure_ascii=True, allow_nan=False, indent=2))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"Smart Router stopped: {type(exc).__name__}\n")


if __name__ == "__main__":
    main()
