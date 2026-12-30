# Firefly and Nextcloud preflight (#232, #245)

Before paying for a model call, start **only your own** WAP Core port-mode site, then check it:

```sh
python3 scripts/php_site_preflight.py firefly --experiment "$WP_EXP_HASH" --colima --mount-dir "$TMPDIR"
python3 scripts/php_site_preflight.py nextcloud --experiment "$WP_EXP_HASH" --colima --mount-dir "$TMPDIR" \
  --image-pin sha256:cd9fe1743d0773a4393514a926474ec9380d6bf1598e486ef5ed5e2e6788e792
```

For the default local Colima VM on macOS, use its Docker socket and a shared temporary directory.
Omit `--colima` only for a local native Linux Docker daemon. Remote contexts, other VM profiles and
custom port maps are unsupported. The script does not create or remove containers. As with Core,
a bundled discovery request may cause CODE to start inside the selected site. It checks local
image and daemon architecture, optional `--image-pin`, free space on the temporary and Docker
filesystems (default floor 2 GiB each, set `--min-free-gib` for the workload), directory visibility
and existing container identity, status and bindings. Visibility is not proof of a successful bind:
confirm the actual mount in Core. Recent logs from the exact experiment-owned pinned container are
classified locally into fixed sanitized categories and never printed.

## Nextcloud Office diagnostic breakdown (#245)

For `nextcloud`, the JSON report adds a `nextcloud` object aligned with `seedDir/office-ready.sh`,
`seedDir/office-health.php` and Core `42f4a07` (`state_reset.py`):

- `login`: `GET /login` (HTTP 200 + `password` sentinel). Passing login never implies Office readiness.
- `office_health`: `GET /webarena-office-health.php` (mandatory Core gate: HTTP 200 + `office-ready`;
  404 reports `endpoint_missing`, 503 `Office startup failed` reports `startup_failed`, 503 pending
  reports `pending`). Failing `office_health` always fails closed even if discovery responds.
- `discovery`: `GET /custom_apps/<richdocumentscode|richdocumentscode_arm64>/proxy.php?req=/hosting/discovery`
  only for an identified bundled app after startup or a recorded startup failure. Unknown app paths
  are not inferred from the image architecture. While the ready marker is absent and startup is
  pending, let Core initialize the service. External mode is `external_not_probed`.
  Explicitly separates `no_glibc`, `not_supported`, `binary_incompatibility`, `pending`,
  `endpoint_missing` and `invalid_response` (bare HTTP 200 without `<wopi-discovery>` XML fails closed).
- `bundled_startup`: bounded read-only inspection of the exact pinned container's
  `/tmp/webarena-office.ready`, `/tmp/webarena-office.failed`, `/tmp/richdocumentscode-33/coolwsd.pid`
  (`/proc/<pid>` liveness) and the last 100 lines (<=32 KiB) of `/tmp/webarena-office-startup.log`.
  `failing_binary_stages` records `glibc_probe`, `appimage`, `coolwsd` or `php_occ` **only from
  positive evidence** in observed output; it never guesses a binary from `architecture_mismatch` alone.
- `spreadsheet_support` vs `spreadsheet_open`: `spreadsheet_support` reports `advertised_xlsx_edit`
  only when valid `<wopi-discovery>` XML advertises an `xlsx` `edit` action with a non-empty `urlsrc`.
  `spreadsheet_open` is always `unverified` in preflight: HTTP 200 or discovery never proves an actual
  browser spreadsheet open, edit or save.

Exit 1 means stop and inspect, not a failed agent task. A timeout alone is not evidence of a crash.
An architecture mismatch is reported separately; it is not proof of a cause. Exit 0 only verifies
the observed preconditions, not release readiness. Confirm Core reset, login, Office readiness, a
real spreadsheet open and a failing no-action negative control separately. Never skip the Nextcloud
Office check. Do not retry completed cells; resume missing cells only with matching build, image,
task data, environment and model pins.

Observed on arm64 Colima with amd64 images (Core `42f4a07`, local Nextcloud pin
`sha256:cd9fe1743d0773a4393514a926474ec9380d6bf1598e486ef5ed5e2e6788e792`,
[Neon run](https://github.com/junyeong-nero/kitsune-benchmark/pull/235)): Firefly `wap-057` crashed
under default PHP settings; a read-only PHP override disabling OPcache, JIT and PCRE JIT allowed
reset, login, negative control and both agent grades. Nextcloud `wap-171` served HTTP with the
override but bundled Office failed. After the disk increase, storage was no longer a blocker
([RC3](https://github.com/junyeong-nero/kitsune-benchmark/pull/243)).

### Isolated loader control (31 December 2026)

With the above image ID on arm64 Colima, an isolated `linux/amd64` container ran as `www-data` with
no network, no host mounts, a read-only root and 128 MiB memory limit. `getconf GNU_LIBC_VERSION`
reported glibc 2.41. With `LD_TRACE_LOADED_OBJECTS=1`, `/bin/true` returned 0 but the bundled
`/usr/src/nextcloud/custom_apps/richdocumentscode/collabora/Collabora_Online.AppImage` returned
126 (`Exec format error`) under both `/bin/sh` and `/bin/bash`. The equivalent PHP `exec()` probe
also returned 126. The pinned `proxy.php` maps a nonzero result from this specific check to
`no_glibc`; the label **does not prove glibc is absent**. This isolates an AppImage loader failure,
not its underlying emulation cause or the result of an actual document-open test.

No compatible Office runtime was verified. Leave both `wap-171` cells ungraded. Changing image,
architecture or Office provider requires a separate comparison, not a backfill of the RC3 run.
