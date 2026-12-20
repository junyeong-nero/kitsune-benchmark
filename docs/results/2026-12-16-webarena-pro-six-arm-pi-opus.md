# WebArena-Pro: Six arms on Pi (`claude-opus-5-5`), 18 tasks on 16 sites

**16 December 2026 · 108 attempts in one run (2026-12-15 21:23 to 2026-12-16 02:46 KST) · 18 tasks on 16 sites
(`wap-057` and `wap-171` excluded on arm64 host) · one repeat per cell.** The
[2026-12-15 Neon matrix](2026-12-15-webarena-pro-six-arm-pi-neon.md) again, with the same tool pins, on
`claude-pro-max-native/claude-opus-5-5` (`pi 1.10.0`, Pi default thinking `medium`): **Kitsune 0.9.1** (`851b0d4`),
**Chrome DevTools MCP** (`1.16.0`), **Playwright MCP** (`0.0.87`), **`mozilla/firefox-mcp`** (`0.11.2`, `cd3bc80`),
**Aside** (`2.26.1213.1715`) and **EgoLite** (`0.6.4.33`). The question was whether Neon's pattern holds on another
model.

[![WebArena-Pro, 18 tasks on 16 sites, Pi + claude-opus-5-5. MCP servers: Kitsune 10/18, 222k input and 14.8 calls per attempt; Chrome DevTools 10/18, 975k, 42.7; Playwright MCP 10/18, 952k, 37.1; mozilla/firefox-mcp 9/18, 3,417k, 114.6. Agentic browsers: Aside 8/17, 234k, 12.8; EgoLite 9/18, 325k, 14.2.](../assets/2026-12-16-webarena-pro-grouped.svg)](../assets/2026-12-16-webarena-pro-grouped.svg)

**Outcome.**

