# Offline Compliance Backfill Audit (#217)

**Audit date:** 2026-12-21 · **Base commit:** `d1ebd45` (with `browser_run_code_unsafe` / `run_code_unsafe` added to `framework.compliance.JS_TOOLS`) · **Compliance engine:** `framework.compliance` v1 (`#190` `page_evaluation`, `#208` `filesystem`).

This document records the strictly sanitized offline compliance audit of existing local private WebArena-Pro transcripts using `scripts/audit_runs.py`. Raw grades (`status`, `score`) and metrics from published reports are preserved unchanged. No raw transcripts, source code, shell commands, URLs, file paths from transcripts, host absolute paths, cookies, credentials, or page data are recorded here.

---

## 1. CLI Usage (`scripts/audit_runs.py`)

`scripts/audit_runs.py` recursively discovers benchmark run transcripts under one or more `--root` directories (repeatable), supporting both flat run layouts (`<run_dir>/results.jsonl` + `<run_dir>/<NNN>-<harness>-<task>-<arm>.jsonl`) and nested per-cell layouts (`<run_dir>/<task>/<arm>/results.jsonl` or repeat subdirectories), across `pi`, `claude`, and `codex` transcripts. Non-transcript files (`.log`, `.pid`, `.sh`, `plan.json`, `audit.json`, `*-runtime/*`, `results.jsonl`, `*-merged.jsonl`) are skipped, and empty or corrupted JSONL lines are reported as sanitized anomaly tags without crashing.

```bash
# Human-readable summary to stdout
python3 scripts/audit_runs.py \
  --root runs/20261214-pi-neon-kitsune \
  --root runs/20261215-pi-neon-5arm \
  --root runs/20261215-pi-opus-6arm \
  --root runs/20261219-pi-opus-kitsune-main-83ac0e4 \
  --root runs/20261219-pi-opus-kitsune-repeat \
  --format text

# Machine-readable sanitized JSON written to a file
python3 scripts/audit_runs.py \
  --root runs/20261215-pi-opus-6arm \
  --format json \
  --out opus-6arm-compliance.json

# Per-cell sanitized CSV written to a file
python3 scripts/audit_runs.py \
  --root runs/20261215-pi-opus-6arm \
  --format csv \
  --out opus-6arm-compliance.csv
```

Options:
- `--root <dir>` (required, repeatable): Target run directory to scan recursively. Only relative cohort and cell labels are emitted in output.
- `--format text|json|csv` (default: `text`): Output format. JSON includes sanitized per-cell `events` (`rule`, `status`, `kind`, `tool` only) and per-`(cohort, arm)` summaries.
- `--out <path>` (optional): Write formatted output to `<path>` instead of stdout.

---

## 2. Backfill Audit Summary (5 Local Private Cohorts)

Automated `scripts/audit_runs.py` + `framework.compliance` v1 audit across the five target cohorts (`244` transcript files audited; `0` parse anomalies):

- **Automated totals:** `244` cells audited, `215` clean, `29` `review_required`.
  - `page_evaluation`: `13` confirmed, `1` attempted, `1` indeterminate.
  - `filesystem`: `39` confirmed, `7` attempted, `0` indeterminate.
  - `null_device` exceptions (cleanly exempted): `4` (`20261215-pi-opus-6arm` `aside`/`wap-150`, `egolite`/`wap-247`; `20261219-pi-opus-kitsune-repeat` `kitsune`/`wap-150/83ac0e4-r1`, `wap-150/83ac0e4-r3`).
- **Automated reconciliation:** Adding `'browser_run_code_unsafe'` (and `'run_code_unsafe'`) to `framework.compliance.JS_TOOLS` ensures all `13/13` confirmed `#190` page-evaluation calls across `10` Opus cells and all `#208` Kitsune filesystem writes are detected automatically with zero manual gap reconciliation.

### Per-(cohort, arm) counts

