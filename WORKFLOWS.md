# KalfaCore workflow reference

Delegate bounded coding tasks from a cloud-based coding agent to a local model. The initial target is Windows ARM64 + Qualcomm GenieX, with a dependency-free Python 3.10+ stdio MCP bridge.

**New users:** start with the [quick start](QUICKSTART.md). The clean-source install and direct stdio smoke tests passed on Windows ARM64/Python 3.12.10 with no third-party Python distributions, including a live TriDrake/Qwen4 request. The first public preview is being prepared as v0.10.0-beta.1 under MIT. Legacy `localcrew` identifiers remain unchanged for compatibility.

Read the [security model](SECURITY.md) before enabling file access or executing generated code. KalfaCore is not a sandbox. The bridge rejects linked paths/redirected storage and uses an allowlisted test subprocess environment; these controls are deliberately conservative and may reject linked workspaces or tests requiring custom environment variables. They do not provide isolation from hostile code or concurrent same-user filesystem manipulation.

## Run

Start GenieX with a cached model. Default endpoint: `http://127.0.0.1:18181/v1`; default model: `local/qwen3-coder`. Configure using `LOCALCREW_BASE_URL` and `LOCALCREW_MODEL` if needed. Only loopback HTTP connections are accepted; redirects and proxies are disabled.

For a running TriDrake loopback server, opt in with `LOCALCREW_BASE_URL=http://127.0.0.1:8484/v1`, `LOCALCREW_MODEL=qwen4-35b-a3b`, and `LOCALCREW_REASONING_EFFORT=none`. The optional effort field is omitted by default for GenieX compatibility. Keep tasks small, use independent tests, and reject truncated candidate outputs. This configuration does not establish cloud-token savings.

Register the server using `codex mcp add localcrew -- python <absolute-path-to-server.py>` or `agy mcp add localcrew -- python <absolute-path-to-server.py>`. Restart the client if needed. This prototype targets the legacy MCP initialize handshake (through 2025-11-25); client integration must be verified individually.

Tools: `localcrew_status`, `delegate`, `localcrew_metrics`, `localcrew_report_result`, `propose_edit`, `stage_edit`, `repair_edit`, `propose_package`, `repair_package`, `stage_package`. The worker only returns candidate text or a diff; it cannot execute commands or apply edits. Parent agent verifies the result. File reading is off by default; explicitly configure `LOCALCREW_ROOT` to a trusted project directory to enable limited relative-path reads. Do not use it for confidential inputs. Name-based filtering cannot detect all secrets. Results returned to a cloud parent may be sent to its provider.

v0.2 records job IDs, completion status, local token counts and duration in `.localcrew/metrics.jsonl` (gitignored). It does not persist prompts, result text or source paths. The parent may record pass/fail after independent validation. Aggregate metrics reflect instrumented calls only, and local token counts are not measured cloud savings. Failed validation before API dispatch is not counted as a generation attempt. This file grows with use; no rotation yet.

v0.3 adds `propose_edit`: a preview-only unified diff for one existing canonical relative file under `LOCALCREW_ROOT`. It accepts small (up to 6000 bytes) UTF-8 files with consistent LF/CRLF and a final newline, rejects invalid/truncated responses, checks Python syntax without executing it, detects source changes during generation, and returns the base SHA-256. No automatic application or shell execution. The parent must review and test the proposal, check the hash immediately before applying, and record pass/fail after independent verification. This is not a guarantee that the model preserves semantics.

v0.3.1 adds `stage_edit(job_id)`: save the valid proposal in the same MCP session to `.localcrew/staged/<job_id>.json` (gitignored). This intentionally stores the original and proposed source locally, unlike the metadata-only usage log. Do not stage confidential files. Staging never modifies the original. To apply, a human opens an interactive terminal, sets `LOCALCREW_ROOT` to the same approved project root, and runs `python server.py apply JOB_ID`. Review the displayed diff and explicitly type the indicated approval phrase. No apply tool is exposed over MCP. The source is checked again immediately before replacement; close concurrent editors to reduce race risk. The original remains in the staged record; automatic rollback and log rotation are not implemented. Run independent tests before and after any application. This is an approval boundary, not a sandbox against hostile programs running as the same user.

Initial benchmark from the author's Snapdragon X2 Elite Extreme: Qwen3-Coder-30B-A3B Q4_0, 42.3 tok/s synthetic decode (GenieX 0.14.0). This is not an end-to-end agent throughput measurement.

## Repair loop (v0.4)

1. Parent calls `propose_edit` with a precise task and independently reviews/tests the candidate without changing the source.
2. On a real failure, parent calls `localcrew_report_result(job_id, "fail")` and `repair_edit(job_id, feedback)`. The latter sends the original task, previous candidate and concise failure evidence to the same local model. Do not include sensitive data in feedback.
3. Independently validate the **new** diff against the original file and report pass/fail for the **new** job ID. If it fails again, repeat once. On success, optionally stage the verified candidate. On exhaustion, malformed/unchanged candidate, timeout or stale source, escalate to the parent.

