# Contributing to KalfaCore

Thanks for helping make cloud-local AI delegation useful and measurable. KalfaCore is an experimental preview, not a production coding sandbox. Small, independently verifiable contributions are especially welcome.

See the [roadmap and starter tasks](ROADMAP.md) for ways to contribute without a local model or paid API. Submit [compatibility reports](COMPATIBILITY.md) for your own platform, including failed and skipped checks. Use the [issue forms](https://github.com/SonBoruBukucuu/kalfacore/issues/new/choose) for bugs, feature ideas, or compatibility results. Please do not post security-sensitive details publicly.

## Before proposing a change

- Describe the problem, the behavior you expect, your platform/runtime/model and a minimal reproduction. Do not include secrets, model weights, personal source, raw session logs or private workspace paths.
- For larger architectural changes, open an issue and discuss scope first. Prefer improvements that retain the existing explicit approval, independent verification and stop-on-denial boundaries.
- Keep the standard-library-only core unless a dependency is clearly justified and reviewed. Do not add automatic remote-model fallbacks, execution or apply tools, or approval bypasses.

## Local development

Use the [quick start](QUICKSTART.md) to create a Python environment in a source checkout. From the project root:

```powershell
python -m unittest discover -s tests -v
python tests/smoke_stdio.py
```

These do not require a running model or cloud allowance. Tests that require unavailable filesystem link privileges explicitly skip; report skips rather than treating them as passes. Do not change system security settings just to avoid a skip. With a trusted local model endpoint configured, `python tests/smoke_live.py` is an optional one-request connectivity test. It does not execute generated code.

Add regression tests covering the original failing case and the repaired behavior. Keep generated candidates and arbitrary untrusted code out of ordinary verification unless appropriate external isolation exists. See [SECURITY.md](SECURITY.md).

The offline GitHub Actions workflow has passed on Windows and Ubuntu with Python 3.10 and 3.12. This establishes offline CI evidence, not live runtime or client compatibility on every platform. CI does not request local inference or cloud comparisons. See [COMPATIBILITY.md](COMPATIBILITY.md) for the evidence and its scope.

## Benchmark changes

Use the same reviewed requirements and independent correctness checks for compared arms. Report failures, cache categories, local token counts and end-to-end time, along with model/runtime/platform and any changes to the experimental condition. Raw token counts are not subscription allowance or measured cost. Cloud pair commands marked `--run` must not be run as part of a routine test suite or CI; they can consume the user's cloud allowance. Never publish raw benchmark directories; share sanitized metrics and synthetic fixtures instead.

## AI-assisted contributions

AI-assisted contributions are welcome when the contributor discloses material AI assistance, reviews and understands the proposed changes, and provides reproducible evidence. The contributor remains responsible for correctness, licensing, and security. Do not submit unreviewed model output, fabricated results, or automated bulk issues and pull requests.

## Pull request checklist

- [ ] Explain the change and its tradeoffs.
- [ ] Include tests or a concrete reason a test cannot be added.
- [ ] Report test results, including skips and untested platforms.
- [ ] Keep existing `localcrew` MCP and `LOCALCREW_*` compatibility identifiers unless a migration has been agreed.
- [ ] Check that credentials, personal paths, raw logs, generated candidate files and model/runtime binaries are not part of the diff.
- [ ] Confirm that you have the right to contribute the code and documentation under the project's MIT license. Preserve applicable third-party notices; do not assume externally sourced code can be relicensed.

By submitting a contribution for inclusion, you agree to license your contribution under the project's MIT license. For suspected vulnerabilities, use [private vulnerability reporting](https://github.com/SonBoruBukucuu/kalfacore/security/advisories); avoid disclosing exploit details or sensitive information in a public issue.
