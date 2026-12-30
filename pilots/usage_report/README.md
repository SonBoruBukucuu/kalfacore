# Usage-report pilot

This directory is the deliberately incomplete starting source of a useful six-module utility. The worker edits disposable copies; these source stubs are **not the finished utility**. Do not run the stubs as a published analytics tool. Independent visible tests are maintained by the parent. The separate reviewed pilot harness also checks 300 randomized cases against a trusted reference and can analyze an explicitly selected scale-pair summary.

```powershell
# From the KalfaCore root: inspect a dry run with zero model calls.
python benchmarks/report_pilot.py
# Only after reviewing the fixed pilot plan and its tests:
python benchmarks/report_pilot.py --run --approve <plan_sha256>
```

The harness is restricted to this known pure-Python fixture and checks signatures, imports, allowed syntax, trusted test bytes and hashes before executing tests. It is not a general security sandbox. An optional `--sample` accepts an actual saved scale-pair `summary.json`. Only use `--equivalent-tests` when the independent tests and treatment have been reviewed as comparable. Results are raw token comparisons, not measured cost or subscription allowance. No automatic fallback or application; unsuccessful attempts are preserved. See the repository BENCHMARKS.md for observed results.

The current reviewed request allows three attempts per task (initial proposal and up to two repairs) and includes bounded requirement hints for exact failing test IDs. Hints are only supplied during repair and do not change trusted tests or permit an unsafe or malformed proposal to run. This revised condition is separate from the earlier one-repair pilot.