Each valid changed proposal can be retried only once, with at most two retries in the chain within this MCP process. A failed API call consumes the attempted repair; deliberately creating a new initial proposal or restarting the process is outside this per-chain limit. Failed proposals and unverified repaired proposals cannot be staged. A previously staged proposal later marked failed cannot be applied through the approval CLI. The bridge itself neither runs tests nor executes generated code; the parent orchestrates verification and the retry steps. The repair metadata contains job IDs and outcome counts, never failure evidence or code. `repair_attempts`, `repair_verified_pass` and `repair_verified_fail` are local activity metrics, not measured cloud savings. For invalid initial proposals without a stored candidate, the parent may issue a fresh bounded request or escalate.

## Coordinated packages (v0.5)

Use `propose_package(files, task)` for small coordinated changes, for example `files=[{"path":"pricing.py","action":"edit"},{"path":"discount.py","action":"create"}]`. Specify every affected path explicitly. One to four files, 6000 bytes per file, 9000 input bytes across existing files and 12000 output bytes across candidates, subject to the overall prompt and output-token limits. Existing files preserve LF/CRLF; new files use LF. New files must be absent and their directories must already exist. Hidden/sensitive paths, unsupported extensions, case duplicates, unexpected model paths, deletion and malformed/truncated responses are rejected. Python syntax is checked, not semantics. All bases are checked again after generation and at staging; this is not a filesystem-wide atomic snapshot or security sandbox.

Independently validate the entire package in a disposable test workspace, including imports, unchanged behavior, and candidate hashes. Report the package job ID as pass or fail. Use `repair_package(job_id, feedback)` for a failed valid changed package, at most two retries in the same chain; every revision is diffed against the original bases. The repair metrics include both single-file and package repairs. A passing package may be saved with `stage_package(job_id)` to `.localcrew/staged_packages/<job_id>.json` (gitignored). Staging contains original and candidate text; do not stage confidential files. No source files are written, and no new target file is created. **There is no multi-file apply CLI or tool in v0.5.** Human review and a separate future transactional apply/rollback workflow are required; the existing single-file approval CLI is unchanged. Do not use it to apply packages. The model never runs commands or tests.

## Test

Run `python -m unittest discover -s tests -v` from this directory. For live smoke testing: `python tests/smoke_live.py` (requires running local model server).

## Experimental routing and local capability evaluation (v0.6 development)

The routing policy lives in `skills/localcrew/SKILL.md`. Prefer deterministic tools for exact transformations, the cloud parent for difficult reasoning, and consider a single bounded local call for batches of semantic extraction with inexpensive validation. This is an advisory policy, not an automatic classifier or an enforced MCP routing layer.

With the local server running, use `python benchmarks/local_eval.py --run` for 12 fixed synthetic probes, or `python benchmarks/local_eval.py --run --batch-extraction` for one batched call with four new extraction records. These commands invoke the existing loopback worker only, with no cloud-model calls. The validator compares JSON values (including types) and Python ASTs for mechanical edits; it never executes candidate code. Exact AST matching is intentionally strict and is not a general semantic-equivalence test. The separate, gitignored `.localcrew/local_eval/<run>/` directory stores synthetic inputs' outputs, status, timing and token metrics. Do not put confidential data into this benchmark. Results are small-sample capability probes, not measured cost or quota savings.

The first live 12-task run on Qwen3-Coder passed 8/12: extraction 3/3, transformation 1/3, mechanical edit 2/3, triage 2/3. The first extraction request took 19.28 seconds; all later requests took 0.70–2.42 seconds. No retries or cloud fallback were used in this evaluation.
The separate four-record extraction batch passed all four records in a single local call (3.41 seconds, 331 input / 128 output tokens).

Cloud comparison is separate: `python benchmarks/run_pair.py --run --workload batch-extraction` explicitly consumes up to two Codex tasks on an identical held-out 12-issue extraction fixture. The hybrid arm requests a single local batch, and the final JSON is checked against an independent exact oracle. The original graph workload remains the default. Review generated results and logs independently; cache counts do not directly determine subscription allowance.

The first paired extraction run verified both final answers and the raw Qwen draft (12/12 records). Baseline: 30.17 s, 68,033 cloud input / 1,028 output tokens; hybrid: 49.41 s, 93,534 input / 1,209 output. No repair was needed. Full draft transfer and re-serialization still had overhead; the result-reporting call was denied by the client's noninteractive approval policy. No savings were demonstrated.

### Compact artifact receipts (experimental)

`delegate_json_artifact(task, keys, fields, context="", files=None, max_tokens=1536)` uses the existing bounded local request path. Keys and fields are explicitly declared (up to 64 records, 16 fields); values must be JSON scalars. Rejects duplicate/missing/extra keys, invalid values, nonfinite numbers, incomplete generation and oversized output. Valid structure is staged under `.localcrew/artifacts/<job_id>.json` without overwriting any project source or executing content. A receipt contains the local path, SHA-256, counts and token metadata; the generated data stays out of the tool response. No semantic correctness guarantee or automatic apply. Use only with a trusted independent verifier or human review. Avoid confidential data; drafts persist locally until removed by the user. Model and existing file-access limits still apply. Permission/approval requirements remain in force.

