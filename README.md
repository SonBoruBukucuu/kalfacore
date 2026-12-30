# KalfaCore

**Your cloud agent plans. Your local AI builds. Tests decide.**

KalfaCore (pronounced *kal-fa core*) is a lightweight, open-source bridge that lets a coding agent delegate bounded work to an already-running local LLM, then independently review and verify the result. *Kalfa* is Turkish for a skilled assistant working alongside a master craftsperson.

**Status:** first public experimental preview, `v0.10.0-beta.1` | MIT | Python standard library only | validated on Windows ARM64 with Python 3.12.10.

## Why KalfaCore?

Cloud coding agents are useful for planning, architecture, and difficult reasoning. Routine drafting, structured extraction and small, testable changes can sometimes be handled by a local model instead. KalfaCore gives the parent agent a bounded way to delegate, recover from behavioral failures, and inspect evidence before accepting work.

```mermaid
flowchart TD
    A[Cloud coding agent] --> B[Reviewed task or compact plan]
    B --> C[KalfaCore]
    C --> D[Local LLM via loopback API]
    D --> E[Candidate code or structured artifact]
    E --> F[Independent review and verification]
    F -->|Pass| G[Parent reviews verified candidate]
    F -->|Eligible behavioral failure| H[Bounded repair feedback]
    H --> D
    F -->|Denied, unsafe, or budget exhausted| I[Stop]
```

### What works today

- **Stdio MCP bridge:** bounded delegation, structured JSON artifacts, preview diffs, coordinated package proposals and local usage metadata.
- **Reviewed local DAG:** explicit file ownership and dependencies, compact grouping, disposable project copies and trusted test coverage.
- **Requirement-aware repair:** up to three attempts per task (initial proposal plus two eligible repairs), with exact failed-test guidance from a reviewed catalog.
- **Conservative routing:** prefer deterministic tools for exact work; use the cloud parent for architecture, ambiguity and security-sensitive decisions.
- **Fail closed:** no automatic cloud fallback, command execution or source application through MCP. Candidate syntax, hashes and test results are evidence, not a security sandbox.

The MCP bridge and the larger reviewed local DAG are separate workflows. The experimental DAG can run independently of MCP and requires explicit reviewed inputs; it is not an autonomous general-purpose agent.

## Quick start

You need Python 3.10+ (clean-tested on 3.12.10 ARM64) and an already running compatible local model runtime. No model weights, runtime binaries or Python third-party packages are bundled. From the extracted source or repository directory in PowerShell:

```powershell
python -m venv --without-pip .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python tests\smoke_stdio.py
```

The smoke test performs a real stdio handshake and checks fail-closed behavior without a model or cloud call. Set up your local endpoint and optionally register it with your coding client using the [quick start guide](QUICKSTART.md). The tested TriDrake configuration uses `http://127.0.0.1:8484/v1` with `qwen4-35b-a3b`; GenieX has also been used during development. Other platform, runtime, model and client combinations need separate verification.

**Try the [one-minute demo](DEMO.md)** from the current `main` source: `python benchmarks/public_demo.py` runs an offline replay with disclosed handwritten responses and real independent tests. The optional live modes demonstrate local generation and requirement-aware repair; neither makes cloud calls or claims token savings.

**Compatibility:** this project was developed under the name LocalCrew. The MCP server name `localcrew`, tool names such as `localcrew_status`, environment variables `LOCALCREW_*`, skill folder `skills/localcrew` and ignored data directory `.localcrew/` remain unchanged intentionally. Existing clients do not need to re-register solely because of the public name change.

## Evidence, not promises

On a Snapdragon X2 Elite Extreme Windows ARM64 laptop with 48 GB RAM and Qwen4-35B-A3B via TriDrake, both arms of one revised six-file usage-report experiment independently passed 30 test methods (including 300 randomized cases). The local DAG used four local calls, including one successful behavioral repair.

| Measured category | Cloud only | KalfaCore DAG | Change |
|---|---:|---:|---:|
| Raw cloud tokens (input + output) | 68,153 | 63,674 | -6.6% |
| Uncached cloud input | 8,223 | 5,965 | -27.5% |
| Cloud output | 972 | 259 | -73.4% |
| End-to-end time | 31.95 s | 36.59 s | +14.5% |

This is a single successful, pre-reviewed fixture comparison after earlier failed experiments. The cloud settings were not pinned, and planning/catalog authoring and human review overhead were not measured. Cache categories have different weights: these numbers are **not a measurement of subscription allowance, price, or guaranteed savings.** Another small forced-delegation workload increased raw cloud tokens by 37.1%. Read [all benchmark evidence, including negative results](BENCHMARKS.md).

## Safety and limitations

KalfaCore's bridge accepts only explicit loopback HTTP model endpoints and has file access disabled by default. Review generated code and all tests before running them. The reviewed test runner executes ordinary Python with your OS permissions; a disposable source copy, an approval fingerprint and a timeout are **not a sandbox**. Use external isolation for untrusted code. Do not send credentials or confidential source to a cloud parent or the local model. Local staged records and logs may contain source; Git ignore is not encryption. Actual symbolic-link integration remains unverified in the test environment; hardlink and junction cases passed in the owner's ordinary Windows PowerShell.

See [SECURITY.md](SECURITY.md) for the threat model and remaining limitations. Cloud comparison commands marked `--run` may consume cloud allowance; offline smoke and unit tests do not request inference.

## Documentation and contributions

- [Quick start](QUICKSTART.md) - install, local runtime configuration and MCP registration.
- [Workflow reference](WORKFLOWS.md) - tools, routing, staged edits, repair, DAG and benchmark commands.
- [Benchmarks](BENCHMARKS.md) - verified positive, negative and stopped experiments.
- [Security model](SECURITY.md) - trust boundaries and operating guidance.
- [Contributing](CONTRIBUTING.md) - small, verified contributions welcome.
- [Compatibility](COMPATIBILITY.md) - observed platform/runtime checks and how to report your own results.
- [Roadmap](ROADMAP.md) - upcoming priorities and starter contribution tasks.
- [Changelog](CHANGELOG.md) - first release preview.
- [License](LICENSE) - MIT.

KalfaCore is an independent project, not an official product of Qualcomm, OpenAI, Anthropic, Google, or any local model/runtime provider.
