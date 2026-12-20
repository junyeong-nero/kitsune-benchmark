# Scoped Docker Teardown

[Documentation index](README.md) · [Project README](../README.md)

Benchmark runs that start per-site Docker containers, volumes, and networks must clean up only the
resources created by that run. Shared hosts, Codespaces, and developer machines often run unrelated
containers, keep cached WebArena-Pro images (~28 GB across 18 sites), and hold pre-existing volumes
or networks that must survive every run.

`framework/docker_cleanup.py` and `scripts/docker_teardown.py` implement a strict, fail-closed
teardown contract scoped to a single `run_id`.

## Ownership Contract

A resource is eligible for deletion **only** when all three checks hold simultaneously:

1. **Docker labels (live metadata)** — Resources created for a run carry the canonical ownership labels:
   - `kitsune-benchmark.managed=true`
   - `kitsune-benchmark.run-id=<run_id>`
   - `kitsune-benchmark.site=<site>` (optional, recommended for per-site resources)
2. **Persisted run ledger** — Each run maintains an atomically written JSON ledger (`0o600`
   permissions via temp file + `os.replace`) recording:
   - `version`, `run_id`, and `created_at`
   - `preexisting`: exact snapshot of container IDs, volume names, and network IDs present before
     the run started
   - `started_sites` and `stopped_sites`
   - `owned`: exact container IDs, volume names, and network IDs registered at creation
   - `removed`: exact IDs/names already verified removed (so retries and resumes are idempotent)
3. **Pre-existing snapshot guard** — Any container ID, volume name, or network ID captured in
   `preexisting` is permanently protected from deletion for that run, even if a bug mislabels it or
   injects its ID into `owned`.

Before removing any candidate container, volume, or network, teardown runs a live exact-ID `inspect`
and verifies:
- The ID/name is **not** in `preexisting`.
- The live ID/name returned by Docker matches the ledger entry exactly.
- Live labels carry `kitsune-benchmark.managed=true` and `kitsune-benchmark.run-id=<run_id>` (and if
  both the ledger and live labels specify `kitsune-benchmark.site`, they agree).

## Prohibited Operations

The following destructive patterns are explicitly prohibited and blocked in `SubprocessDockerClient`:

- **No global prune** (`docker system prune`, `docker volume prune`, `docker container prune`,
  `docker network prune`, `docker image prune`): global prune destroys unrelated unused volumes,
  stopped containers, and cached layers belonging to the host or other runs.
- **No name-substring or wildcard matching** (e.g. `*wap*`, `*acidwave*`, `*bench*`): unrelated
  containers or volumes on the same host can share site name substrings without belonging to the
  current benchmark run.
- **No image removal** (`docker rmi`, `docker image rm`, `rm -f` / `rm -v`): WebArena-Pro site
  images are large, shared across runs, and expensive to re-pull; shared/cached images are always
  preserved.

`SubprocessDockerClient` validates every CLI invocation against a strict exact-ID allowlist before
calling `subprocess.run(..., shell=False)`.

## Teardown Order

Teardown executes in a fixed order:

1. **Site lifecycle first**: stop each site in `started_sites` in reverse start order through the
   configured `site_stopper` (or `--site-stop-cmd`). A site-stop failure is recorded in
   `sites.errors` without aborting cleanup of verified run-owned leftovers.
2. **Containers**: stop (if running) and remove verified run-owned containers by exact ID.
3. **Volumes**: remove verified run-owned volumes by exact name.
4. **Networks**: remove verified run-owned networks by exact ID.
5. **Images and unowned resources**: never inspected for deletion and never touched.

## Fail-Closed Behavior on Corruption, Ambiguity, Interruption, and Resume

- **Corrupt, missing, or mismatched ledger (`fail_closed=True`)**: If the ledger file is missing,
  unreadable, invalid JSON, schema-invalid, or has a `run_id` different from the expected `run_id`,
  teardown aborts immediately without invoking any site stopper or mutating Docker command.