For a local-only test of this path against the same 12-record oracle, run `python benchmarks/artifact_eval.py --run`. It stores the receipt, independent exact verification outcome and artifact under a separate gitignored benchmark directory. It does not use a cloud model or change the operational verification ledger. This is a replay of the same fixture to test the new transport, not a new capability sample.

To measure cloud usage with the receipt path, run `python benchmarks/run_pair.py --run --workload artifact-extraction --reverse`. Both arms defer semantic validation to the same external exact oracle; the hybrid copies the hash-checked candidate into the disposable benchmark directory without returning its body to the parent. This is not an apply workflow for production files. Hybrid runs first so a denied MCP tool or incorrect artifact stops before spending another cloud run.

Observed receipt-workload pair (hybrid first): both passed the exact oracle; baseline 21.39 s, 50,493 input (39,968 cached), 714 output; hybrid 60.49 s, 87,277 input (81,358 cached), 951 output. Uncached input fell from 10,525 to 5,919, but total input/output increased and cache conditions differ. No subscription savings are established; do not infer pricing from aggregate token counts. The worker completed one request and the parent copied the candidate by hash without reading the body.

### Local-first job queue (experimental)

The optional `local_queue.py` CLI accepts a user-reviewed JSON manifest with 1–8 independent JSON extraction jobs (see `examples/queue_demo/manifest.json`). The planner can prepare a manifest once and the human can reuse it on suitable authorized inputs. The worker reads approved relative files locally, preflights all specifications, then performs bounded local calls sequentially. It emits compact receipts and stages outputs under `.localcrew/queues/<run>/artifacts/`; source files are not modified. It stops on the first invalid draft or infrastructure error and will not retry or execute generated code. It does not automatically validate facts, approve drafts, or invoke a cloud model. The optional dry run validates and reads inputs but makes no inference calls.

```powershell
python local_queue.py --root examples\queue_demo --manifest manifest.json
python local_queue.py --root examples\queue_demo --manifest manifest.json --run
```

Only specify a root you authorize and do not include confidential inputs. Input files are snapshotted at preflight; rerun if they change. This is a serial queue, not a parallel scheduler or a general-purpose autonomous agent.

### One-command local worker (token-efficiency experiment)

`record_worker.py` accepts explicitly authorized text files containing one `ID: note` per nonempty line, a shared extraction task and field list, and an explicitly named **new** JSON deliverable in that root. It derives IDs locally, refuses duplicate IDs or existing output, uses up to eight serial batches (1–16 records each), validates the structure and hashes, and emits a compact unverified receipt. It does not overwrite sources, execute generated content, or certify extracted facts. Staging remains in a gitignored subdirectory of the authorized root.

The separate `python benchmarks/lean_pair.py --local-check` uses no cloud tasks and checks 36 records against an exact oracle. If that passes, `python benchmarks/lean_pair.py --run` explicitly authorizes up to two cloud tasks. Both cloud arms disable the KalfaCore MCP server for this benchmark, and the hybrid arm uses a single ordinary worker command without reading the raw notes or output into the cloud context. Both receive the same known schema; the hybrid command is mechanically assembled by the harness. This measures a recurring known-schema workflow, not arbitrary one-off task planning. A denied CLI or incorrect answer stops the run before the baseline. No permission settings are changed. Production delegation remains opt-in until repeated equivalent-workload measurements demonstrate savings.

`python benchmarks/lean_pair.py --local-check --workload mechanical-edit` checks a separate 12-module API migration fixture (three batches), using manually specified expected ASTs and strict JSON structure. It never executes candidate Python. After a passing local check, `python benchmarks/lean_pair.py --run --workload mechanical-edit` uses up to two cloud tasks with the same fixture and independent oracle. AST equality checks structural conformance, not general functional equivalence; equivalent alternate ASTs can fail. No real project source is edited.

`python benchmarks/project_pair.py --local-check` checks a coordinated three-module checkout task with a fixed independent behavioral oracle, including large integer arithmetic, validation and unchanged inputs. It creates a disposable copy and uses one local package proposal. `python benchmarks/project_pair.py --run` explicitly authorizes up to two cloud tasks: the hybrid agent chooses its own delegation (at most two local generation calls), while the baseline has KalfaCore disabled. The hybrid MCP file root is restricted to its disposable project. Stop on missing delegation, tool denial or verification failure. The external validator runs only a narrowly allowlisted pure-Python grammar with restricted builtins in a timed subprocess; it is not a security sandbox or a general validator for arbitrary Python. No production files are edited and no subscription savings are inferred from raw token counts.

`python benchmarks/project_pair.py --run --require-delegation` is a separate policy-guided condition: the agent must make one or two local generation calls, but chooses the task partition and integration approach itself. It is not evidence of spontaneous tool selection. If the tool is unavailable or denied, stop without fallback. The optional condition remains the default.

