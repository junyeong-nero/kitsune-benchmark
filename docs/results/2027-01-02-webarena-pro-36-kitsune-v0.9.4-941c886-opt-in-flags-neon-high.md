# WebArena-Pro (36 tasks) — Kitsune `v0.9.4 (941c886)` opt-in flags (`COMPACT_OPERATIONS`, `OMIT_UNCHANGED_PREVIEWS`), Pi / Neon high

**2 January 2027 · Evaluated both `v0.9.4` opt-in server flags across the full 36-task, 18-site manifest** on
Pi `1.12.0` (`google/antigravity-gemini-4-neon:high`) and a GitHub Codespace (`x86_64`) site host:
- **`KITSUNE_COMPACT_OPERATIONS=1` (`1, 0`):** **22/36 passed (61.1%)**, 13 graded failures (sole pass→fail delta vs
  `1c6b2d0` was `wap-171`, caused by a UTC/KST midnight date mismatch rather than a Kitsune regression), 1 timeout
  (`wap-045`), 0 policy flags.
- **`KITSUNE_COMPACT_OPERATIONS=1` + `KITSUNE_OMIT_UNCHANGED_PREVIEWS=1` (`1, 1`):** **23/36 passed (63.9%)**
  (identical pass/fail/timeout set to `1c6b2d0` default, including `wap-171` pass once UTC and KST dates aligned),
  12 graded failures, 1 timeout (`wap-045`), 0 policy flags.

[`COMPACT=1` CSV](2027-01-02-webarena-pro-36-kitsune-v0.9.4-941c886-compact-neon-high.csv) ·
[`COMPACT=1 + OMIT=1` CSV](2027-01-02-webarena-pro-36-kitsune-v0.9.4-941c886-compact-omit-neon-high.csv) ·
[Baseline `1c6b2d0` report](2027-01-01-webarena-pro-36-kitsune-main-1c6b2d0-neon-high.md) ·
[Running guide](../running.md)

## Three-way comparison (`main 1c6b2d0` default vs `v0.9.4 941c886` opt-in flags)

Between `1c6b2d0` and `v0.9.4 (941c886)`, only release version metadata changed (`45b3b9a`), so all three cohorts run
identical Kitsune runtime code on the same Pi `1.12.0`, `Mozilla Firefox 162.0`, Codespace host, and 36-task manifest.