- **Ambiguous live ownership (`skipped_ambiguous`)**: If `inspect` returns missing labels, a
  different `run_id`, unexpected metadata, or multiple objects, that resource is skipped and
  recorded in `skipped_ambiguous` rather than deleted.
- **Already-gone resources (`already_gone`)**: If a resource is already listed in `removed` or
  `inspect` / `rm` confirms `No such container|volume|network|object`, it is recorded cleanly as
  `already_gone` and persisted to `removed` so retries and resumes are idempotent.
- **Signals (`SIGTERM` / `SIGINT`)**: `ScopedDockerLifecycle` installs POSIX signal handlers that
  ignore repeated stop signals during unwinding, raise `KeyboardInterrupt` so scoped teardown runs
  and persists ledger updates atomically, and restore the previous signal handlers in `finally`. If
  the process is hard-killed (`SIGKILL`), re-running teardown against the persisted ledger resumes
  cleanly without touching pre-existing or unrelated resources.

## Dry-Run Preview

Pass `dry_run=True` (or `--dry-run` on the CLI) to inspect the exact teardown plan without executing
any mutating Docker command, site stopper, or ledger write. Note that `--dry-run` lists unstopped
`started_sites` under `sites.planned` even when `--site-stop-cmd` is omitted, whereas live
execution without `--site-stop-cmd` skips site stops and cleans only verified run-owned Docker
containers, volumes, and networks.

```sh
python3 scripts/docker_teardown.py \
  --ledger runs/20261204-run1/docker-ledger.json \
  --run-id run-20261204-01 \
  --dry-run
```

Add `--json` for machine-readable output:

```sh
python3 scripts/docker_teardown.py \
  --ledger runs/20261204-run1/docker-ledger.json \
  --run-id run-20261204-01 \
  --dry-run \
  --json
```

## CLI Usage

Execute scoped teardown from a persisted ledger:

```sh
python3 scripts/docker_teardown.py \
  --ledger runs/20261204-run1/docker-ledger.json \
  --run-id run-20261204-01 \
  --site-stop-cmd "uv run webarena-pro env stop {site}"
```

Omit `--site-stop-cmd` if site teardown is handled externally and you only want to clean verified
run-owned leftover containers, volumes, and networks.

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Teardown or dry-run preview completed without errors or fail-closed abort |
| `1` | One or more site-stop or Docker removal operations failed (see `errors` in report) |
| `2` | Fail-closed abort: missing/unreadable/corrupt/invalid ledger, `run_id` mismatch, or invalid `--site-stop-cmd` |

## Programmatic Usage

```python
from pathlib import Path
from framework.docker_cleanup import (
    ScopedDockerLifecycle,
    SubprocessDockerClient,
    build_site_stopper,
    docker_label_args,
    preview_teardown,
)

client = SubprocessDockerClient()
stopper = build_site_stopper('uv run webarena-pro env stop {site}')
ledger_path = Path('runs/run-20261204-01/docker-ledger.json')

with ScopedDockerLifecycle(
    run_id='run-20261204-01',
    ledger_path=ledger_path,
    client=client,
    site_stopper=stopper,
) as lifecycle:
    lifecycle.record_site('acidwave')

    # Pass deterministic ownership labels when creating run-owned resources:
    label_flags = docker_label_args('run-20261204-01', site='acidwave')
    # ... create container/volume/network with label_flags ...
    lifecycle.record_container(container_id, site='acidwave')
    lifecycle.record_volume(volume_name, site='acidwave')
    lifecycle.record_network(network_id, site='acidwave')

    # Optional zero-mutation preview before exit:
    preview = lifecycle.preview()
    print(preview.format_text())

# On normal exit, exception, or SIGTERM/SIGINT, lifecycle.report holds the TeardownReport.
```

To preview or resume teardown later from the saved ledger:

```python
report = preview_teardown(ledger_path, 'run-20261204-01', client)
```