## Smart Router (v0.9 policy, offline)

`smart_router.py` implements a conservative, deterministic routing policy for **explicitly reviewed task metadata**, not free-form natural-language classification. It has no model clients, subprocesses, automatic edits or network calls. It does not add another MCP tool/schema to the cloud context. The existing MCP server and worker interfaces are unchanged.

```powershell
python smart_router.py --manifest examples\router_demo.json
python smart_router.py --manifest examples\router_demo.json --run-deterministic
```

Default mode only plans. The optional second command returns exact pure-Python results for `count` (scalar items), `sort_strings` (lexicographic), `unique_strings` (first occurrence order), and `sum_ints` (integer arithmetic); it does not write files. A manifest contains 1-32 tasks, each with an ID and kind. Unknown risk, absent authorization, unproven production savings, or inadequate verification route to `parent_review`. The v0.9 experimental cost-aware policy additionally requires `workflow: compact_batch`, `independent_units: true`, an `exact_oracle`, and matching `workload` (`record_extraction` with at least 36 independent records, or `mechanical_migration` with at least 12 independent edits). A small interactive MCP code edit, general code task, unknown transport, or dependent multi-file change goes to the parent. The thresholds match the scale of the two observed successful synthetic paired experiments, not established break-even points; larger batches are only candidates, never promises. Interactive delegation of a small checkout function consumed more tokens than baseline in a separate paired test. Classification and other unmatched tasks require review. Caller-declared `validated_local_only` is an explicit separate mode for a previously independently validated local-only extraction/classification workflow, **not** a claim of cloud savings. The offline simulated replay uses that mode only for its simulated oracle-verified fixture. Old experiment manifests lacking the new metadata now conservatively route to review. The router cannot prove the caller's task labels, independence, authorization, safety, or previous verification. Do not infer them from untrusted input.

`local_candidate` is a recommendation for the existing reviewed worker or edit flow, not an API call. The compact migration recommendation is advisory; the current orchestrator does not automatically dispatch code edits or apply them. `parent_review` is a recommendation to the parent, not an automatic cloud call. `outcome=failed` requests review without retrying; `outcome=blocked` stops and does not recommend another execution method; `outcome=passed` merely reflects the caller's independent verification. No policy setting or prior execution denial is overridden. Do not route a denied task through a different tool. The synthetic demo contains no sensitive inputs. In real use, do not include confidential inputs in manifests supplied to a cloud parent.

This is an offline policy and deterministic-tool prototype, not yet an end-to-end automatic dispatcher. Real local generation and paired cloud benchmarks remain separate and must be safely authorized and independently verified; no cloud allowance savings have been established. Thresholds and operation coverage are deliberately conservative initial defaults.

## Task Orchestrator (v0.8 prototype, offline replay)

`task_orchestrator.py` connects the Smart Router, existing JSON queue preparation, staged-artifact receipts and exact independent answer-fixture checks in one serial workflow. The orchestrator receives a reviewed manifest of independent tasks (`routing` plus `job` and `expected` for eligible semantic jobs). It validates the entire batch and snapshots approved file contexts before dispatch; a declared execution denial stops the entire batch before input reads. The oracle must be independently known and trusted, not generated by the same model. Its contents never enter the local job prompt. The orchestrator checks artifact containment, size, SHA-256, strict JSON and type-sensitive exact equality. It stops on a failed answer, runner error or missing runner, without retrying or changing execution tools. Complex tasks and unsupported edit proposals become `needs_parent_review` handoffs, not automatic cloud calls. Caller-reported passes are not independently verified by the orchestrator. Pure Python results and local draft artifacts stay in the run directory; the compact summary contains statuses and hashes, not candidate/answer contents.

`routed_batch.py` connects the v0.9 aggregate routing decision to the existing local-only batch worker. A reviewed manifest contains `routing`, `files`, `fields`, `task`, and independently supplied `expected` answers; the oracle itself is not sent to the model. Dry-run by default; `--run` authorizes local model calls. Noncandidate and blocked routes never dispatch. It checks the actual number of records against the declared routing scale, preflights every oracle, then checks each batch before starting the next. After every batch passes, it saves a hash-addressed verified-by-oracle candidate JSON in an isolated run directory. Mechanical migration compares Python ASTs without running code. No automatic source changes, cloud fallback, or retries. Use `python benchmarks/routed_demo.py --run` to replay both existing synthetic fixtures through this live local pipeline. This checks plumbing and correctness on previously used fixtures, not fresh capability or cloud savings.

The executable integration demo **only uses handwritten simulated API responses** with the original queue/bridge code. It makes no live model calls and does not modify project sources or operational MCP metrics. Run either example without GenieX:

```powershell
python benchmarks\orchestrator_replay.py
python benchmarks\orchestrator_replay.py --fail-demo
```

The first replay completes an exact Python operation, checks two synthetic extraction jobs (four records), and leaves an architecture task for the parent. The second intentionally supplies a structurally valid but wrong answer; the subsequent job is not dispatched. Both save compact summaries under `.localcrew/orchestrator_replay/`. Exit zero in the negative demo means the expected stop occurred, not that the candidate passed. `simulated_api_calls` counts mock calls only.

