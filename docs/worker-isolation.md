# Kitsune MCP Worker Isolation (#230)

Opt-in, fail-closed macOS OS-level filesystem isolation for the benchmark's Kitsune MCP worker
(`framework/worker_isolation.py`). This enforces benchmark policy without changing Kitsune's trusted
local Python contract or touching the operator's browser/bridge (`~/.kitsune`, ports `47651`/`47652`).

## Boundaries

- **Harness (`benchmark.py`, `pilot.py`, `framework/runner.py`)**: owns private bridge and headless
  Firefox startup (`scripts/kitsune_runtime.py`), pre-login (`framework/arms.py:pre_login`), Pi auth,
  raw transcripts, grader state (`harness/`), and teardown. Never sandboxed by this profile.
- **Kitsune MCP worker & child Python workers**: wrapped at `framework/arms.py:surface()` after
  `pre_login()` when `BENCH_KITSUNE_ISOLATION=macos-sandbox` (or `1`/`true`/`on`). Runs under a
  `(deny default)` macOS Seatbelt profile written to `harness/kitsune-worker.sb` (`0o600`).
- **Agent workspace (`agent/`)**: locked read-only (`0o500` on POSIX) and contains no auth, raw
  transcripts, or grader state.

## What Is Allowed and Denied (macOS)

- **Allowed**: read/write inside the attempt's private `KITSUNE_HOME` (`HOME`/`TMPDIR` redirected
  there) and `/dev/{null,zero,random,urandom}`; read-only system trees (`/System`, `/usr/lib`, `/usr/share`,
  `/dev`, selected system configuration and dyld paths), `/usr/bin/env`, the Kitsune
  venv/Python runtime and editable package roots, and read-only `agent/`; `process-exec` limited to
  `/usr/bin/env` and runtime roots; outbound TCP only to `localhost:<KITSUNE_HTTP_PORT>`.
- **Denied**: reads/listings and writes at any other absolute path (including `harness/`, operator
  `$HOME`, `~/.kitsune`, `/tmp`, `/etc/passwd`, and symlinks escaping `KITSUNE_HOME`), shell binary
  exec (e.g. `/bin/sh`), other localhost/external ports, and inherited provider/grader env secrets
  (stripped via `/usr/bin/env -u`). Child Python processes inherit the same sandbox.

## Fail-Closed & Sanitized Reporting

- WAP rows record `configured` when the wrapper is requested, not proof that an MCP action ran.
  Check the tool transcript and perform a synthetic denial test before relying on a new runtime.
- Default is `off` (`enforced: false`, `status: "disabled"`). Historical grades and audits are untouched.
- Any invalid mode, non-macOS host, missing `/usr/bin/sandbox-exec`, operator port (`47651`/`47652`),
  or invalid `KITSUNE_HOME` raises `WorkerIsolationError` with a fixed reason code (`unsupported_platform`,
  `missing_sandbox_exec`, `invalid_isolation_mode`, `operator_port_forbidden`, `invalid_kitsune_home`)
  — no paths, tokens, or secrets are recorded.

## Unsupported Platforms and Residual Limitations

- **Linux / Windows**: unsupported; opting in fails closed (`unsupported_platform`) instead of
  claiming sandboxing.
- **macOS `sandbox-exec` deprecation**: Seatbelt CLI is Apple-deprecated and macOS-only.
- **Scope**: covers only the Kitsune MCP worker (`kitsune` arm), not Pi itself, CLI arms (`aside`,
  `egolite`), or other MCP servers.
- **Private scratch & metadata**: writes inside the disposable per-attempt `KITSUNE_HOME` and
  `file-read-metadata` (`stat` path existence) remain permitted for Python/runtime compatibility;
  transcript auditing (`framework/compliance.py`) remains required to flag agent filesystem attempts.
- **Private bridge token**: the worker retains its per-attempt `KITSUNE_TOKEN` in `env` to talk to
  its own disposable bridge, and `mach-lookup` remains open for macOS framework runtime calls.
