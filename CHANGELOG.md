# Changelog

## v0.10.0-beta.1 — first public preview (prepared 2026-12-30)

KalfaCore was developed under the internal name LocalCrew. Earlier development version labels in the workflow documentation describe experiments, not prior public releases. This preview is prepared for publication, not yet published.

### Included

- Standard-library Python stdio MCP bridge with local endpoint checks, bounded task delegation, usage metadata, reviewable single-file and package proposals, and structured JSON artifact receipts.
- Explicit reviewed compact DAG planner/compiler with disposable project workspaces, file ownership and dependency checks, independent tests, requirement-aware failure hints and at most three attempts per task.
- Advisory routing for appropriate low-risk tasks and deterministic-tool preference; no automatic remote fallback or production application.
- Hardened path and link guards, redirected storage rejection, explicit root binding, duplicate-key and bounded stdio parsing, limited inherited test environment and exclusive test-log creation.
- Quick-start, security, contribution and workflow documentation; offline and live stdio smoke scripts; benchmark records including unsuccessful attempts.

### Verification and evidence

- Windows ARM64/Python 3.12.10 clean-source installation with zero third-party Python distributions; offline and live local TriDrake/Qwen4 stdio smoke passed. The post-hardening run recorded 159 passes and five link-privilege skips out of 164 cases; a later owner-run confirmed three real hardlink cases and a separate real junction case. Real symlink creation remained unavailable. See [SECURITY.md](SECURITY.md) for the exact test conditions.
- Branded release candidate: 165 tests, 159 passed and six skipped in the managed environment. Offline stdio and real local loopback smoke passed; an offline hosted CI workflow is prepared, not yet run.
- One revised six-file compact DAG comparison passed both independent candidates (30 test methods including 300 randomized cases): raw cloud tokens 68,153 versus 63,674, with slower end-to-end completion for the DAG. This is a restricted, pre-reviewed fixture observation, not a claim of universal savings or actual subscription-allowance reduction. Earlier negative and stopped comparisons remain in [BENCHMARKS.md](BENCHMARKS.md).

### Compatibility and limitations

- The public project name is **KalfaCore**; legacy `localcrew` MCP identifiers, `LOCALCREW_*` variables and `.localcrew/` data paths are retained. Existing registrations and private logs remain in place. The server version reported in the MCP handshake is now `0.10.0-beta.1`; supported MCP protocol versions are unchanged.
- No automatic multi-file apply, general-purpose code sandbox, secret detection guarantee or remote service fallback. Other platforms, client versions and runtime/model configurations are not certified or comprehensively tested. No dependency/model download or installer is bundled.
