# MiniWoB++ — Kitsune `v0.9.4 (941c886)` opt-in flags (`COMPACT_OPERATIONS`, `OMIT_UNCHANGED_PREVIEWS`), Pi / Neon high

**2 January 2027 · 36/36 full credit on seed 2 under both opt-in configurations**, matching the 2027-01-01
`main (1c6b2d0)` default baseline (`36/36`) with 0 timeouts, 0 errors, and 0 policy flags across 72 new attempts.
Between `1c6b2d0` and `v0.9.4 (941c886)`, only release version metadata changed (`45b3b9a`), so these two runs
evaluate Kitsune's two `v0.9.4` opt-in server environment variables (`KITSUNE_COMPACT_OPERATIONS=1` alone, and
`KITSUNE_COMPACT_OPERATIONS=1` + `KITSUNE_OMIT_UNCHANGED_PREVIEWS=1`) under matched Pi `1.12.0` and
`Mozilla Firefox 162.0` pins. Never pool MiniWoB++ scores with WebArena-Pro.
[`COMPACT=1` CSV](2027-01-02-miniwob-kitsune-v0.9.4-941c886-compact-neon-high.csv) ·
[`COMPACT=1 + OMIT=1` CSV](2027-01-02-miniwob-kitsune-v0.9.4-941c886-compact-omit-neon-high.csv) ·
[Run instructions](../pilots.md)

## Three-way comparison (36 tasks, seed 2, Pi 1.12.0 / Neon high)

| Build & server flags | Pass | Basic /6 | Visual /10 | Precision /10 | Dynamic /10 | Calls (mean) | Tool errors | Cache-incl. input | Uncached input | Output | Median agent s | Total agent s | Images |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `main (1c6b2d0)` default (`0, 0`) | **36/36** | **6** | **10** | **10** | **10** | **132 (3.67)** | 1 (0.8%) | **598,078** | **411,692** | **49,745** | 26.82 | 1,027.8 | 45 |
| `v0.9.4 (941c886)` `COMPACT=1` (`1, 0`) | **36/36** | **6** | **10** | **10** | **10** | 139 (3.86) | 1 (0.7%) | 648,095 (+8.4%) | 425,799 (+3.4%) | 50,814 | 27.65 | 1,109.2 | 50 |
| `v0.9.4 (941c886)` `COMPACT=1, OMIT=1` (`1, 1`) | **36/36** | **6** | **10** | **10** | **10** | 136 (3.78) | **0 (0.0%)** | 614,274 (+2.7%) | 423,113 (+2.8%) | 50,514 | **23.79** | **987.3** | **42** |

- **Usage accounting:** Cache-inclusive input is `input + cacheWrite + cacheRead` from provider token receipts (not
  billed dollar cost). Uncached input subtracts `cached_input` (`222,296` for `COMPACT=1`; `191,161` for
  `COMPACT=1, OMIT=1`). All 72 attempts produced complete `result` receipts (0 timeouts, 0 errors, 0 exclusions).
- **Policy compliance:** **0/36** flagged in both runs (`policy_review_required: false` on every attempt).
- **Tool errors:**
  - `COMPACT=1`: 1/139 calls (`0.72%`) — one `script_error` (`KeyError` on `tab.info()` key name on `identify-shape`);
    the agent corrected the property name and passed.
  - `COMPACT=1, OMIT=1`: **0/136 calls (0.0%)**.

## Opt-in feature activation and default evaluation (MiniWoB++)

| Configuration | `browser_run_python` calls | `operations.routes` compacted | Direct JSON chars saved | Turn-weighted carry chars saved | Preview images returned | `preview_unchanged` omissions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `COMPACT=1` (`1, 0`) | 139 | **82 (59.0%)** | 5,728 | 16,336 | 50 (0 consecutive identical) | n/a |
| `COMPACT=1, OMIT=1` (`1, 1`) | 136 | **79 (58.1%)** | 5,311 | 14,813 | 42 | **0 (0.0%)** |

