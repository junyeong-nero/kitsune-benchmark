# MiniWoB++ — Kitsune `main (1c6b2d0)`, Pi / Neon high

**1 January 2027 · 36/36 full credit on seed 2**, matching `5939c95`'s 36/36 pass rate while reducing
cache-inclusive input by 15.5%, tool calls by 9.6%, and median agent time by 24.0%. This is a separate
Kitsune-only run on `pi 1.12.0` and `Mozilla Firefox 162.0`, not a replacement row inside the 2026-12-24
six-arm matrix. Never pool MiniWoB++ scores with WebArena-Pro.
[Per-attempt CSV](2027-01-01-miniwob-kitsune-main-1c6b2d0-neon-high.csv) · [Run instructions](../pilots.md)

## Summary and historical comparison (36 tasks, seed 2, Pi / Neon high)

| Tool (build / pin) | Run cohort | Pass | Basic /6 | Visual /10 | Precision /10 | Dynamic /10 | Calls (mean) | Tool errors | Cache-incl. input | Uncached input | Output | Input vs `1c6b2d0` | Median agent s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Kitsune `main (1c6b2d0)`** | **2027-01-01 solo (`pi 1.12.0`)** | **36/36** | **6** | **10** | **10** | **10** | **132 (3.67)** | **1 (0.8%)** | **598,078** | **411,692** | **49,745** | **1.00×** | **26.82** |
| Kitsune `5939c95` | [2026-12-24 solo](2026-12-24-miniwob-kitsune-5939c95-neon-high.md) (`pi 1.10.0`) | 36/36 | 6 | 10 | 10 | 10 | 146 (4.06) | 1 (0.7%) | 707,617 | 447,182 | 53,330 | 1.18× | 35.30 |
| EgoLite | [2026-12-24 six-arm](2026-12-24-miniwob-six-arm-neon-high.md) (`pi 1.10.0`) | 35/36 | 6 | 10 | 10 | 9 | 170 (4.72) | 10 (5.9%) | 1,930,307 | 714,717 | 84,178 | 3.23× | 41.37 |
| Aside | [2026-12-24 six-arm](2026-12-24-miniwob-six-arm-neon-high.md) (`pi 1.10.0`) | 34/36 | 6 | 10 | 9 | 9 | 154 (4.28) | 3 (1.9%) | 901,199 | 526,068 | 48,573 | 1.51× | 32.92 |
| Kitsune `v0.9.3 (4355008)` | [2026-12-24 six-arm](2026-12-24-miniwob-six-arm-neon-high.md) (`pi 1.10.0`) | 33/36 | 6 | 10 | 8 | 9 | 146 (4.06) | 5 (3.4%) | 731,603 | 453,103 | 57,624 | 1.22× | 29.33 |
| Chrome DevTools MCP | [2026-12-24 six-arm](2026-12-24-miniwob-six-arm-neon-high.md) (`pi 1.10.0`) | 33/36 | 6 | 10 | 8 | 9 | 227 (6.31) | 1 (0.4%) | 2,401,538 | 800,424 | 48,730 | 4.02× | 31.84 |
| Playwright MCP | [2026-12-24 six-arm](2026-12-24-miniwob-six-arm-neon-high.md) (`pi 1.10.0`) | 33/36 | 6 | 10 | 8 | 9 | 292 (8.11) | 13 (4.5%) | 2,402,635 | 841,426 | 78,954 | 4.02× | 47.03 |
| `mozilla/firefox-mcp` | [2026-12-24 six-arm](2026-12-24-miniwob-six-arm-neon-high.md) (`pi 1.10.0`) | 27/36 | 5 | 9 | 4 | 9 | 413 (11.47) | 1 (0.2%) | 3,263,840 | 1,010,624 | 76,687 | 5.46× | 44.55 |

- **Usage accounting:** Cache-inclusive input is `input + cacheWrite + cacheRead` (provider token receipts, not billed
  dollar cost). Uncached input subtracts `cached_input` (`186,386` for `1c6b2d0`). All 36 attempts produced complete
  `result` usage receipts (0 timeouts, 0 errors, 0 exclusions).
- **Returned image blocks:** 45 across 36 attempts (vs 46 on `5939c95` and 48 on `v0.9.3 (4355008)`).
- **Total agent time:** `1,027.8 s` (mean `28.55 s`, median `26.82 s`), vs `1,284.6 s` on `5939c95` and `1,244.9 s`
  on `v0.9.3 (4355008)`.
- **Policy compliance:** **0/36** flagged (`policy_review_required: false` on every attempt).
- **Tool error:** 1/132 calls (`0.76%`) — an `ambiguous_target` guard on `click-collapsible-2` (5 matching elements,
  no click dispatched); the agent switched to an explicit element ref and passed.
- **Historical comparison caveat:** One seed and one repeat per build on different dates and Pi versions (`1.12.0` vs
  `1.10.0`) do not isolate a single change as the sole cause of token or timing differences.

## Provenance and environment

- **Tasks and order:** All 36 MiniWoB++ tasks (`--all-tasks`, `framework/miniwob.py`: 6 basic + 10 visual + 10
  precision + 10 dynamic), 1 repeat per task, seed `2`, episode budget `120 s` (Pi wall clock `180 s`), serial
  execution, fail-fast on infrastructure or non-timeout agent errors.
- **Upstream MiniWoB++ checkout:** `Farama-Foundation/miniwob-plusplus@b128d8472480aa7df5152d87d3b4f0d5995eaa7d`
  (clean detached checkout).
- **Kitsune build:** `main (1c6b2d0)` — full SHA `1c6b2d09768c097ebe7d04f5a06fe721c5ce8e58`,
  `git describe`: `v0.9.3-52-g1c6b2d0`, tags at HEAD: none, package version `0.9.3`, clean (`git status --porcelain`
  empty). All 36 cells verified `ready 1c6b2d0`. Note: commits after `acce0d7` (`perf/compact-receipts`) through
  `1c6b2d0` touch tests, diagnostic scripts, docs and the landing page only; no runtime product code changed between
  `acce0d7` and `1c6b2d0`.
- **Agent and browser:** Pi `1.12.0` on `google/antigravity-gemini-4-neon:high`; isolated headless
  `Mozilla Firefox 162.0` with a private `KITSUNE_HOME`, token and ports per attempt.
- **Benchmark revision:** `2eb0412eb145c2c2d787571f51a39bd5b21b2798` (`feat/paired-36-task-benchmark`, clean).
- **Host RAM telemetry (macOS, Colima stopped, 1.5 s sampling):** pre-launch baseline `944,570,368 B` (~945 MB), peak
  aggregate `2,585,329,664 B` (~2.59 GB), incremental peak `1,640,759,296 B` (~1.64 GB), 733 samples, max gap
  `1.63 s`, `valid: true`, 0 ceiling breaches.
- **Grading:** Native MiniWoB++ terminal reward beacon (`raw_reward == 1` before episode expiry). No page JS
  execution allowed.
- **Private artifact ID:** `runs/20270101-174159-miniwob-36-main-1c6b2d0-seed2` (plus `-ram.json`).

### Reproduction

```sh
export BENCH_KITSUNE_CHECKOUT=/path/to/clean-kitsune-1c6b2d0
python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon:high \
  --execute --out runs/miniwob-36-1c6b2d0-seed2 miniwob --all-tasks --seed 2
python3 summary.py runs/miniwob-36-1c6b2d0-seed2/results.jsonl \
  --csv docs/results/2027-01-01-miniwob-kitsune-main-1c6b2d0-neon-high.csv --exclude-flagged
```
