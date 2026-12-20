# Resumable Serial Per-Site Runner

[Documentation index](README.md) · [Scoped Docker Teardown](docker-teardown.md) · [Project README](../README.md)

Running all 18 WebArena-Pro sites simultaneously requires substantial RAM and disk overhead on a local
workstation. `framework/serial_runner.py` and `scripts/serial_benchmark.py` implement a resumable,
site-grouped serial runner (#199) wired directly to `framework/docker_cleanup.py`'s
`ScopedDockerLifecycle` (#218) so only the local site(s) required by the active group run at once.

## Site-Grouped Serial Lifecycle

Tasks are grouped deterministically by `tuple(sorted(task['sites']))` in first-seen group order:

- **Single-site tasks** (for example `['acidwave']`) run together under group key `acidwave`.
- **Multi-site tasks** (for example `['metabase', 'acidwave']`) are normalized to sorted order and
  grouped under `acidwave__metabase`.
- **One active site group at a time**: a site group starts all of its sites, executes all runnable
  cells (tasks × arms × repeats) belonging to that group, and tears down its sites and run-owned
  Docker resources completely before the next site group starts.
- **Counterbalanced arm rotation across tasks and repeats**: for task global index `i` and repeat
  `r` (`1..repeats`), the starting arm index is `(i + (r - 1)) % len(arms)`, preserving the
  published matrix rotation for `repeats=1` and counterbalancing across repeats for `repeats > 1`.
- **Deterministic identifiers**: every planned cell receives a stable `cell_id`
  (`r{repeat:02d}-{harness}-{task}-{arm}`, e.g. `r01-pi-wap-001-kitsune`) and sequential 1-indexed
  `order`.

## Persisted Run Manifest (`manifest.json`)

Each run writes `<run_dir>/manifest.json` atomically via temp file + `fsync` + `os.replace` with
`0o600` permissions (inside a `0o700` run directory).

Top-level schema (`version: 1`):

| Field | Description |
| --- | --- |
| `version` | Schema version (`1`). |
| `run_id` | Validated run identifier (e.g. `serial-20261217-120000-a1b2c3d4`). |
| `created_at` / `updated_at` | UTC ISO-8601 timestamps. |
| `config` | Immutable run configuration: `model`, `harness`, `arms`, `tasks`, `repeats`, `site_groups`, and `pins` (`benchmark_sha`, optional git SHAs from `BENCH_KITSUNE_CHECKOUT`/`BENCH_WAP_CORE`, and explicit `--pin key=value` pairs). |
| `plan` | Ordered list of cell specs (`cell_id`, `order`, `repeat`, `site_group`, `sites`, `harness`, `model`, `task`, `split`, `arm`, `browser_mode`, `timeout`). |
| `cells` | Per-`cell_id` status map (`pending` \| `in_progress` \| `completed` \| `failed_attempt` \| `infra_error` \| `stopped`), attempt count, transcript filename, result status/error tag, sanitized `infra` detail, and `archived_attempts` paths. |

Diagnostics are strictly sanitized: credentials, cookies, raw exception text, stdout/stderr, and
page data are never persisted in `manifest.json` or `results.jsonl`.

## Strict Compatible Resume Semantics

Resuming with `--resume <run_dir>` fails closed (`exit 2`, zero mutations) if:

- `manifest.json` is missing, unreadable, invalid JSON, or fails strict schema validation.
- Any requested `model`, `harness`, `tasks`, `arms`, `repeats`, `pins`, or planned cell order does
  not match `manifest.json` (stale configuration refusal).
- A cell is already completed and an execution attempt would duplicate it (`DuplicateCellExecutionError`).

File existence alone is **never** proof of completion. Every planned cell is classified using the
conjunction of `manifest.json`, `results.jsonl`, and transcript validity (non-empty file with valid
JSONL event lines before any `# stderr` trailer):

| Observed cell state | Action on resume | Notes |
| --- | --- | --- |
| `manifest=completed` + `results.jsonl` `status in ('pass', 'fail')` + valid transcript | `skip` | Finished; never duplicated. |
| `manifest=completed` + `status == 'error', error == 'timeout'` + valid transcript | `skip` (default) or `archive_and_rerun` (`--retry-timeouts`) | Configurable timeout retry. |
| Empty or truncated/partial transcript (even with a `pass` row) | `archive_and_rerun` | Treated as unfinished. |
| Missing `results.jsonl` row (even with a transcript file) | `archive_and_rerun` | Treated as unfinished. |
| `in_progress`, `stopped` (`interrupted`), `infra_error`, or non-timeout `error` | `archive_and_rerun` | Treated as unfinished. |
| `pending` with no prior artifacts | `run` | Fresh execution. |

### Failed-Attempt Preservation

Before rerunning any `archive_and_rerun` cell, prior partial or failed artifacts are moved into a
monotonic archive directory that is never overwritten or deleted:

```text
<run_dir>/failed_attempts/<cell_id>-attempt-<n>/
  metadata.json     # cell_id, attempt number, timestamp, reason, archived_files
  result.jsonl      # superseded result row(s) removed from active results.jsonl
  <cell_id>.jsonl   # prior partial/failed transcript (if present)
  <cell_id>-runtime/# prior runtime log directory (if present)
```

Active `results.jsonl` is atomically rewritten without the superseded failed row(s) so downstream
tools such as `summary.py` see one authoritative row per cell while full failure history remains
preserved under `failed_attempts/`.

## `ScopedDockerLifecycle` Integration

Each active site group runs inside a dedicated `ScopedDockerLifecycle` backed by:

- Ledger path: `<run_dir>/docker-ledgers/<site-group>.json` (`0o600` atomic writes)
- Group run ID: `<run_id>-<site-group>`
- Ownership labels passed to the site starter via `ownership_labels(group_run_id, site=site)` and
  `KITSUNE_BENCH_*` environment variables (`KITSUNE_BENCH_RUN_ID`, `KITSUNE_BENCH_SITE`,
  `KITSUNE_BENCH_DOCKER_LABELS`, `KITSUNE_BENCH_DOCKER_LABEL_ARGS`)

Lifecycle guarantees:

1. Pre-existing containers, volumes, and networks are snapshotted before starting the site and can
   never be deleted.
2. Both resources returned explicitly by `site_starter` and newly created resources whose live
   Docker labels unambiguously match `kitsune-benchmark.managed=true` and
   `kitsune-benchmark.run-id=<group_run_id>` are recorded in the ledger.
3. On normal site-group completion, exception, or `SIGTERM`/`SIGINT`, `ScopedDockerLifecycle`
   tears down **only** that site group's sites (reverse start order) and verified run-owned
   containers → volumes → networks. No global prune, no name-substring matching, and no image
   removal ever occurs.
4. On live resume after a hard crash (`SIGKILL`), any existing site-group ledger with unstopped
   sites or leaked owned resources is recovered via `teardown_from_ledger` and archived to
   `docker-ledgers/<site-group>-attempt-<n>.json` before starting a clean site session.
5. The operator's Kitsune bridge (ports 47651/47652), unrelated containers, unused volumes, and
   cached images (`alpine:latest`, `webarenapro/*`) remain untouched.

## CLI Usage & Dry-Run Mode

Preview a new site-grouped plan with zero mutations (no directories created, no sites started, no
Docker calls):

```sh
python3 scripts/serial_benchmark.py \
  --out runs/serial-01 \
  --task wap-001 --task wap-003 --task wap-128 \
  --arm kitsune --arm playwright \
  --repeats 2 \
  --pin kitsune_sha=b2d6e16 \
  --dry-run --json
```

Execute a serial run with site start/stop command templates (`{site}` and `{labels}` are expanded
without invoking a shell):

```sh
python3 scripts/serial_benchmark.py \
  --out runs/serial-01 \
  --model claude-opus-5-5 \
  --pin kitsune_sha=b2d6e16 \
  --site-start-cmd "uv run webarena-pro env start {site} {labels}" \
  --site-stop-cmd "uv run webarena-pro env stop {site}"
```

Preview resume classification and any existing Docker ledgers with zero mutations:

```sh
python3 scripts/serial_benchmark.py --resume runs/serial-01 --dry-run --json
```

Resume an interrupted or failed run (add `--retry-timeouts` to archive and rerun prior timeouts):

```sh
python3 scripts/serial_benchmark.py \
  --resume runs/serial-01 \
  --site-start-cmd "uv run webarena-pro env start {site} {labels}" \
  --site-stop-cmd "uv run webarena-pro env stop {site}"
```

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Dry-run preview succeeded or all planned cells completed cleanly. |
| `2` | Fail-closed abort: invalid CLI flags, conflicting `--out`/`--resume`, missing/corrupt manifest, config or pin mismatch, unsafe site command, infrastructure error, non-timeout agent error, or Docker teardown failure. |
| `130` | Interrupted by `SIGTERM` or `SIGINT` (after scoped teardown of the active site group). |

## Live Docker / Colima Smoke Test

`scripts/smoke_docker_teardown.py` is an opt-in standalone smoke test that exercises the real
`SubprocessDockerClient` and `ScopedDockerLifecycle` against a local Docker/Colima daemon using
only the already-cached local `alpine:latest` image (13 MB). It refuses to pull images unless
`--allow-pull` is passed, never removes any image, and removes only the exact temporary fixture IDs
it created.

Run command:

```sh
python3 scripts/smoke_docker_teardown.py --json
```

What it verifies against the live daemon:

1. **`dry_run_preview`**: creates 2 unrelated unlabeled fixtures (`wap-acidwave-smoke-unrelated-*`,
   `wap-smoke-unrelated-vol-*`) and 3 run-owned labeled fixtures (`wap-acidwave-smoke-owned-*`,
   `wap-smoke-owned-vol-*`, `wap-smoke-owned-net-*`), runs `preview_teardown`, and verifies exact
   planned IDs with zero mutations (all 5 fixtures and `alpine:latest` intact).
2. **`normal_teardown`**: runs `ScopedDockerLifecycle` teardown and verifies all 3 run-owned
   resources are stopped/removed while the unrelated container, unrelated unused volume, and
   `alpine:latest` image remain 100% intact.
3. **`retry_idempotency`**: runs `teardown_from_ledger` a second time against the same ledger and
   verifies every resource is reported `already_gone` with zero errors and unrelated resources still
   intact.
4. **`sigterm_teardown`**: spawns a child Python process that creates labeled owned container,
   volume, and network inside `ScopedDockerLifecycle`, sends `SIGTERM`, verifies child exit code
   `130`, confirms all 3 owned resources were removed, and confirms unrelated fixtures and
   `alpine:latest` remain intact.
5. **`post_cleanup`**: removes the 2 temporary unrelated smoke fixtures by exact ID and confirms
   zero leaked containers, volumes, or networks.

### Verified Local Colima / Docker Engine 29.5.2 Result

Executed on local Colima with Docker Server `29.5.2` and cached `alpine:latest`
(`sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf`):

- `dry_run_preview`: **passed** (`0.152s`) — planned 1 site, 1 container, 1 volume, 1 network; zero mutations
- `normal_teardown`: **passed** (`1.161s`) — removed 1 site, 1 container, 1 volume, 1 network; unrelated fixtures and `alpine:latest` preserved
- `retry_idempotency`: **passed** (`0.058s`) — all resources `already_gone`, zero errors, unrelated fixtures preserved
- `sigterm_teardown`: **passed** (`1.702s`) — child exited `130`, all 3 owned resources removed, unrelated fixtures and `alpine:latest` preserved
- `post_cleanup`: `zero_leaks=true`, `image_intact=true` (confirmed via `docker ps -a`, `docker volume ls`, `docker network ls`, and `docker image inspect alpine:latest` before and after)