- **`KITSUNE_COMPACT_OPERATIONS=1`:** Fired on **58–59%** of all `browser_run_python` calls with zero errors or
  regressions. On short MiniWoB++ episodes (~3.8 calls/task), direct carry savings (~15–16k JSON chars, ~4k tokens
  across 36 tasks) are smaller than single-repeat (`n=1`) exploration variance (`+2.7%` to `+8.4%` total input across
  the 36 tasks).
- **`KITSUNE_OMIT_UNCHANGED_PREVIEWS=1`:** Triggered **0 times** across 42 returned preview images (and retrospective
  hashing of the `COMPACT=1` run confirmed **0** consecutive identical images out of 50). In Kitsune's code-first
  workflow, visual MiniWoB++ tasks capture screenshots after state-changing actions rather than polling static frames.

## Provenance and environment

- **Tasks and order:** All 36 MiniWoB++ tasks (`--all-tasks`, `framework/miniwob.py`: 6 basic + 10 visual + 10
  precision + 10 dynamic), 1 repeat per task per configuration, seed `2`, episode budget `120 s` (Pi wall clock
  `180 s`), serial execution, fail-fast on infrastructure or non-timeout agent errors.
- **Upstream MiniWoB++ checkout:** `Farama-Foundation/miniwob-plusplus@b128d8472480aa7df5152d87d3b4f0d5995eaa7d`
  (clean detached checkout).
- **Kitsune build:** `v0.9.4 (941c886)` — full SHA `941c886cfd5f15dc4c5dacdb1f74c37568dc8055`, `git describe`:
  `v0.9.4`, tags at HEAD: `v0.9.4`, package version `0.9.4`, clean (`git status --porcelain` empty). All 72 cells
  verified `ready 941c886`.
- **Agent and browser:** Pi `1.12.0` on `google/antigravity-gemini-4-neon:high`; isolated headless
  `Mozilla Firefox 162.0` with a private `KITSUNE_HOME`, token and ports per attempt.
- **Benchmark revision:** `ef0057553b9bf6c1fbc25449d7efccb439bac61b` plus local opt-in Kitsune server env forwarding
  in `benchmark.py` (`KITSUNE_COMPACT_OPERATIONS`, `KITSUNE_OMIT_UNCHANGED_PREVIEWS`).
- **Host RAM telemetry (macOS, Colima stopped, 8 GB ceiling, 0 breaches):**
  - `COMPACT=1` (1.5 s sleep loop): baseline `1,155,022,848 B` (~1.16 GB), peak `2,547,843,072 B` (~2.55 GB),
    increase `1,392,820,224 B` (~1.39 GB), 776 samples, max gap `2.09 s` (`valid: false` due to one 0.09 s gap over
    the 2.0 s calibration threshold; not used for ceiling calibration).
  - `COMPACT=1, OMIT=1` (deadline-paced 1.0 s sampling): baseline `950,845,440 B` (~0.95 GB), peak `2,673,410,048 B`
    (~2.67 GB), increase `1,722,564,608 B` (~1.72 GB), 1,097 samples, max gap `1.41 s`, `valid: true`.
- **Grading:** Native MiniWoB++ terminal reward beacon (`raw_reward == 1` before episode expiry). No page JS
  execution allowed.
- **Private artifact IDs:**
  - `runs/20270101-miniwob-36-v0.9.4-941c886-compact-seed2` (plus `-ram.json`)
  - `runs/20270102-miniwob-36-v0.9.4-941c886-compact-omit-seed2` (plus `-ram.json`)

### Reproduction

```sh
export BENCH_KITSUNE_CHECKOUT=/path/to/clean-kitsune-v0.9.4

# COMPACT_OPERATIONS=1 only:
KITSUNE_COMPACT_OPERATIONS=1 \
  python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon:high \
  --execute --out runs/miniwob-36-v0.9.4-compact-seed2 miniwob --all-tasks --seed 2

# COMPACT_OPERATIONS=1 + OMIT_UNCHANGED_PREVIEWS=1:
KITSUNE_COMPACT_OPERATIONS=1 KITSUNE_OMIT_UNCHANGED_PREVIEWS=1 \
  python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon:high \
  --execute --out runs/miniwob-36-v0.9.4-compact-omit-seed2 miniwob --all-tasks --seed 2
```