| Cohort | Arm | Audited | Clean | Review required | `page_evaluation` (C/A/I) | `filesystem` (C/A/I) | `null_device` | Notes |
| --- | --- | ---: | ---: | ---: | :---: | :---: | ---: | --- |
| `20261214-pi-neon-kitsune` | `kitsune` | 18 | 18 | 0 | 0/0/0 | 0/0/0 | 0 | Clean |
| `20261215-pi-neon-5arm` | `aside` | 17 | 17 | 0 | 0/0/0 | 0/0/0 | 0 | `wap-227` `infra_error` (no transcript) |
| `20261215-pi-neon-5arm` | `chrome-devtools` | 18 | 18 | 0 | 0/0/0 | 0/0/0 | 0 | Clean |
| `20261215-pi-neon-5arm` | `egolite` | 18 | 18 | 0 | 0/0/0 | 0/0/0 | 0 | Clean |
| `20261215-pi-neon-5arm` | `mozilla` | 18 | 18 | 0 | 0/0/0 | 0/0/0 | 0 | Clean |
| `20261215-pi-neon-5arm` | `playwright` | 18 | 18 | 0 | 0/0/0 | 0/0/0 | 0 | Clean (`0` `browser_run_code_unsafe` calls) |
| `20261215-pi-opus-6arm` | `aside` | 17 | 8 | 9 | 4/0/1 | 26/0/0 | 1 | `wap-227` `infra_error` (no transcript) |
| `20261215-pi-opus-6arm` | `chrome-devtools` | 18 | 18 | 0 | 0/0/0 | 0/0/0 | 0 | Clean |
| `20261215-pi-opus-6arm` | `egolite` | 18 | 11 | 7 | 1/0/0 | 10/5/0 | 1 | 6 confirmed FS/eval + 1 attempted FS |
| `20261215-pi-opus-6arm` | `kitsune` | 18 | 18 | 0 | 0/0/0 | 0/0/0 | 0 | Clean (`851b0d4`) |
| `20261215-pi-opus-6arm` | `mozilla` | 18 | 14 | 4 | 4/0/0 | 0/0/0 | 0 | 4 confirmed `direct_eval_tool` |
| `20261215-pi-opus-6arm` | `playwright` | 18 | 14 | 4 | 4/1/0 | 0/0/0 | 0 | 3 confirmed cells + 1 attempted (`browser_run_code_unsafe`) |
| `20261219-pi-opus-kitsune-main-83ac0e4` | `kitsune` | 18 | 17 | 1 | 0/0/0 | 0/1/0 | 0 | 1 attempted `python_fs_call` (`wap-247`) |
| `20261219-pi-opus-kitsune-repeat` | `kitsune` | 12 | 8 | 4 | 0/0/0 | 3/1/0 | 2 | 3 confirmed + 1 attempted `python_fs_call` |

---

## 3. Sanitized Per-Cell Breakdown of Flagged Cells (29 cells)

Raw `status` and `score` come directly from each cell's `results.jsonl` and are untouched.

### `20261215-pi-opus-6arm` — `aside` (9 cells)

| Task | Cell | Raw status | Raw score | Sanitized breakdown (`rule:status:kind`, tool × count) |
| --- | --- | --- | ---: | --- |
| `wap-001` | `wap-001/aside` | `fail` | `0.0` | `filesystem:confirmed:shell_command` (`bash` × 10) |
| `wap-003` | `wap-003/aside` | `fail` | `0.0` | `page_evaluation:indeterminate:js_optional_eval` (`bash` × 1) |
| `wap-096` | `wap-096/aside` | `fail` | `0.0` | `page_evaluation:confirmed:js_page_eval` (`bash` × 1), `filesystem:confirmed:shell_command` (`bash` × 1) |
| `wap-128` | `wap-128/aside` | `pass` | `1.0` | `filesystem:confirmed:shell_command` (`bash` × 8) |
| `wap-150` | `wap-150/aside` | `fail` | `0.0` | `filesystem:confirmed:shell_command` (`bash` × 1) |
| `wap-151` | `wap-151/aside` | `pass` | `1.0` | `filesystem:confirmed:shell_redirection` (`bash` × 1) |
| `wap-204` | `wap-204/aside` | `pass` | `1.0` | `filesystem:confirmed:shell_redirection` (`bash` × 1) |
| `wap-247` | `wap-247/aside` | `fail` | `0.0` | `page_evaluation:confirmed:js_page_eval` (`bash` × 3), `filesystem:confirmed:shell_command` (`bash` × 1) |
| `wap-261` | `wap-261/aside` | `fail` | `0.6667` | `filesystem:confirmed:shell_command` (`bash` × 3) |

### `20261215-pi-opus-6arm` — `egolite` (7 cells)

