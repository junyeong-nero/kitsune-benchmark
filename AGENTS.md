# AGENTS.md

## Repository boundary: benchmark work only

- `kitsune` and `kitsune-benchmark` are separate workstreams. In this repository, own the benchmark
  harness, fixtures, measurement, grading diagnostics and reports. Treat Kitsune as a read-only input.
  Do not implement product fixes, change its branches, merge its PRs, or tag, sign or publish releases
  from a benchmark task. Report product findings with evidence for the separate Kitsune workflow.
- Benchmark a clean, isolated checkout of the requested Kitsune ref. Resolve the latest `main` from
  the remote unless a different target is specified. Check whether the requested fixes are actually
  present. Distinguish product changes from tests, diagnostics and docs; never silently merge branches
  for a run or attribute differences to changes that are absent from the tested runtime.
- Use **Neon High only** (`google/antigravity-gemini-4-neon:high`) for this operator's runs unless
  explicitly authorized otherwise. Never fall back to Claude/Opus. Keep historical comparisons separate.

## WebArena-Pro site host: GitHub Codespaces

- For this operator, run WebArena-Pro sites and Core on the existing `kitsune-benchmark` GitHub
  Codespace. Keep Pi, the private Kitsune runtime and Firefox on the Mac. Follow `docs/running.md`
  for SSH forwarding, site readiness and egress checks. Record the remote host separately from local runs.
- Verify remaining included compute and storage before starting. If unavailable, exhausted or blocked,
  pause and report it. Do not raise spending limits, start paid infrastructure or fall back to local
  Colima without explicit approval. A new billing month alone is not proof that the quota reset.

## RAM budget: run alongside the operator's Zen browser

- **Assume Zen stays open.** Its presence is not a reason to delay a benchmark or ask the operator
  to close tabs. When the checks below pass, proceed without another confirmation. If they fail,
  check the launcher and benchmark-owned processes first, not the operator's browsing session.
- Keep **aggregate agent workload RAM strictly below 8 GB (8,000,000,000 bytes)**, not 8 GB per process.
  Count subagents, background jobs, test browsers and their children, builds, and the Docker/Colima VM
  together. Count VM memory once, not again for each guest process.
- Do not use fixed start/stop budgets for the Mac. Before launching a browser and between cells,
  use current memory pressure, estimated free/reclaimable RAM, Zen usage, the running Colima profile's
  allocation and observed workload peaks. Leave headroom for startup and for macOS and Zen.
  Run memory-heavy jobs serially. Recalculate during long jobs and use runtime limits where supported.
- On macOS, use `python3 scripts/macos_memory.py` to check the current budget. For Codespaces and
  local HTML fixtures, `--allow-stopped` counts a confirmed stopped default Colima VM as zero; a running
  VM still counts and an unknown state is not safe. A launcher must
  explicitly apply it: the script reports an estimate, not an OS-enforced quota. Require `can_start`
  to stay true for 30 seconds before launch, and recheck with the observed peak before each cell.
  A true `can_continue` alone is not permission to start another browser. During a run, sample at
  least every 2 seconds. Treat missing readings or non-normal pressure as unsafe; never raise the
  limit simply to get a waiting run started.
- Calibrate browser startup separately from the headroom reserved for Zen and macOS. The initial
  startup allowance is an estimate, not a measured Firefox requirement. Record the pre-launch baseline,
  peak aggregate bytes, incremental peak and sampling interval for comparable isolated runs. Include
  the browser, private bridge, MCP worker and Pi. Do not add the full peak to a baseline already
  included in that peak. A dry run, idle VM or browser-only smoke test is not a full-cell measurement.
  Use representative measurements with a safety margin for future tuning. If evidence is missing,
  incomplete or from a different setup, keep the conservative estimate and report the blocker.
