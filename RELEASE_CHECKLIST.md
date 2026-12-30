# Pre-release checklist

Target: small public experimental preview, not a stable general-purpose autonomous coding agent. This checklist does not authorize a repository upload, changes to approval policy or publication of personal data.

## Current scope

- [x] Loopback-only local model API; bounded local calls and no automatic remote fallback.
- [x] Independent verifier, bounded repair and disposable project candidates; no multi-file automatic apply.
- [x] Compact-plan compiler and explicit advisory routing for matched experimental workloads.
- [x] Measured positive and negative synthetic comparisons, with limitations documented in BENCHMARKS.md.
- [x] New useful project pilot: usage-report utility applied to actual saved benchmark summaries; documented both failed local-only attempts and separate successful parent-assisted verification.
- [x] Repeat new pilot with improved repair diagnostics: one stopped run with incomplete hint coverage, then one verified six-file local-only generation and independent 30-test/300-case check; no parent code edits on the passing local run.
- [x] Controlled requirement-aware repair probe: disclosed handwritten failure repaired by real local inference and independently verified (5/5).
- [x] Local paired-report preflight: one spontaneous repair and independently verified final candidate (30 methods, 300 randomized cases, actual sample); no cloud calls.
- [x] Run the revised paired report benchmark: both arms independently passed (30 tests, 300 randomized cases), with token categories and prior failures documented; no subscription-quota claim.
- [x] Record the first stopped cloud pair and two stopped local diagnostics; communicate fixture syntax constraints and bound the report grouping, then pass a fresh local preflight without relaxing review/context limits.
- [ ] Measure human/parent planning and review effort and repeat across unfamiliar projects; neither the successful local-only run nor the seeded probe is a general profitability claim.
- [ ] Repeat compact paired experiments with different order/new workloads and pinned cloud settings; report all attempts, not just winners.
- [x] Reproduce clean installation and smoke test on Windows ARM64/Python 3.12.10 using a fresh source-only copy of all 77 Git-visible files (no Git history, private benchmark data, caches, or inherited Python/LocalCrew configuration). A new venv without pip contained zero third-party distributions. All 149 tests passed (24.50 s). Direct stdio handshake, 11 tools, alternate cwd, and fail-closed file access/tool checks passed without model calls. A second byte-identical source copy performed one real TriDrake/Qwen4 generation through stdio (93 input / 18 output tokens, 1.02 s script wall time), no cloud calls or original source changes. Candidate code was inspected, not executed. No live client registration change; no actual clone possible before the first commit.
- [ ] Repeat installation from a real independent Git checkout after the initial commit; verify claimed Python versions/platforms and client integrations before expanding support claims.
- [x] Add a short onboarding guide and offline stdio smoke script; final release version/installer documentation still needs review.
- [ ] Audit all source, test and example files for accidental personal paths, credentials, private data and third-party material. Exclude `.localcrew/`, caches, model weights, binaries and raw benchmark logs; inspect exact initial commit contents.
  - Preliminary scan of 76 Git-visible files found no binary/private-log candidates or matches for the checked credential, email and owner-path patterns. `.localcrew/` and Python caches are ignored. This is only a pattern scan; manual content/rights review and final staged-file audit are still required.
- [x] Owner approved the KalfaCore name and MIT license; prepared LICENSE with the unchanged GitHub handle as the copyright notice.
- [x] Owner confirmed publication rights, MIT license, the exact copyright attribution `SonBoruBukucuu`, and public repository visibility on 2026-12-30. This is owner confirmation, not an independent legal audit.
- [x] Prepare public-facing README, preserved workflow reference, onboarding, contribution guide, and changelog; align MCP version to `0.10.0-beta.1` while keeping legacy MCP/configuration identifiers.
- [x] Re-test branded release candidate in a fresh source-only copy (84 Git-visible files): ARM64/Python 3.12.10, zero third-party Python distributions, 165 tests (159 passed, six skipped in the managed environment), direct stdio and real loopback TriDrake smoke passed. No cloud calls or original source changes; checked credential patterns and unexpected binary scan found no matches. This is a preliminary scan, not a comprehensive rights or security audit.
- [x] Prepare an offline-only GitHub Actions workflow for Python 3.10/3.12 on Windows and Ubuntu, with read-only repository permissions and no model calls. Hosted execution remains unverified until publication.
- [x] Review release-visible file list, documentation and examples; inspect import, process-launch, endpoint, attribution and identity/credential indicators. Only the draft public copyright handle matched the owner identity scan; no detected credential-shaped values or private owner paths. This does not establish ownership or complete security.
- [ ] Review legacy MCP clients and other supported API configurations; test the exact final release file set from a real independent checkout after the first commit.
- [x] Initial path, artifact, prompt-injection and test-execution threat-model review; document limits in SECURITY.md. Add link/reparse and redirected storage rejection, staging root binding, duplicate-key and bounded stdio parsing, restricted test subprocess environment and exclusive log creation. Harmless regression cases cover these boundaries.
- [x] Re-test clean source-only installation after hardening: 80 Git-visible files, zero third-party Python distributions, 164 tests (159 pass, five link integration skips), offline stdio and live local TriDrake smoke passed. No cloud calls or original changes. Repeat preliminary pattern scan: 80 files, no matches to checked credential-shaped/owner-path/email patterns or unexpected binary/private-log candidates.
- [x] Owner's ordinary PowerShell run: 13/15 boundary tests passed, both symlink creation cases skipped. All three real hardlink cases passed; no cloud/model calls.
- [x] Owner's ordinary PowerShell: actual Windows junction regression passed (one test, 0.193 s). It checks project reads, package creation, storage, and review reads against a redirected temporary directory.
- [ ] Retest actual symbolic links in an authorized test environment when available; no permission changes required. Two symlink cases skipped in the owner's normal environment; mocked metadata guards pass. Do not claim real symlink integration has been verified.
- [x] Owner authorized publication; created the empty public GitHub repository `SonBoruBukucuu/kalfacore`. No source files uploaded yet.
- [x] Initial commit `dab39c3` verified against all 85 reviewed file hashes; correct GitHub noreply author and committer, clean tree.
- [x] Pushed initial reviewed commit `dab39c3`; public repository, main branch, MIT license and matching CI commit confirmed.
- [ ] Hosted offline CI: initial run 52708781603 succeeded on Ubuntu/Python 3.10 and 3.12, failed on both Windows x64 jobs with redirected temporary-storage errors. Prepare a runner-only canonical temporary directory for a corrected run, without changing production guards or skipping tests.
- [ ] Verify independent checkout and corrected CI before publishing the prerelease.

## GitHub metadata (source published; prerelease pending)

- Repository name: `kalfacore`.
- Description: Delegate bounded coding tasks from cloud agents to local LLMs, with reviewed plans, independent tests, and bounded repair.
- Suggested topics: `local-llm`, `mcp`, `ai-agents`, `coding-agent`, `python`, `on-device-ai`, `windows-arm64`, `snapdragon`, `agent-orchestration`, `developer-tools`.
- First release title/tag: `KalfaCore v0.10.0-beta.1` / `v0.10.0-beta.1`. Mark as prerelease; use the changelog as release notes. Public repository visibility was approved and verified. Tag and prerelease creation remain pending the release acceptance checks.

## Minimal release acceptance

The offline test suite must pass, the clean installation must work, the new project pilot must preserve originals and verify all candidates, and the README must accurately explain limits. Release as an experimental preview even if these gates pass; do not promise subscription savings or unrestricted agent autonomy. Future version stability and profitability are not implied by synthetic tests.