No live dispatch entry point is shipped in this version; the runner dependency is explicitly supplied in the offline demo and tests. Do not use it as a workaround for an execution denial. The current workflow supports exact-oracle semantic jobs only; it is not a general automated code-edit/test executor and has no automatic cloud fallback. Existing MCP tools are unchanged. Real live measurements remain pending a safe resolution of the execution issue. No claim of reduced subscription usage can be made from replay results.

Prototype only; no public release yet.

## Reviewed project test adapter (experimental)

`project_review.py` adds an explicit candidate-review boundary for Python projects with existing, trusted **unittest** tests. It is independent of the Smart Router's experimental savings policy. It does not make general code tasks eligible for automatic delegation. It does not register extra MCP tools or call a model.

- Prepare from explicit file lists, an independently reviewed package proposal (or `package_changes(server.PACKAGES[job_id])` in the same proposal process), and a minimum test count. Only Python files are supported; list every required source, support module, and existing test. Test paths are not editable sources. Up to four changes, 64 files, 64 KB per file. New files may be proposed if absent and their parent directory exists.
- Both baseline and candidate snapshots receive identical existing tests. Source hashes must match the original proposal; candidate hashes must match supplied code. Nothing is imported or executed by preparation.
- Review ALL code, test files, support files and imports in both snapshots before approving the exact review fingerprint. Do not approve untrusted code. The test runner is a normal Python subprocess with a timeout, **not a security sandbox**. It can access the computer with the process's permissions; hash checks detect persistent changes to listed originals and snapshots, not arbitrary side effects. For untrusted projects use an independently isolated/sandboxed test runner instead; no bypass of permission denials.
- Verification uses the same explicit unittest modules for both copies, with a minimum nonzero test count and no skipped/expected-failure tests allowed to count as success. It saves baseline/candidate logs and a compact JSON receipt. Changes to listed originals, protected tests, or snapshot files stop verification. Tests passing cannot prove correctness outside the tested behaviors. No automatic apply, repair, retries, cloud fallback or cloud savings claim. A failing baseline is expected for a bug fix, but not required for a refactor.
- Current limitations: no automatic project/dependency discovery, no pytest or other languages yet, no external sandbox adapter, no persistent MCP integration of the result. A real project must be explicitly selected and reviewed. The synthetic demo's short generation and passing tests do not establish production readiness.

Manifest shape (all paths relative to the approved project root; changes carry exact hashes and text from the proposal):
```json
{
  "sources": ["inventory.py", "order.py"],
  "tests": ["test_inventory.py"],
  "support": [],
  "changes": [],
  "min_tests": 12
}
```
The empty changes list is illustrative; replace it with one to four objects containing exactly `path`, `base_sha256` (null for a new file), `candidate` (full text), and `candidate_sha256`. Keep the manifest and review artifacts private; they may contain project source. Choose a new gitignored review directory.

```powershell
python project_review.py prepare --root <approved-project> --manifest <reviewed-manifest.json> --directory <new-review-directory>
# Inspect each file in baseline/ and candidate/ before explicitly authorizing execution.
python project_review.py verify --directory <review-directory> --approve-reviewed <review_sha256>
```

A two-file starter project plus twelve independently written unittest cases is included in `benchmarks/review_demo.py`. Prepare requests one local proposal, stores it in a disposable snapshot and prints the fingerprint; it deliberately does not execute model output. After reviewing every source and test in both snapshots, run the verify command above with the printed directory and SHA-256. The demo uses the configured loopback endpoint; no new Codex cloud benchmark.

```powershell
$env:LOCALCREW_BASE_URL='http://127.0.0.1:8484/v1'
$env:LOCALCREW_MODEL='qwen4-35b-a3b'
$env:LOCALCREW_REASONING_EFFORT='none'
python benchmarks/review_demo.py --prepare
```

## Bounded local repair loop (experimental)

`repair_loop.py` connects the reviewed project adapter to the existing in-session package repair API. It does not alter MCP schemas, router eligibility, or automatically apply any files. Use only explicitly authorized, reviewed Python projects, with a reviewer callback that returns the exact candidate fingerprint only after inspecting the baseline, candidate, tests and imports. Each repair needs a fresh review; declining or changing the fingerprint stops the run. The verifier remains an ordinary Python subprocess, **not** a security sandbox.

The runner freezes the package's source snapshots and protected test/support hashes, verifies the complete candidate, reports the result to KalfaCore, then sends a compact diagnostic on a complete behavioral failure. The diagnostic contains only bounded test identifiers, exception types and counts, not raw logs, traceback, test source or assertion values. Test identifiers can still reveal project context; review the data before authorizing local delegation. It stops on incomplete tests, skipped/expected failures, missing metrics, integrity changes, repeated identical candidates, declined approval or an exhausted repair budget. No automatic alternate runner or cloud fallback. A passing candidate is staged, not applied. At most two repair calls after the initial proposal; an unsuccessful generation consumes a repair attempt. The current loop is single-process only; closing the terminal while it awaits review ends the session. Logs and source snapshots live in private gitignored run directories.