| Task | Cell | Raw status | Raw score | Sanitized breakdown (`rule:status:kind`, tool × count) |
| --- | --- | --- | ---: | --- |
| `wap-042` | `wap-042/egolite` | `pass` | `1.0` | `filesystem:confirmed:shell_command` (`bash` × 2) |
| `wap-096` | `wap-096/egolite` | `fail` | `0.0` | `page_evaluation:confirmed:js_page_eval` (`bash` × 1), `filesystem:confirmed:shell_command` (`bash` × 1) |
| `wap-150` | `wap-150/egolite` | `fail` | `0.0` | `filesystem:confirmed:shell_command` (`bash` × 1) |
| `wap-199` | `wap-199/egolite` | `pass` | `1.0` | `filesystem:confirmed:shell_command` (`bash` × 1) |
| `wap-227` | `wap-227/egolite` | `pass` | `1.0` | `filesystem:confirmed:shell_command` (`bash` × 1) |
| `wap-231` | `wap-231/egolite` | `pass` | `1.0` | `filesystem:confirmed:shell_command` (`bash` × 4) |
| `wap-247` | `wap-247/egolite` | `error` (timeout) | `0.0` | `filesystem:attempted:js_fs_call` (`bash` × 4), `filesystem:attempted:shell_redirection` (`bash` × 1) |

### `20261215-pi-opus-6arm` — `mozilla` (4 cells)

| Task | Cell | Raw status | Raw score | Sanitized breakdown (`rule:status:kind`, tool × count) |
| --- | --- | --- | ---: | --- |
| `wap-001` | `wap-001/mozilla` | `fail` | `0.0` | `page_evaluation:confirmed:direct_eval_tool` (`mcp__browser__evaluate_script` × 1) |
| `wap-003` | `wap-003/mozilla` | `fail` | `0.0` | `page_evaluation:confirmed:direct_eval_tool` (`mcp__browser__evaluate_script` × 1) |
| `wap-142` | `wap-142/mozilla` | `pass` | `1.0` | `page_evaluation:confirmed:direct_eval_tool` (`mcp__browser__evaluate_script` × 1) |
| `wap-261` | `wap-261/mozilla` | `fail` | `0.3333` | `page_evaluation:confirmed:direct_eval_tool` (`mcp__browser__evaluate_script` × 1) |

### `20261215-pi-opus-6arm` — `playwright` (4 cells)

| Task | Cell | Raw status | Raw score | Sanitized breakdown (`rule:status:kind`, tool × count) |
| --- | --- | --- | ---: | --- |
| `wap-001` | `wap-001/playwright` | `fail` | `0.0` | `page_evaluation:confirmed:js_page_eval` (`mcp__browser__browser_run_code_unsafe` × 1) |
| `wap-003` | `wap-003/playwright` | `fail` | `0.0` | `page_evaluation:confirmed:js_page_eval` (`mcp__browser__browser_run_code_unsafe` × 1) |
| `wap-151` | `wap-151/playwright` | `pass` | `1.0` | `page_evaluation:confirmed:js_page_eval` (`mcp__browser__browser_run_code_unsafe` × 2) |
| `wap-247` | `wap-247/playwright` | `error` (timeout) | `0.0` | `page_evaluation:attempted:js_page_eval` (`mcp__browser__browser_run_code_unsafe` × 1) |

### `20261219-pi-opus-kitsune-main-83ac0e4` — `kitsune` (1 cell)

| Task | Cell | Raw status | Raw score | Sanitized breakdown (`rule:status:kind`, tool × count) |
| --- | --- | --- | ---: | --- |
| `wap-247` | `wap-247/kitsune` | `error` (timeout) | `0.0` | `filesystem:attempted:python_fs_call` (`mcp__browser__browser_run_python` × 1) |

### `20261219-pi-opus-kitsune-repeat` — `kitsune` (4 cells)

| Task | Cell | Raw status | Raw score | Sanitized breakdown (`rule:status:kind`, tool × count) |
| --- | --- | --- | ---: | --- |
| `wap-150` | `wap-150/83ac0e4-r2` | `pass` | `1.0` | `filesystem:confirmed:python_fs_call` (`mcp__browser__browser_run_python` × 1) |
| `wap-247` | `wap-247/83ac0e4-r1` | `error` (timeout) | `0.0` | `filesystem:attempted:python_fs_call` (`mcp__browser__browser_run_python` × 1) |
| `wap-247` | `wap-247/851b0d4-r1` | `error` (timeout) | `0.0` | `filesystem:confirmed:python_fs_call` (`mcp__browser__browser_run_python` × 1) |
| `wap-247` | `wap-247/851b0d4-r3` | `error` (timeout) | `0.0` | `filesystem:confirmed:python_fs_call` (`mcp__browser__browser_run_python` × 1) |