| Build & server flags | Subset | Passed | TO | Policy flags | Calls (mean) | Tool errors | Cache-incl. input (mean) | Uncached input (mean) | Output | Median agent s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `main (1c6b2d0)` default (`0, 0`) | All 36 (incl. 1 TO) | **23/36 (63.9%)** | 1 | 0 | **789 (21.92)** | **46 (5.8%)** | **15,985,901 (444.1k)** | **2,267,539 (63.0k)** | 313,513 | 170.6 |
| `v0.9.4 (941c886)` `COMPACT=1` (`1, 0`) | All 36 (incl. 1 TO) | 22/36 (61.1%)* | 1 | 0 | 807 (22.42) | 57 (7.1%) | 16,027,412 (445.2k) | 2,293,083 (63.7k) | 328,763 | 173.0 |
| `v0.9.4 (941c886)` `COMPACT=1, OMIT=1` (`1, 1`) | All 36 (incl. 1 TO) | **23/36 (63.9%)** | 1 | 0 | 820 (22.78) | 52 (6.3%) | 18,497,590 (513.8k) | 2,357,117 (65.5k) | **301,755** | **152.4** |
| `main (1c6b2d0)` default (`0, 0`) | Complete 35 (no TO) | **23/35 (65.7%)** | 0 | 0 | **744 (21.26)** | **44 (5.9%)** | **14,585,003 (416.7k)** | **2,145,792 (61.3k)** | 293,740 | 169.7 |
| `v0.9.4 (941c886)` `COMPACT=1` (`1, 0`) | Complete 35 (no TO) | 22/35 (62.9%)* | 0 | 0 | 766 (21.89) | 54 (7.0%) | 14,833,338 (423.8k) | 2,160,055 (61.7k) | 309,467 | **135.5** |
| `v0.9.4 (941c886)` `COMPACT=1, OMIT=1` (`1, 1`) | Complete 35 (no TO) | **23/35 (65.7%)** | 0 | 0 | 763 (21.80) | 46 (6.0%) | 15,733,607 (449.5k) | 2,195,776 (62.7k) | **285,423** | 150.9 |
| `main (1c6b2d0)` default (`0, 0`) | Orig 18 non-PHP | **10/18 (55.6%)** | 0 | 0 | 396 (22.00) | 27 (6.8%) | 8,485,177 (471.4k) | 1,154,901 (64.2k) | 155,402 | 173.0 |
| `v0.9.4 (941c886)` `COMPACT=1` (`1, 0`) | Orig 18 non-PHP | **10/18 (55.6%)** | 0 | 0 | 378 (21.00) | 30 (7.9%) | **7,264,569 (403.6k)** | 1,081,832 (60.1k) | 153,146 | 173.0 |
| `v0.9.4 (941c886)` `COMPACT=1, OMIT=1` (`1, 1`) | Orig 18 non-PHP | **10/18 (55.6%)** | 0 | 0 | **373 (20.72)** | **23 (6.2%)** | 7,491,888 (416.2k) | **1,068,310 (59.4k)** | **143,310** | **152.4** |
| `main (1c6b2d0)` default (`0, 0`) | Added 16 | **11/16 (68.8%)** | 1 | 0 | **360 (22.50)** | **17 (4.7%)** | **7,106,275 (444.1k)** | **1,024,965 (64.1k)** | **148,291** | **149.2** |
| `v0.9.4 (941c886)` `COMPACT=1` (`1, 0`) | Added 16 | **11/16 (68.8%)** | 1 | 0 | 394 (24.62) | 26 (6.6%) | 8,157,545 (509.8k) | 1,113,139 (69.6k) | 155,151 | 182.9 |
| `v0.9.4 (941c886)` `COMPACT=1, OMIT=1` (`1, 1`) | Added 16 | **11/16 (68.8%)** | 1 | 0 | 412 (25.75) | 27 (6.6%) | 10,443,774 (652.7k) | 1,174,879 (73.4k) | 148,798 | 168.6 |

*\*The single pass→fail delta in `COMPACT=1` (`wap-171`, Nextcloud) was a UTC/KST midnight timezone artifact, not a tool regression (details below).*

- **Usage accounting:** Cache-inclusive input sums `input + cacheWrite + cacheRead` (provider token counters, not
  billed dollar cost). Uncached input subtracts `cached_input` (`13,734,329` for `COMPACT=1`; `16,140,473` for
  `COMPACT=1, OMIT=1`). The single timeout cell (`wap-045`, `partial_stream`) accounts for `1,194,074` cache-inclusive
  input (`133,028` uncached) in `COMPACT=1` and `2,763,983` (`161,341` uncached) in `COMPACT=1, OMIT=1` (vs
  `1,400,898` in `1c6b2d0`), which explains most of the All-36 input increase in `COMPACT=1, OMIT=1`.
- **17 common tasks (reference vs 2026-12-21 six-arm cohort):** `1c6b2d0` (`8,380k`) → `COMPACT=1` (**`7,203k`**,
  `−14.0%`) → `COMPACT=1, OMIT=1` (**`7,311k`**, `−12.7%`).
- **Policy compliance:** **0/36** flagged in both runs (`policy_review_required: false`).

## Pass/fail stability and `wap-171` timezone diagnosis

- **Zero product pass/fail flips across 108 WAP cells:** Every task except `wap-171` in `COMPACT=1` had the exact
  same pass/fail/timeout outcome across all three runs (`0,0`, `1,0`, `1,1`).