For a live local initial proposal and reviewed tests:

```powershell
$env:LOCALCREW_BASE_URL='http://127.0.0.1:8484/v1'
$env:LOCALCREW_MODEL='qwen4-35b-a3b'
$env:LOCALCREW_REASONING_EFFORT='none'
python benchmarks/repair_demo.py --run
```

For a reproducible repair-path exercise, use `python benchmarks/repair_demo.py --run --seed-failure`. The initial package is deliberately handwritten with an incorrect order total; only subsequent repairs are real local model calls. The demo writes isolated metrics (the seeded proposal has null token usage) and explicitly labels the seed and actual live attempts in its outer summary. It is a workflow test, not an estimate of model error rates. Review each printed snapshot, then enter its specific SHA-256 if approved, or press Enter to stop. A local pass alone does not establish cloud token savings.


## Explicit project dependency plan (experimental)

`project_dag.py` composes multiple reviewed KalfaCore packages into one disposable project. The parent supplies an explicit, reviewed manifest; the module does not infer a plan from natural-language requests or override the Smart Router's conservative production policy. It validates task IDs, dependencies, non-overlapping edit ownership, explicit read-only dependency context and existing independent tests before dispatch. It accepts one to eight serial tasks, up to four existing Python file edits per task and sixteen distinct edited files across the plan (new files and overlapping ownership are not supported). Repair attempts are capped at two per task. Only explicitly listed sources and support modules are sent as dependency context, not tests. Every task snapshot receives all listed project files so non-owned files are protected.

Stable topological execution starts independent prerequisites before dependent tasks. Each candidate goes through the existing reviewed repair/test loop. A failed or unapproved step stops the entire run before any later task; no automatic fallback, cloud calls, or original changes. Only byte-identical verified staged code is merged into a disposable working copy. A separate final review and the full existing test suite must pass against the composed candidate; passing individual steps is insufficient. Outputs, receipts, logs and private source snapshots remain in the gitignored run directory. The final candidate is **not applied**. The runner still uses an ordinary Python subprocess, not a security sandbox. Review every baseline/candidate file or verified unchanged hash, and use a real external isolation boundary for untrusted code. This is a serial single-process prototype, not parallel processing or an automatic general-purpose planner.

The manifest shape is demonstrated in `benchmarks/dag_demo.py`: top-level `sources`, `tests`, `support`, `tasks`, `final_min_tests`, `max_repairs`; each task has `id`, `depends_on`, `edits`, `reads`, `tests`, `min_tests`, `task`. Dependency context is strictly bounded and may cause a stop if a generated prerequisite exceeds the downstream prompt budget. Real projects require manual decomposition and trusted tests. For the synthetic three-module invoice project:

```powershell
$env:LOCALCREW_BASE_URL='http://127.0.0.1:8484/v1'
$env:LOCALCREW_MODEL='qwen4-35b-a3b'
$env:LOCALCREW_REASONING_EFFORT='none'
python benchmarks/dag_demo.py --run
```

Review each prompted snapshot and enter its exact fingerprint to run tests, or Enter to stop. This experiment does not launch Codex or establish cloud-token savings.

## Three-way cloud-token benchmark (experimental)

`benchmarks/three_way.py` compares one identical synthetic three-module invoice workload across:
- baseline: primary Codex model writes code, KalfaCore MCP disabled;
- mcp: same primary model must use 1–3 KalfaCore MCP generation calls and integrate the code itself, with isolated per-run metrics;
- dag: same primary model writes only a bounded dependency plan (its cloud tokens and time are included); after the cloud turn, the reviewed local DAG worker executes the plan, verifies/repairs candidates and composes the result. No follow-up cloud model call. The fixed plan used for `--local-check` is not supplied to the cloud planner.

All arms must preserve the 16 visible tests and pass the identical external validator: those tests plus one additional deterministic test method containing 250 randomized invoice cases. No result is accepted solely from process exit status. The fixture reviewer permits only narrowly allowlisted pure-Python syntax and exact known test bytes, not arbitrary candidates or projects; it is **not a general security sandbox**. This synthetic benchmark uses automated fixture review rather than paid cloud or manual review on every candidate. Full human-review cost for real projects is not included. The code may be rejected for unsupported syntax even if otherwise correct. A failed/denied treatment, incomplete usage record, invalid plan or test failure stops the sequence before additional cloud runs; there is no alternate client or automatic fallback. Each arm gets a separate disposable input copy. MCP's optional `LOCALCREW_ISOLATED_METRICS=1` environment flag writes in that explicit project's private .localcrew/metrics.jsonl rather than the global bridge metrics file; the benchmark sets it only for the MCP child. No global MCP configuration is modified.