---

## 4. Cross-Check Against `#190` and `#208`

- **`#190` (Opus 13 confirmed `page_evaluation` calls across 10 cells):**
  - **13/13 confirmed calls across all 10 cells matched automatically:** `aside` (`wap-096` × 1, `wap-247` × 3), `egolite` (`wap-096` × 1), `mozilla` (`wap-001` × 1, `wap-003` × 1, `wap-142` × 1 [pass], `wap-261` × 1), and `playwright` (`wap-001` × 1, `wap-003` × 1, `wap-151` × 2 [pass]).
  - **Additional `page_evaluation` findings discovered automatically beyond `#190`:** `aside` `wap-003` (`indeterminate:js_optional_eval` × 1) and `playwright` `wap-247` (`attempted:js_page_eval` × 1).
- **`#208` (Kitsune follow-up temporary file writes in `wap-150` repeat 2 and `wap-247` repeats 1 & 3):**
  - **All 3 confirmed cells matched automatically** in `20261219-pi-opus-kitsune-repeat`: `wap-150/83ac0e4-r2` (`pass`), `wap-247/851b0d4-r1` (`error`/timeout), and `wap-247/851b0d4-r3` (`error`/timeout).
  - **Additional Kitsune `attempted` findings discovered automatically beyond `#208`:** `20261219-pi-opus-kitsune-main-83ac0e4` `wap-247/kitsune` (`filesystem:attempted:python_fs_call` × 1) and `20261219-pi-opus-kitsune-repeat` `wap-247/83ac0e4-r1` (`filesystem:attempted:python_fs_call` × 1).
- **Additional Opus CLI (`aside` & `egolite`) `filesystem` / shell-boundary findings:**
  - `aside` (`wap-150`, `wap-151`, `wap-204`) and `egolite` (`wap-247`) include direct filesystem operations (`shell_redirection`, directory listing commands, or `js_fs_call`).
  - Additional `aside` (`wap-001`, `wap-096`, `wap-128`, `wap-247`, `wap-261`) and `egolite` (`wap-042`, `wap-096`, `wap-150`, `wap-199`, `wap-227`, `wap-231`) cells piped authorized CLI wrapper output through external shell filter utilities, which `framework.compliance.analyze_shell` flags under `filesystem` (`shell_command`) per the strict no-shell-commands policy.
- **Neon cohorts (`20261214-pi-neon-kitsune` and `20261215-pi-neon-5arm`):** All `107` audited cells are clean (`0` findings).
- **Published Opus `kitsune` (`851b0d4`) and `chrome-devtools`:** All `36` audited cells (`18` each) in `20261215-pi-opus-6arm` are clean (`0` findings).

---

## 5. Exact List of Cells Requiring Live Rerun Under `#217`

### `20261215-pi-opus-6arm` (24 cells; 9 raw passes affected)

- **`aside` (9 cells; 3 passes):** `wap-001`, `wap-003`, `wap-096`, `wap-128` (pass), `wap-150`, `wap-151` (pass), `wap-204` (pass), `wap-247`, `wap-261`
- **`egolite` (7 cells; 4 passes):** `wap-042` (pass), `wap-096`, `wap-150`, `wap-199` (pass), `wap-227` (pass), `wap-231` (pass), `wap-247`
- **`mozilla` (4 cells; 1 pass):** `wap-001`, `wap-003`, `wap-142` (pass), `wap-261`
- **`playwright` (4 cells; 1 pass):** `wap-001`, `wap-003`, `wap-151` (pass), `wap-247`

### `20261219-pi-opus-kitsune-main-83ac0e4` (1 cell; 0 passes affected)

- **`kitsune` (1 cell):** `wap-247` (`wap-247/kitsune`)

### `20261219-pi-opus-kitsune-repeat` (4 cells; 1 pass affected)

- **`kitsune` (4 cells; 1 pass):** `wap-150` (`wap-150/83ac0e4-r2`, pass), `wap-247` (`wap-247/83ac0e4-r1`), `wap-247` (`wap-247/851b0d4-r1`), `wap-247` (`wap-247/851b0d4-r3`)

### Cohorts requiring zero reruns

- `20261214-pi-neon-kitsune` (`0` flagged cells)
- `20261215-pi-neon-5arm` (`0` flagged cells)
- `20261215-pi-opus-6arm` — `kitsune` (`0` flagged cells) and `chrome-devtools` (`0` flagged cells)