- **`wap-171` (`nextcloud`) in `COMPACT=1`:** Session started at `2027-01-01T16:16:03Z` (Codespace UTC date
  `01/01/2027`, macOS agent host KST date `02/01/2027 01:16`). The agent passed 3/4 rubric nodes (`score: 0.75`) and
  failed only `body_date_equals_task_start` (`got date values=['02/01/2027'], expected execution date '01/01/2027'`).
  In the subsequent `COMPACT=1, OMIT=1` run (after UTC crossed into `2027-01-02`, matching KST), `wap-171` passed
  (`score: 1.0`).
- **Tool errors (all recoverable script/selector errors, zero bridge crashes):**
  - `COMPACT=1` (57/807, 7.1%): `script_error` (13), `ambiguous_target` (12), `not_found` (12), `timeout` (8),
    `stale_ref` (6), `unsupported_selector` (2), `not_editable` (2), `script_operation_limit` (2).
  - `COMPACT=1, OMIT=1` (52/820, 6.3%): `not_found` (19), `ambiguous_target` (8), `script_error` (7), `stale_ref` (6),
    `unsupported_selector` (3), `not_editable` (3), `timeout` (3), `script_operation_failed` (1), `navigating` (1),
    `script_operation_limit` (1).

## Opt-in feature activation and default-setting evaluation

| Configuration | `browser_run_python` calls | `operations.routes` compacted | Direct JSON chars saved | Turn-weighted carry chars saved | Preview images returned | `preview_unchanged` omissions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `COMPACT=1` (`1, 0`) | 807 | **449 (55.6%)** | 37,946 | **522,959** (~130k tok) | 65 (1 consecutive identical on `wap-193`) | n/a |
| `COMPACT=1, OMIT=1` (`1, 1`) | 819 | **486 (59.3%)** | 39,624 | **602,368** (~150k tok) | 52 | **0 (0.0%)** |

Combined with the paired [MiniWoB++ 36-task evaluation](2027-01-02-miniwob-kitsune-v0.9.4-941c886-opt-in-flags-neon-high.md)
(144 new cells total across WAP + MiniWoB++):

1. **`KITSUNE_COMPACT_OPERATIONS` — candidate to change default from `0` to `1` (with `=0` escape hatch, in a minor release such as `0.10.0`):**
   - **High activation:** Triggered on **1,096 / 1,901 (57.7%)** of all `browser_run_python` calls across the four
     opt-in runs.
   - **Deterministic wire savings:** Trimmed **523k–602k** turn-weighted JSON characters (~130k–150k cache-inclusive
     tokens, ~0.8% of total WAP input) per 36-task WAP run, with zero regressions or LLM parsing confusion across
     144 cells.
   - **Caveat:** Single-repeat (`n=1`) trajectory variance on WAP (±600k–1,400k tokens on individual long tasks like
     `wap-045`, `wap-059`, `wap-100`) is much larger than the ~0.8% wire savings, so aggregate `n=1` totals reflect
     exploration variance more than this flag alone. Changing the default is a minor wire-format change for
     programmatic clients that assume `operations` is always a list (though `operations` already returns a dict summary
     above 10 operations).
2. **`KITSUNE_OMIT_UNCHANGED_PREVIEWS` — keep default `0` (opt-in) for now:**
   - **Near-zero trigger rate on code-first workloads:** Triggered **0 times** across 94 live preview images (52 WAP +
     42 MiniWoB++) when enabled, and retrospective hashing of the `COMPACT=1` runs found only **1** consecutive
     identical image out of 115 (`wap-193`, **0.48%** across 209 total preview images).
   - **Insufficient evidence for default-on safety:** Because Kitsune's code-first agents call
     `tab.screenshot(preview=True)` deliberately after actions rather than in static screenshot loops, default-on
     yields negligible real-world token savings while leaving recovery behavior after an actual `preview_unchanged`
     omission untested on live benchmarks. Keep `KITSUNE_OMIT_UNCHANGED_PREVIEWS=0` as the safe default and reserve
     `=1` (or per-call `omit_unchanged=True`) for polling-heavy workflows.

