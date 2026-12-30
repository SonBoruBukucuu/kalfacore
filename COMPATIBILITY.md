# Compatibility and independent test reports

KalfaCore is experimental. Offline CI, local inference, and coding-client integration are different checks; a pass in one does not establish the others. No specific runtime, hardware or model is required for an offline check. For live tests you must supply a compatible, already-running local inference API.

## Known evidence (2026-12-30)

| Environment | Offline unit tests / stdio smoke | Actual local inference | Client integration |
| --- | --- | --- | --- |
| Windows ARM64, Snapdragon X2 Elite Extreme, 48 GB, Python 3.12.10 | Clean source checkout: 167 passed, 2 skipped of 169; stdio pass | TriDrake 0.1.0-beta.1 / Qwen4-35B-A3B, live smoke and small demo passed | Codex CLI exercised during development; not universal support |
| GitHub hosted Windows, Python 3.10 and 3.12 | CI passed | Not run | Not run |
| GitHub hosted Ubuntu, Python 3.10 and 3.12 | CI passed | Not run | Not run |
| GenieX 0.14.0 / Qwen3-Coder on Windows ARM64 | Same project, not an independent platform result | Used during development; separate runtime/version testing is welcome | Development MCP calls exercised |
| macOS, other local runtimes and other coding clients | Independent reports welcome | Not established | Not established |

Evidence: [offline CI for commit 4116fd1](https://github.com/SonBoruBukucuu/kalfacore/actions/runs/52713338119) and the [recorded live demo results](DEMO.md). The two owner-machine skips were filesystem symbolic-link tests; do not change security settings to avoid them. This table records observed checks, not a support guarantee or a performance ranking. No external tester results are listed yet.

## Report your own test

From a reviewed source checkout with Python 3.10+, run these offline checks. They need no model or cloud calls:

```sh
python -m unittest discover -s tests -q
python tests/smoke_stdio.py
python benchmarks/public_demo.py
```

The offline demo uses handwritten responses, not real inference. Report failures and skips honestly. Optionally, with a trusted loopback runtime and exact model ID configured as in [QUICKSTART.md](QUICKSTART.md), run `python tests/smoke_live.py` (one local connectivity/generation test, no generated-code execution) or `python benchmarks/public_demo.py --live` (reviewed fixed-fixture tests; not a sandbox). Client registration is separate and optional. Review generated code and use appropriate OS isolation for untrusted code. Do not use remote services as a fallback or run paid paired comparisons to submit a compatibility report.

Open a [Compatibility report](https://github.com/SonBoruBukucuu/kalfacore/issues/new/choose) with the commit, platform, Python version and results. Include local model/runtime versions only when tested. Never attach full session logs, private source, credentials, device IDs, absolute personal paths, or `.localcrew/` directories. No names, email addresses or contact details are requested.
