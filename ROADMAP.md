# KalfaCore roadmap

The goal is useful, independently verifiable local delegation, not a promise to reduce every cloud coding task's cost. This experimental beta is open for small contributions. Plans can change after evidence and review; nothing below is a release-date commitment.

## Available today

- MIT-licensed, standard-library Python MCP bridge with bounded local delegation.
- Preview-only source proposals, explicit review and staged candidates.
- Restricted fixture and reviewed DAG experiments with independent tests and bounded repair.
- Local-only demo plus documented successful, negative and stopped benchmark runs.
- [Private vulnerability reporting](https://github.com/SonBoruBukucuu/kalfacore/security/advisories) is enabled. Do not post sensitive findings publicly.

## Near-term work

1. Reduce first-run friction and verify instructions on more platforms.
2. Collect voluntary offline, live-runtime and coding-client compatibility reports separately.
3. Expand focused regressions for malformed proposals, stop conditions and receipt integrity.
4. Improve compact delegation with fair, repeatable comparisons; retain negative results.
5. Triage private vulnerability reports and strengthen focused security regressions before broad security-focused testing.

## Starter tasks

Each task is intentionally small. Check existing issues before starting and discuss scope if you have questions. No paid cloud request, privileged system change, sensitive project or new model download is needed.

| Task | Acceptance criteria |
| --- | --- |
| [Add a Unix shell quick-start example](https://github.com/SonBoruBukucuu/kalfacore/issues/1) | Document a fresh venv, offline tests and stdio smoke in Bash or Zsh. Specify the OS actually tested and honestly mark untested alternatives. Keep the Windows example and no-network boundaries intact. |
| [Make the offline demo easier to understand](https://github.com/SonBoruBukucuu/kalfacore/issues/2) | Add a short explanation of its five test methods and why a handwritten input is rejected; do not relabel canned responses as real inference, change the fixture or invent performance numbers. |
| [Add a malformed-response regression to the public demo](https://github.com/SonBoruBukucuu/kalfacore/issues/3) | Identify a missing case in `tests/test_public_demo.py`, use a mock API and assert fail-closed behavior, no additional model calls after rejection, and unchanged originals. Keep the review boundaries intact. |

Independent compatibility reports under [COMPATIBILITY.md](COMPATIBILITY.md) are equally valuable, whether their results pass, fail or skip. Pull requests need meaningful work and review; no artificial contributions, votes or stars are requested.