## Provenance and environment

- **Tasks and order:** All 36 tasks from `testset/webarena-pro.json` (18 sites; 28 test, 8 dev), 1 repeat per task per
  configuration, serial execution, 600 s per-attempt timeout, fail-fast on infrastructure or non-timeout agent errors.
- **Site host:** GitHub Codespace `wap-site-host-9xjjq4g9w55c97g` (`x86_64`, 4 cores, 16 GB RAM, 32 GB root + 90 GB
  loop-mounted `/tmp/ctrd.img` on `/var/lib/containerd`), `McGill-NLP/webarena-pro@42f4a076`, all 18 sites ready and
  container internet egress blocked (`DOCKER-USER` rules verified) before each run; ports forwarded over SSH (`-L`).
  Codespace stopped immediately after each run.
- **Kitsune build:** `v0.9.4 (941c886)` — full SHA `941c886cfd5f15dc4c5dacdb1f74c37568dc8055`, `git describe`:
  `v0.9.4`, tags at HEAD: `v0.9.4`, package version `0.9.4`, clean (`git status --porcelain` empty). All 72 cells
  verified `ready 941c886`.
- **Agent and browser:** Pi `1.12.0` on `google/antigravity-gemini-4-neon:high`; isolated headless
  `Mozilla Firefox 162.0` with a private `KITSUNE_HOME`, token and ports per attempt.
- **Benchmark revision:** `ef0057553b9bf6c1fbc25449d7efccb439bac61b` plus local opt-in Kitsune server env forwarding
  in `benchmark.py` (`KITSUNE_COMPACT_OPERATIONS`, `KITSUNE_OMIT_UNCHANGED_PREVIEWS`).
- **Host RAM telemetry (macOS agent host, Colima stopped, 1.0 s deadline-paced sampling, 8 GB ceiling, 0 breaches):**
  - `COMPACT=1`: baseline `812,007,424 B` (~0.81 GB), peak `2,843,426,816 B` (~2.84 GB), increase `2,031,419,392 B`
    (~2.03 GB), 9,029 samples, max gap `1.60 s`, `valid: true`.
  - `COMPACT=1, OMIT=1`: baseline `1,100,840,960 B` (~1.10 GB), peak `2,865,496,064 B` (~2.87 GB), increase
    `1,764,655,104 B` (~1.76 GB), 8,318 samples, max gap `1.52 s`, `valid: true`.
- **Private artifact IDs:**
  - `runs/20270101-wap-36-v0.9.4-941c886-compact-codespace` (plus `-meta.json`, `-ram.json`)
  - `runs/20270102-wap-36-v0.9.4-941c886-compact-omit-codespace` (plus `-meta.json`, `-ram.json`)

### Reproduction

```sh
# On the Codespace site host: scripts/site_host.sh
# On the macOS agent host:
export CS=wap-site-host-9xjjq4g9w55c97g
scripts/forward_sites.sh
export BENCH_WAP_SSH="gh codespace ssh -c $CS --" BENCH_WAP_SCRIPT=/tmp/wap_core.py
export BENCH_WAP_CORE=/home/codespace/webarena-pro/webarena-pro-core
export BENCH_KITSUNE_CHECKOUT=/path/to/clean-kitsune-v0.9.4

# COMPACT_OPERATIONS=1 only:
KITSUNE_COMPACT_OPERATIONS=1 \
  python3 benchmark.py --execute --arm kitsune --model google/antigravity-gemini-4-neon:high \
  --out runs/wap-36-v0.9.4-compact

# COMPACT_OPERATIONS=1 + OMIT_UNCHANGED_PREVIEWS=1:
KITSUNE_COMPACT_OPERATIONS=1 KITSUNE_OMIT_UNCHANGED_PREVIEWS=1 \
  python3 benchmark.py --execute --arm kitsune --model google/antigravity-gemini-4-neon:high \
  --out runs/wap-36-v0.9.4-compact-omit
```