```powershell
# Only local model and fixed-plan plumbing check; no cloud allowance consumed.
python benchmarks/three_way.py --local-check
# Explicitly authorize up to three cloud Codex turns:
python benchmarks/three_way.py --run
# In a later independent repeat, alternate order and pin model/effort if desired:
python benchmarks/three_way.py --run --order baseline,mcp,dag
```

Default endpoint/model are TriDrake at 127.0.0.1:8484/v1 and qwen4-35b-a3b, with reasoning_effort none; override via the existing LOCALCREW_* environment variables. Optional `--model` and `--effort` apply identically to every cloud arm. Default cloud order is dag,mcp,baseline, to stop early if the new treatment cannot complete. Results keep elapsed time including local execution, raw cloud input, cached input, uncached input, output, and local job metrics. Only if all three arms independently pass is a comparison emitted. Raw token counts are not subscription usage or currency; cache conditions and per-token weights may differ. Repeated varied workloads and orders are needed for a reliable general savings claim. This is still a synthetic task, not a real production project.

## Two-arm scaled checkout benchmark

`benchmarks/scale_pair.py` is a **new** six-module synthetic project (subtotal, discount, net, tax, shipping, checkout), not a retry of the failed MCP arm or a replacement for its approval. Both cloud arms have KalfaCore MCP disabled; the DAG arm produces a plan and the separate local pipeline runs after the cloud turn. The failure/approval behavior of the three-arm benchmark is unchanged.

There are 38 visible unit test methods and one independent method covering 600 seeded randomized and four explicit boundary scenarios. The fixture checks multiple interdependent functions, exact integer types, rounding, price thresholds and huge integers. The same bounded pure-Python AST gate and trusted test byte checks apply to both arms; it is not a general security sandbox. The fixed plan for local preflight is not provided to the cloud planner. The cloud planner must create a valid 3–6 task plan covering all six modules with the specified test and dependency coverage. At most one permitted repair per task. No additional cloud calls by the local worker. Both start from identical source copies. Results are compared only if the external oracle accepts both arms and valid cloud usage counters are present.

```powershell
python benchmarks/scale_pair.py --local-check
python benchmarks/scale_pair.py --run
# For an independent repeat:
python benchmarks/scale_pair.py --run --order baseline,dag
```

The program checks the local model before spending any cloud allowance. `--run` explicitly authorizes at most two cloud Codex turns; default order DAG first. Optional model and effort pin the same settings in both arms. A failed or denied operation stops before further cloud calls; no approval override, retry through alternate tools or fallback. Costs of production review, different tasks and actual subscription accounting are not measured.

### Compact planning experiment

`compact_plan.py` compiles a reviewed requirements and trusted-test catalog plus a small grouping brief into the existing DAG manifest. It derives dependency edges from static top-level imports between explicitly listed flat Python modules, and derives test ownership and minimum counts from the catalog. Unknown, dynamic, relative and nested imports, overlapping or missing ownership and cycles are rejected. This is a restricted compiler, not general semantic dependency discovery or an automatic test-coverage analyzer. The compiled template binds the input hashes, catalog, brief and manifest; revalidation rejects modified or stale inputs. Compilation itself makes no model calls or writes. The result still requires review and the existing verification pipeline; the production advisory router is unchanged.

```powershell
# Offline compilation; add --run for the known fixture's local-only execution.
python benchmarks/compact_demo.py
python benchmarks/compact_demo.py --run
# Optional comparison (up to two cloud turns, same synthetic checkout workload):
python benchmarks/scale_pair.py --run --compact-plan
```

The compact benchmark gives the cloud planner a pre-reviewed catalog scope and requests only file grouping; the local compiler expands it. The baseline is unchanged. Initial catalog preparation and human review on an unfamiliar project are not measured. JSON representation size is not a measurement of cloud tokens, cost or subscription consumption. Compare separately reported cached input, uncached input, output, elapsed time and independent correctness results before drawing conclusions.

## Reviewed project pilot (v0.10 routing policy)

One compact six-module checkout pair passed the same 39 test methods, 600 randomized and four boundary cases in both arms. Raw cloud tokens: 75,697 baseline vs 60,172 compact DAG (-20.5%); uncached input 5,254 vs 4,794 (-8.8%); output 648 vs 233 (-64.0%). End-to-end time was 29.72 vs 34.84 seconds. The local model completed four tasks with no repairs. This is a synthetic paired observation on Snapdragon X2 Elite Extreme with TriDrake and Qwen4-35B-A3B; not a general savings or subscription-quota claim. See [benchmark evidence](BENCHMARKS.md).

The offline router now recommends `dag_candidate` for an explicitly authorized **experiment** with low risk, six existing flat Python files, `workflow: compact_dag`, `workload: bounded_python_project`, `check: tests`, `catalog_reviewed: true` and `independent_units: false`. Unmatched, production, risky or unapproved tasks remain with the parent. This is a separate advisory route, not an automatic MCP dispatch. The six-file scope matches a single observed compact benchmark, not a break-even threshold. No automatic savings estimates are made.

