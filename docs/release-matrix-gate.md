# Offline paired release matrix gate (#233)

```sh
python3 scripts/release_gate.py runs/rc2-wap-12d099d --plan plan-neon.json --format json --fail-on-timeout
```

No browser, provider or Docker access. Default manifest: `plan.json` under the run directory. Use an
explicit, frozen model-subset manifest only for an approved scope change. Other model directories declared
in the original manifest are then out of scope. No model work is resumed by this script.

The input is the paired Pi/Kitsune WAP launcher layout, not a flat competitive results export:

- Root manifest: two clean `builds` (full head, revision, tags and porcelain), matching `python` pins,
  `benchmark`, `core`, `pi`, `firefox`, `images`, `models`, ordered `plan`. The manifest defines coverage;
  independently verify its task set and SHA pins against the approved release plan before using the gate.
- Each `model_label/variant/task/` has `plan.json`, `results.jsonl` and `task.jsonl` (replace `task` with
  the task ID). Explicit positive integer repeats use an additional `rN/` directory. `<site>-image.json`
  confirms the image receipt. `<site>-infra.json` may identify blocked tasks. `interrupted-*` archives
  count as superseded attempts only after a terminal result, not extra grades.
- Checks include duplicate keys, unexpected rows, build and readiness pins, model and thinking level,
  transcript completion, tool execution starts vs ends, and automated policy flags. A flagged cell excludes
  both sides. Terminal coverage includes agent timeouts; they never count as passes. Use `--fail-on-timeout`
  to require a grade for every cell. Clean pairs and their passes are pooled across the selected plan.

Exit 0 means the selected coverage and integrity checks passed, **not** release approval or successful
performance. Exit 1 indicates a blocked gate. Exit 2 indicates invalid evidence or output errors.
`--out FILE` creates a new report without overwriting an existing one. Keep manifests trusted and local;
only review aggregate output for publication, never upload raw run directories.