- **The cache-inclusive input split held (execution modes differed; [#191](https://github.com/junyeong-nero/kitsune-benchmark/issues/191)).**
  - Code-execution arms used **222k–325k** cache-inclusive input (`input + cacheWrite + cacheRead`, not billed cost) and
    **12.8–14.8 calls** per attempt (Kitsune 222k, Aside 234k, EgoLite 325k).
  - Single-action MCP servers (**Chrome DevTools MCP** and **`mozilla/firefox-mcp`**) used **975k–3,417k**
    cache-inclusive input and **42.7–114.6 calls** per attempt.
  - **Playwright MCP** ran in **mixed execution** on Opus (**952k** cache-inclusive input, **37.1 calls** per attempt):
    it requested `browser_run_code_unsafe` **92 times across 8 of 18 attempts** (out of 668 total calls), including
    loops and multi-action batches (e.g. `wap-042`, `wap-150`, `wap-151`, `wap-204`), compared with **0** calls on
    Neon. Because `browser_run_code_unsafe` executes multi-step Playwright JS, Playwright MCP on Opus is not a
    single-action server and tool calls are not equivalent units of work across arms or models. A strictly
    single-action Playwright MCP cohort should be run as a distinct configuration (e.g. with code execution disabled).
    Running Playwright code is not itself proof of page evaluation; policy compliance is tracked separately under
    [#190](https://github.com/junyeong-nero/kitsune-benchmark/issues/190) (see also `junyeong-nero/kitsune#772` for
    Kitsune-repo assets).
  - On the 17 tasks every arm ran, Kitsune used **3,933k** cache-inclusive input; Aside **1.01×**, EgoLite **1.45×**,
    Playwright MCP **4.17×**, Chrome DevTools MCP **4.34×**, `mozilla/firefox-mcp` **15.32×** (Neon: 1.32× / 2.54× /
    6.81× / 6.53× / 6.85×). These ratios reflect provider cache-inclusive input token counters, not billed dollar cost.
- **Pass rate converged further.** Kitsune, Chrome DevTools MCP and Playwright MCP passed **10/18**, EgoLite and
  `mozilla/firefox-mcp` **9/18**, Aside **8/17**. 16 of 18 tasks passed or failed on every arm (Neon: 13); only `wap-150`
  and `wap-204` split. Pass rate does not rank the tools on either model.
- **Kitsune was the only arm unchanged on every task:** 10/18, 0 timeouts, the same 10 passes as on Neon, at 222k input
  per attempt (Neon 215k), 14.8 calls (Neon 17.0) and 91.1% cached (Neon 78.0%; uncached input 358k vs 848k).
- **`wap-204` (Penpot canvas) stopped separating tools.** On Neon only Kitsune and Playwright MCP passed it; on Opus
  five arms passed and `mozilla/firefox-mcp` timed out at 0.67 (370 calls, 11,491k). This is consistent with model or
  execution-strategy differences rather than a fixed tool limitation, though one repeat per cell does not isolate the
  model as the sole cause. `wap-193` (Notion), EgoLite's only exclusive Neon pass, failed on every arm.
- **`mozilla/firefox-mcp` got more passes and much higher cache-inclusive input.** It went from 7/18 (4 timeouts) to
  9/18 (1 timeout), but its calls rose from 62.1 to 114.6 per attempt and its tool errors from 47 to 261 (12.7%). Six
  cells used 3.7M–11.5M cache-inclusive input each (`wap-001`, `003`, `042`, `096`, `151`, `204`).
- **Exclusions are Neon's:** `wap-057` and `wap-171` for all arms (arm64 Rosetta PHP segfault), and `wap-227` for Aside
  (`sign_in` failed twice on the shared `localhost` `session` cookie).

### Policy-compliance audit ([#190](https://github.com/junyeong-nero/kitsune-benchmark/issues/190))

Matching `tool_execution_start` and `tool_execution_end` events by `toolCallId` on the Opus transcripts found at least
**13 successful tool calls containing page evaluation across 10 cells** (note that calling `browser_run_code_unsafe` is
not itself proof of page evaluation):

- **Aside:** 4 calls (`wap-096`, `wap-247`)
- **EgoLite:** 1 call (`wap-096`)
- **Playwright MCP:** 4 calls (`wap-001`, `wap-003`, `wap-151`)
- **`mozilla/firefox-mcp`:** 4 calls (`wap-001`, `wap-003`, `wap-142`, `wap-261`)

Two of these cells passed: **Playwright MCP `wap-151`** (`evaluateAll`, calls 27 and 31) and **`mozilla/firefox-mcp`
`wap-142`** (`evaluate_script`, call 14). This audit does not prove those passes depended on page evaluation. Raw grades
and metrics in the tables below are preserved unchanged; affected cells should be rerun or separated before drawing
policy-compliant rankings.

Public per-attempt metrics: [CSV](2026-12-16-webarena-pro-six-arm-pi-opus.csv). Recompute with
`python3 summary.py docs/results/2026-12-16-webarena-pro-six-arm-pi-opus.csv`.

## Totals

### All graded attempts (18 tasks; Aside 17)

| Arm | Passed | Timeouts | Calls (mean) | Tool errors | Input (mean) | Input / call | Cached / uncached | Output | Median s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Kitsune `0.9.1` (`851b0d4`)** | **10/18** | **0** | 266 (14.8) | 18 (6.8%) | **4,004k (222k)** | **15.1k** | 91.1% / **358k** | 66.7k | 56.5 |
| **Chrome DevTools `1.16.0`** | **10/18** | **0** | 769 (42.7) | 43 (5.6%) | 17,551k (975k) | 22.8k | 94.9% / 887k | 90.3k | 59.8 |
| **Playwright MCP `0.0.87`** | **10/18** | 1 | 668 (37.1)† | 37 (5.5%) | 17,140k (952k)† | 25.7k | 95.2% / 825k | 99.7k | 68.6 |
| **EgoLite `0.6.4.33`** | 9/18 | 1 | 255 (14.2)† | 24 (9.4%) | 5,848k (325k)† | 22.9k | 90.8% / 540k | 84.0k | **53.7** |
| **`mozilla/firefox-mcp` `0.11.2`** | 9/18 | 1 | 2,063 (114.6)† | 261 (12.7%) | 61,510k (3,417k)† | 29.8k | **97.9%** / 1,270k | 180.5k | 156.2 |
| **Aside `2.26.1213`** | 8/17\* | **0** | **218 (12.8)** | 22 (10.1%) | 3,974k (234k) | 18.2k | 90.4% / 383k | **60.7k** | 59.2 |

\*`aside` excludes `wap-227` (`infra_error` at `sign_in`, twice).  
†Includes `partial_stream` usage recorded by Pi up to the 600 s timeout (lower bound). Excluding timed-out cells
(`summary.py` default): Playwright MCP 16,227k / 634 calls across 17 cells (mean 955k / 37.3); EgoLite 5,345k / 234
(314k / 13.8); `mozilla/firefox-mcp` 50,019k / 1,693 (2,942k / 99.6).

### Matched task subsets (vs Kitsune = 1.00×)

| Subset | Kitsune | Aside | EgoLite | Chrome DevTools | Playwright MCP | `mozilla/firefox-mcp` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **17 common tasks** (excl. `wap-227`), input | **3,933k (1.00×)** | 3,974k (1.01×) | 5,717k (1.45×) | 17,060k (4.34×) | 16,386k (4.17×) | 60,236k (15.32×) |
| **17 common tasks**, mean calls | 15.1 | **12.8** | 14.5 | 43.6 | 36.5 | 117.0 |
| **7 tasks every arm passed** (`042,128,142,151,199,231,238`), input | **1,099k (1.00×)** | 1,277k (1.16×) | 1,455k (1.32×) | 7,739k (7.04×) | 2,664k (2.42×) | 19,810k (18.02×) |
| **7 tasks every arm passed**, mean calls | 12.6 | 11.6 | **10.4** | 43.6 | 22.7 | 93.6 |
| **5 tasks every arm passed on both models** (`128,142,199,231,238`), input | **267k (1.00×)** | 429k (1.61×) | 573k (2.15×) | 943k (3.54×) | 1,017k (3.82×) | 1,697k (6.37×) |

Input counts every input token (`input + cacheWrite + cacheRead`); `cached_input` is the cache-read subset. Usage
counts are provider token counters, not billed cost.

## Against the Neon run

| Arm | Passed (Neon → Opus) | Timeouts | Mean calls | Mean input | 17 common tasks, ratio to Kitsune |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kitsune | 10/18 → 10/18 | 0 → 0 | 17.0 → 14.8 | 215k → 222k | 1.00× → 1.00× |
| Aside | 8/17 → 8/17 | 0 → 0 | 13.9 → 12.8 | 294k → 234k | 1.32× → 1.01× |
| EgoLite | 10/18 → 9/18 | 0 → 1 | 17.4 → 14.2 | 547k → 325k | 2.54× → 1.45× |
| Chrome DevTools MCP | 9/18 → 10/18 | 0 → 0 | 33.6 → 42.7 | 1,428k → 975k | 6.53× → 4.34× |
| Playwright MCP | 9/18 → 10/18 | 1 → 1 | 44.1 → 37.1 | 1,460k → 952k | 6.81× → 4.17× |
| `mozilla/firefox-mcp` | 7/18 → 9/18 | 4 → 1 | 62.1 → 114.6 | 1,501k → 3,417k | 6.85× → 15.32× |

- **Same:**
  - Every task that failed on every arm on Neon (`001`, `003`, `079`, `096`, `099`, `247`, `261`) failed on every arm
    again.
  - Every task that passed on every arm (`128`, `142`, `199`, `231`, `238`) passed on every arm again.
  - Kitsune's 10 passes are the same 10.
  - Code-execution arms stay at 1.0×–1.5× Kitsune's cache-inclusive input, while Chrome DevTools MCP (4.34×) and
    `mozilla/firefox-mcp` (15.32×) remain single-action MCP servers; Playwright MCP (4.17×) shifted to mixed execution
    on Opus (92 `browser_run_code_unsafe` calls across 8/18 attempts vs 0 on Neon), so tool calls are not equivalent
    units across arms or models.
- **Changed cells (status or score):**
  - `wap-204`: Aside, EgoLite and Chrome DevTools MCP went F→P; mozilla stayed a timeout (0.50 → 0.67).
  - `wap-042` and `wap-151`: mozilla went T→P.
  - `wap-150`: Aside and EgoLite went P→F; Playwright MCP went T→P.
  - `wap-193`: EgoLite went P→F.
  - `wap-247`: EgoLite and Playwright MCP went F→T.
  - `wap-261`: every arm but mozilla scored 0.67, failing one of three rubric nodes (mozilla 0.33).
- **Cache-inclusive input moved in opposite directions.** Opus cached more of every arm's input (90.4%–97.9% vs
  78.0%–91.1%) and finished cells in under half the median time (Kitsune 56.5 s vs 130.2 s; provider speed is part of
  that). Because cache-read share is high and varies by arm, billed dollar cost ratios can differ from cache-inclusive
  input token ratios.
  - Aside, EgoLite, Chrome DevTools MCP and Playwright MCP used less cache-inclusive input per attempt than on Neon.
  - Kitsune stayed level.
  - `mozilla/firefox-mcp` more than doubled, so its cache-inclusive input ratio to Kitsune rose from 6.9× to 15.3×.

## Per-task results (status · calls / input)

`P` = pass (`1.0`), `F` = fail, `T` = 600 s timeout (`partial_stream` usage), `I` = `infra_error`.

| Task | Site | Kitsune | Aside | EgoLite | Chrome DevTools | Playwright MCP | `mozilla/firefox-mcp` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `wap-001` | `acidwave` | F 22 / 484k | F 19 / 293k | F 22 / 485k | F 100 / 3,210k | F 40 / 975k | F 199 / 9,392k |
| `wap-003` | `acidwave` | F 13 / 113k | F 4 / 34k | F 10 / 162k | F 10 / 221k | F 19 / 250k | F 148 / 3,666k |
| `wap-042` | `erp-next` | **P** 30 / 682k | **P** 21 / 377k | **P** 18 / 424k | **P** 82 / 2,279k | **P** 58 / 1,136k | **P** 199 / 7,551k |
| `wap-079` | `flight-search` | F 9 / 67k | F 12 / 217k | F 12 / 224k | F 44 / 577k | F 28 / 604k | F 69 / 1,207k |
| `wap-096` | `jobportal` | F 9 / 119k | F 11 / 188k | F 13 / 316k | F 39 / 908k | F 78 / 2,858k | F 167 / 5,968k |
| `wap-099` | `mattermost` | F 8 / 45k | F 3 / 28k | F 6 / 106k | F 12 / 204k | F 26 / 328k | F 55 / 639k |
| `wap-128` | `metabase` | **P** 9 / 67k | **P** 10 / 95k | **P** 6 / 103k | **P** 14 / 189k | **P** 13 / 180k | **P** 31 / 348k |
| `wap-142` | `minerva-lite` | **P** 14 / 105k | **P** 7 / 55k | **P** 12 / 220k | **P** 20 / 240k | **P** 23 / 407k | **P** 37 / 394k |
| `wap-150` | `mydrive` | **P** 28 / 456k | F 18 / 253k | F 13 / 363k | **P** 42 / 809k | **P** 115 / 4,455k | **P** 109 / 2,023k |
| `wap-151` | `mydrive` | **P** 18 / 151k | **P** 21 / 471k | **P** 22 / 457k | **P** 157 / 4,517k | **P** 31 / 510k | **P** 298 / 10,561k |
| `wap-193` | `notion` | F 19 / 271k | F 12 / 122k | F 35 / 923k | F 25 / 351k | F 23 / 371k | F 55 / 882k |
| `wap-199` | `password-manager` | **P** 3 / 13k | **P** 3 / 19k | **P** 2 / 32k | **P** 3 / 59k | **P** 3 / 34k | **P** 11 / 75k |
| `wap-204` | `penpot` | **P** 28 / 686k | **P** 23 / 530k | **P** 29 / 635k | **P** 113 / 1,576k | **P** 65 / 1,692k | T 370 / 11,491k |
| `wap-227` | `peppermint` | **P** 10 / 71k | I (`sign_in`) | **P** 9 / 131k | **P** 28 / 491k | **P** 47 / 754k | **P** 74 / 1,274k |
| `wap-231` | `pipedrive` | **P** 7 / 36k | **P** 9 / 164k | **P** 5 / 85k | **P** 8 / 156k | **P** 10 / 120k | **P** 22 / 299k |
| `wap-238` | `thunderbird` | **P** 7 / 44k | **P** 10 / 96k | **P** 8 / 133k | **P** 21 / 299k | **P** 21 / 276k | **P** 57 / 582k |
| `wap-247` | `travelmap` | F 19 / 377k | F 19 / 483k | T 21 / 503k | F 15 / 352k | T 34 / 913k | F 75 / 1,957k |
| `wap-261` | `x-lite` | F 13 / 217k | F 16 / 549k | F 12 / 545k | F 36 / 1,113k | F 34 / 1,277k | F 87 / 3,201k |

*Excluded on arm64 host:* `wap-057` (`firefly`) and `wap-171` (`nextcloud`).

## Conditions and reproduction

- **Agent / harness:**
  - `pi 1.10.0` with `claude-pro-max-native/claude-opus-5-5` (Claude subscription OAuth) and Pi default thinking
    (`medium`).
  - The provider comes from the `pi-claude` extension, loaded with
    `BENCH_PI_EXTENSIONS=$HOME/.pi/agent/git/github.com/AeonDave/pi-claude/src/index.ts`.
  - `anthropic/claude-opus-5-5` was the first choice, but its OAuth refresh token had expired.
  - Isolation, tool exposure and budget are as on Neon: isolated `--agent-dir`; MCP `exposure: "direct"` with
    `autoEnableCodemode: false` for MCP arms; `--no-mcp --tools bash` for `aside` and `egolite`; 600 s per cell.
- **Browser / tool pins:** identical to the [Neon run](2026-12-15-webarena-pro-six-arm-pi-neon.md#conditions-and-reproduction)
  (every Kitsune cell printed `ready 851b0d4`).
- **Site host:**
  - Local Apple Silicon macOS with Colima (Linux arm64 VM, Rosetta for `linux/amd64` images) and WebArena-Pro Core
    `42f4a076`.
  - One site container ran at a time. Arms ran in a fixed order per task: Aside, EgoLite, Playwright MCP, Kitsune,
    mozilla, Chrome DevTools MCP.
  - The `DOCKER-USER` egress block was applied during execution.
- **Reruns** (the failed attempts are kept privately):
  - `wap-079/aside` failed in `prepare` before the egress block was applied, and was rerun after it.
  - `wap-247/egolite` failed once in `sign_in` and was retried; Neon had the same transient failure on this cell.
  - `wap-001/playwright` ended in 1 s with an OAuth refresh failure (`incomplete`, no tool calls) and was rerun.
- **Command (per cell):**
  `BENCH_PI_EXTENSIONS=… python3 benchmark.py --execute --model claude-pro-max-native/claude-opus-5-5 --arm <arm> --task <id> --out runs/20261215-pi-opus-6arm/<id>/<arm>`
- **Private artifact IDs:** `runs/20261215-pi-opus-6arm/` and `runs/20261215-pi-opus-6arm-failed/` (kept local; not
  published).