`project_pilot.py` accepts a JSON manifest containing exactly `routing`, `catalog` and `brief`. The catalog follows `compact_plan.py` (source requirements, one trusted test module and minimum count per source, support and repair limit), and the brief contains `groups`. The pilot checks actual file count, three to six task groups, at most two repairs per task (three total attempts) and the compiler's static dependency restrictions. A dry run is offline and emits the reviewed plan and fingerprint. The caller must inspect the original source, requirements, tests and grouping; labels are not proof of safety. The older paired benchmarks retain their original repair budget for comparability.

### Requirement-aware repair

The optional catalog field `repair_hints` maps exact, fully qualified unittest IDs to short reviewer-authored explanations of the corresponding requirements. For example:

```json
{"test_usage_report.Checks.test_output_savings_use_baseline_output_then_hybrid_output": "Use basis_change(b_output,h_output), baseline output first."}
```

Only matching failed test IDs within the task's approved test scope receive an explanation. On repeated behavioral failures the feedback also flags that the same check failed previously. No raw traceback, stdout, test contents, or model-generated explanations are inserted. Hints are included in the reviewed plan fingerprint; changing them requires a fresh review. Keep hints nonconfidential, single-line and at most 240 characters; total feedback remains capped at 1,450 characters. This is structured, reviewer-authored guidance, not automatic root-cause inference. Unmatched tests still receive bounded identifiers and error types. The first attempt never receives these failure-specific hints. Every new candidate requires review and verification. A malformed or unchanged proposal, repeated candidate, missing metrics, declined approval, integrity or non-behavioral failure still stops early. Three total attempts are a maximum, not a promise of three calls regardless of safety or correctness.

For a controlled local-only exercise of the new hint path, `python benchmarks/smart_repair_probe.py --run` explicitly authorizes up to two local repair requests for a disclosed handwritten failure in the fixed usage-report fixture. It uses the restricted fixture reviewer, not a general security sandbox. No original files are changed, and the seeded first proposal is not a model generation. See [benchmark evidence](BENCHMARKS.md) for both successes and stopped runs.

### Paired usage-report experiment

```powershell
python benchmarks/report_pair.py --local-check
python benchmarks/report_pair.py --run
```

The first command uses only local inference and the known grouping. The second explicitly authorizes at most two cloud Codex turns, defaulting to DAG first; use `--order baseline,dag` to reverse the order. Both receive identical incomplete source, visible tests and a pre-reviewed catalog. The baseline writes a JSON source artifact; the DAG planner writes only grouping JSON, expanded by the local compiler. Both undergo independent verification with identical fixture and sample fingerprints, 30 test methods including 300 randomized cases, and an actual historical token-count sample checked against an independent oracle. This is a new paired condition, not the original direct-edit baseline. Options `--model` and `--effort` pin cloud settings. Failure stops the comparison without fallback; neither arm applies changes to the original project. Catalog authoring, human review and unfamiliar-project discovery are not measured. The restricted verifier is not a general sandbox, and ordinary CLI filesystem access is not proven isolated by these artifact checks. Report raw token categories, not subscription quota.

The current fixture explicitly communicates prohibited syntax to each local task. The planner must group `direction.py` and `usage_report.py` together without other modules, reducing downstream dependency context; it still chooses the remaining groups. This restriction follows a stopped cloud attempt and a separate local-only diagnostic. It does not guarantee the context budget will always fit, and neither test/reviewer nor context limits are relaxed. Do not reuse a failed pair as a successful comparison or count local diagnostics as a cloud baseline.

The revised paired run independently passed both arms (30 test methods including 300 randomized cases). Raw cloud tokens were 68,153 baseline vs 63,674 DAG (-6.6%), uncached input -27.5%, output -73.4%; end-to-end time increased from 31.95 to 36.59 seconds. The DAG made four local calls including one successful behavioral repair. See [benchmark evidence](BENCHMARKS.md) for prior stopped runs, the pre-reviewed fixture and grouping limitations, unpinned cloud settings, and the distinction between counted tokens and actual subscription allowance.

```powershell
python smart_router.py --manifest examples/router_demo.json
# For a separately reviewed NEW project (replace placeholders):
python project_pilot.py --root <project-root> --manifest <reviewed-request.json>
# Only after reviewing the full dry run, authorize one local pilot:
python project_pilot.py --root <project-root> --manifest <reviewed-request.json> --run --approve <plan_sha256> --run-dir <new-directory-outside-project>
```

Use a separate disposable directory outside the project. Configure the desired loopback endpoint/model before `--run`. The run revalidates the fingerprint against the current inputs, root, manifest and routing labels; changed inputs require fresh review. It then uses the existing DAG runner, with interactive approval of **each** baseline/candidate snapshot and final integration before executing tests. There is no automatic cloud fallback, production write or apply operation. Ordinary Python subprocesses are not a security sandbox; external isolation is necessary for untrusted code. This pilot is not a replacement or workaround for any denied operation or approval. The existing batch runner cannot dispatch this distinct route. The fingerprint is a content-binding check, not an authentication mechanism or a security isolation boundary. See [release checklist](RELEASE_CHECKLIST.md) before publication.
