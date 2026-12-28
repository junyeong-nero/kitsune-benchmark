# Firefly and Nextcloud preflight (#232)

Before paying for a model call, start **only your own** WAP Core port-mode site, then check it:

```sh
python3 scripts/php_site_preflight.py firefly --experiment "$WP_EXP_HASH" --colima --mount-dir "$TMPDIR"
python3 scripts/php_site_preflight.py nextcloud --experiment "$WP_EXP_HASH" --colima --mount-dir "$TMPDIR"
```

For the default local Colima VM on macOS, use its Docker socket and a shared temporary directory.
Omit `--colima` only for a local native Linux Docker daemon. Remote contexts, other VM profiles and
custom port maps are unsupported. The script neither starts nor removes resources. It checks local
image and daemon architecture, free space on the temporary and Docker filesystems (default floor
2 GiB each, set `--min-free-gib` for the workload), directory visibility and existing container
identity, status and bindings. Visibility is not proof of a successful bind: confirm the actual
mount in Core. Recent logs from the exact experiment are classified locally and never printed.

Exit 1 means stop and inspect, not a failed agent task. A timeout alone is not evidence of a crash.
An architecture mismatch is reported separately; it is not proof of a cause. Exit 0 only verifies
the observed preconditions, not release readiness. Confirm Core reset, login and a failing no-action
negative control separately. Never skip the Nextcloud Office check. Do not retry completed cells;
resume missing cells only with matching build, image, task data, environment and model pins.

Observed on arm64 Colima with amd64 images (Core `42f4a07`, [Neon run](https://github.com/junyeong-nero/kitsune-benchmark/pull/235)):
Firefly `wap-057` crashed under default PHP settings; a read-only PHP override disabling OPcache,
JIT and PCRE JIT allowed reset, login, negative control and both agent grades. Nextcloud `wap-171`
served HTTP with the override but bundled Office failed (`no_glibc` / executable format error).
Both grades remain missing. No working native Nextcloud setup has been validated here.