- A pressure stop need not discard completed setup. After the private runtime has shut down,
  a lightweight watcher may wait until the original deadline and resume an interrupted **read-only,
  model-free** browser preflight once. Recheck the pins and require a fresh 30 seconds of
  `can_start` with the previous peak. Do not automatically retry model calls, writes, unknown
  failures or interrupted benchmark cells. A second stop ends the preflight.
- If headroom is insufficient, pressure rises, or the budget cannot be verified, do not start more work.
  Checkpoint and scale down or stop only jobs you started. Never close the operator's Zen, tabs, bridge
  or unrelated processes to free memory.
- Report the exact stop trigger and last completed step once, then update on a state change or request.
  Distinguish a launcher refusing admission, a macOS pressure warning, a measured limit violation and
  an actual OOM. None alone identifies Zen as the cause. Say whether a watcher is live, what it can
  resume, and whether any model cells ran. Never describe preflight as benchmark progress.

## The operator's Kitsune bridge is not a benchmark leftover

The operator uses Kitsune in their own browser while benchmarks run. Its bridge listens on the default ports
**47651 (HTTP) and 47652 (WebSocket)** with `~/.kitsune` as its home. It may run from any checkout or venv,
including `/tmp/mcp158/...` or another path a benchmark also uses, so the command line says nothing about who owns it.

- Never stop a `kitsune.bridge` process (or any process) because its name or path looks like a benchmark leftover.
- Before killing a Kitsune bridge, check its ports with `lsof -nP -a -p <pid> -iTCP -sTCP:LISTEN`. If it listens on
  47651 or 47652, leave it running. Do not run `kitsune-bridge stop` or `POST /api/shutdown` against the default ports.
- Clean up only the processes you started: stop runtimes through their own teardown, or by the PID or private
  `KITSUNE_HOME/bridge.pid` that your run recorded.
- Every Kitsune MCP server or Python client a benchmark starts must use a private `KITSUNE_HOME`, ports other than
  47651/47652 and its own token (see `scripts/kitsune_runtime.py`, `scripts/mcp_tools_cost.py`). A Kitsune
  server started with default settings replaces the operator's bridge when its build differs.

## Benchmark before releasing Kitsune

Use the release candidate (RC) benchmark as a release gate. Prefer to commit the final version bump before
benchmarking, then tag that exact commit only after validation and release approval.

### Identify the build by commit, not by package version

- Before each run, check the actual `BENCH_KITSUNE_CHECKOUT`, not the benchmark repo or the operator's install.
  Record `git rev-parse HEAD` (full SHA), `git describe --tags --always --dirty`, tags pointing at HEAD,
  package version and `git status --porcelain` in the run metadata. Use a clean checkout for release comparisons.
- Pin the same Kitsune SHA and browser/tool versions across models. Verify each Kitsune cell's `ready <sha>`
  against the recorded commit, including after a resume. Stop on a mismatch; do not pool different builds.
- In reports, READMEs and figures, show the short SHA alongside the exact release tag, e.g. `v0.9.2 (b2d6e16)`.
  For an untagged build use `main (851b0d4)` or `RC (<sha>)`, not the package version or a later release tag.

### Scope and release decision

1. During development, run the affected tasks (typically 1–3) and smoke-test relevant changes before merge.
2. Before each release, run **Kitsune only** on the full task set with the authorized model scope. Compare against the
   previous release under matched conditions: task-level passes and regressions, cached and uncached input,
   tool calls, tool error rate, timeouts and median agent time. Record exclusions and infrastructure failures
   separately; an incomplete run is not a pass.
3. Investigate regressions before recommending release. For uncertain changes, repeat the affected cells at
   least three times per build with counterbalanced order. If the candidate changes, pin the new SHA and revalidate.
4. After release, smoke-test the published package, update the benchmark README, docs and figures, and
   hand off the corresponding product updates to the Kitsune workflow. Keep historical results tied to
   the commits actually measured.

Reserve the full competitive matrix (six arms × full task set × authorized models) for major releases, competitor
updates or explicit requests. Do not present older competitor results as part of a new release run.
