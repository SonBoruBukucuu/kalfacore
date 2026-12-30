# KalfaCore quick start (experimental preview)

KalfaCore is a local Python stdio MCP bridge. It delegates bounded tasks to an already running loopback model API. It is not a model downloader, a runtime, a cloud proxy, or a general autonomous coding agent. It does not change source files through MCP and does not automatically fall back to a remote model.

KalfaCore was developed as LocalCrew. The `localcrew` client registration, tool names, `LOCALCREW_*` environment variables and `.localcrew/` data directory are deliberately retained for compatibility. Do not rename or remove an existing working registration simply because of the rebrand.

## 1. Start from an extracted or checked-out source directory

Requirements: Python 3.10 or later, an MCP-capable coding client for integration, and a separately installed compatible local model runtime. The clean installation has been tested on Windows ARM64 with Python 3.12.10. Other Python versions/operating systems have not yet been clean-install tested.

From PowerShell, in the KalfaCore source directory:

```powershell
python -m venv --without-pip .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m unittest discover -s tests -q
& $python tests\smoke_stdio.py
```

No package downloads or `pip install` are required. The unit tests and stdio smoke test do not request model generation or use cloud allowance. The stdio smoke test starts the server from a different working directory, checks the handshake and tool list, and verifies that unconfigured file access and unknown tools are rejected. The server does not need to be running yet. No GitHub URL is needed to run these commands once the source is available.

## 2. Connect to your local model

Start your own runtime, bound to loopback only. For example, the following environment matches the TriDrake configuration tested on Windows ARM64:

```powershell
$env:LOCALCREW_BASE_URL = 'http://127.0.0.1:8484/v1'
$env:LOCALCREW_MODEL = 'qwen4-35b-a3b'
$env:LOCALCREW_REASONING_EFFORT = 'none'
Remove-Item Env:LOCALCREW_ROOT -ErrorAction SilentlyContinue
& $python tests\smoke_live.py
```

This live test calls `/models` and sends one small local generation through a genuine stdio MCP process. It prints the configured/available models and a candidate result with usage metadata; inspect the model output yourself. It does not execute generated code. A successful connectivity test is not a general model-correctness or token-savings result.

For GenieX, use its running server's loopback port and exact model ID instead. The bridge defaults to `http://127.0.0.1:18181/v1` and `local/qwen3-coder`; omit `LOCALCREW_REASONING_EFFORT` if your runtime does not accept the parameter. Model files and runtimes are not included.

## 3. Register with a coding client (optional)

For a first-time Codex CLI registration of the tested TriDrake configuration, from the same source directory:

```powershell
$server = (Resolve-Path .\server.py).Path
codex mcp add localcrew --env 'LOCALCREW_BASE_URL=http://127.0.0.1:8484/v1' --env 'LOCALCREW_MODEL=qwen4-35b-a3b' --env 'LOCALCREW_REASONING_EFFORT=none' -- $python $server
codex mcp list
```

Do not overwrite an existing MCP registration unintentionally. Restart the client or start a new session if required. Check the tool list and call `localcrew_status` when uncertain about availability. This syntax matches the installed CLI help on the test machine; the fresh-install smoke test exercises stdio directly and does not modify client registration or prove compatibility with every client version. Other clients need their own stdio MCP configuration.

Try a short narrow task, such as asking the parent to delegate a small function to the local worker and independently verify its result. Start with file access off. Only configure `LOCALCREW_ROOT` for an explicitly approved nonconfidential project when file access is needed. Do not send secrets; a cloud parent can receive local outputs.

## 4. Before using generated code

- Treat every model response as untrusted. Review it and independently test it in an appropriate isolated environment.
- MCP proposals are previews, not edits. Staged records and logs can contain code or private information; `.localcrew/` is ignored by Git but is not encrypted.
- The restricted experimental DAG verifies disposable copies, not arbitrary untrusted programs; it is not a security sandbox.
- File paths containing links, reparse points or hard-linked files are intentionally unsupported. Review test subprocesses run with a limited environment; tests requiring custom environment variables may not work. See the [security model](SECURITY.md) for the threat model and its limits.
- Use the deterministic local or offline checks first. Cloud comparison commands explicitly marked `--run` in the benchmark harnesses may consume cloud allowance; read the relevant documentation before running any comparison. Other `--run` commands are local-only when specifically documented as such.

See the [workflow reference](WORKFLOWS.md) for the full tool and workflow documentation, and [BENCHMARKS](BENCHMARKS.md) for both positive and negative observations and their limitations.
