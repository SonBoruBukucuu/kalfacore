# KalfaCore: a one-minute correctness demo

Your cloud agent plans. Your local AI builds. Tests decide.

This demo reuses the reviewed `pilots/usage_report` synthetic fixture and KalfaCore's existing package repair loop. It asks for a small exact-integer function, tests the proposal independently and stages a verified candidate without modifying the original. No cloud agent is called: a fixed, human-authored task represents the planning step. It is not an end-to-end MCP demo or a token savings benchmark.

## Try it without a model

From the source directory, with Python 3.10+:

```sh
python benchmarks/public_demo.py
```

The first proposal is deliberately wrong and the second is a handwritten correction. Both are **simulated model responses**. The real review, independent tests, repair feedback and staging logic run locally. No network calls. Expect the first candidate to fail and the second to pass all five test methods; the source and tests stay unchanged. This shows the workflow, not model intelligence.

## Try it with your own running local model

Configure the loopback endpoint and exact model ID as in [QUICKSTART.md](QUICKSTART.md). For the tested TriDrake configuration, in PowerShell:

```powershell
$env:LOCALCREW_BASE_URL = 'http://127.0.0.1:8484/v1'
$env:LOCALCREW_MODEL = 'qwen4-35b-a3b'
$env:LOCALCREW_REASONING_EFFORT = 'none'
python benchmarks/public_demo.py --live
```

The first and any eligible repairs come from your local model, at most three generation attempts. A first-pass success is valid; a malformed, unsupported or rejected candidate stops the run. There is no remote fallback. To deliberately demonstrate the repair path instead, run:

```powershell
python benchmarks/public_demo.py --live --seed-failure
```

The initial failure is explicitly handwritten, not a model mistake; subsequent repairs are live and capped at two. Do not present the seed as real inference. Model performance and success can vary. Outputs and receipts are saved under `.localcrew/public_demos/` (ignored by Git); each run has its own directory. `demo-summary.json` includes the source of each candidate, test results, actual local generation attempts started, and whether the candidate was staged or applied.

## Observed demo results (2026-12-30)

On a Snapdragon X2 Elite Extreme Windows ARM64 laptop with 48 GB RAM, TriDrake 0.1.0-beta.1, and Qwen4-35B-A3B Q4_0 QAT with a DFlash2 draft model:

| Run | Live generation calls | Local input / output tokens | Final tests | Total time |
| --- | ---: | ---: | ---: | ---: |
| Live, model-generated first proposal | 1 | 248 / 72 | 5/5 | 2.38 s |
| Live repair, handwritten failing first proposal | 1 | 439 / 84 | 5/5 | 2.03 s |

The seeded candidate produced one assertion failure and one error in the input-validation test's subcases. The existing repair loop selected one reviewed requirement hint; the real local repair passed all five test methods on its first attempt. In both runs, originals and tests were unchanged, the candidate was staged but not applied, and no cloud model was called. The two successful runs are individual observations of a previously used fixture, not a fresh capability evaluation, statistical throughput measurement, or evidence of subscription savings. Timing depends on hardware, runtime, cache state and generated length.

## Suggested recording (60-90 seconds)

1. Explain the problem: a cloud agent can delegate bounded work rather than handle everything itself.
2. Show the fixed task, start a live run, and identify the model and endpoint.
3. Show the independent test result. If demonstrating seeded repair, label the first candidate as handwritten and show the real local repair separately.
4. Show `staged: true`, `applied: false`, `originals_unchanged: true` only if the run actually reports them.
5. Close with the [release](https://github.com/SonBoruBukucuu/kalfacore/releases/tag/v0.10.0-beta.1) and [quick start](QUICKSTART.md). The demo script is a follow-up to the beta, not part of that original release tag.

The fixed-fixture reviewer restricts candidate syntax and validates the existing tests before executing them. It is **not a security sandbox** or an authorization mechanism for arbitrary generated code. Review [SECURITY.md](SECURITY.md); run untrusted code only with appropriate OS isolation. No quota or cost reduction is established by this demo.
