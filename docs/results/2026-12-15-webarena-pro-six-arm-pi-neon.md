# WebArena-Pro: Six arms on Pi (`google/antigravity-gemini-4-neon`), 18 tasks on 16 sites

**15 December 2026 · 108 total attempts across two consecutive days (90 attempts on 2026-12-15 + 18 Kitsune attempts on
2026-12-14) · 18 tasks on 16 sites (`wap-057` and `wap-171` excluded on arm64 host) · one repeat per cell.** Six tools
ran the WebArena-Pro suite on the `pi` harness (`pi 1.10.0`, `google/antigravity-gemini-4-neon`): **Kitsune 0.9.1**
(`851b0d4`), **Chrome DevTools MCP** (`1.16.0`), **Playwright MCP** (`0.0.87`), **`mozilla/firefox-mcp`** (`0.11.2`,
`cd3bc80`), **Aside** (`2.26.1213.1715`), and **EgoLite** (`0.6.4.33`).

[![WebArena-Pro, 18 tasks on 16 sites, Pi + antigravity-gemini-4-neon. MCP servers: Kitsune 10/18, 215k input and 17.0 calls per attempt; Chrome DevTools 9/18, 1,428k, 33.6; Playwright MCP 9/18, 1,460k, 44.1; mozilla/firefox-mcp 7/18, 1,501k, 62.1. Agentic browsers: Aside 8/17, 294k, 13.9; EgoLite 10/18, 547k, 17.4.](../assets/2026-12-15-webarena-pro-grouped.svg)](../assets/2026-12-15-webarena-pro-grouped.svg)

**Outcome.**

- **Pass rate:** **Kitsune (`10/18`)** and **EgoLite (`10/18`)** tied for first with **0 timeouts**, followed by
  **Chrome DevTools MCP (`9/18`, 0 timeouts)**, **Playwright MCP (`9/18`, 1 timeout)**, **Aside (`8/17`, 0 timeouts;
  `wap-227` excluded for sign-in failure)**, and **`mozilla/firefox-mcp` (`7/18`, 4 timeouts)**.
- **Cache-inclusive input tokens:** On the 17 tasks every arm ran (`wap-227` excluded), Kitsune used **3,795k**
  total cache-inclusive input (`input + cacheWrite + cacheRead`, not billed dollar cost; mean **223k**, **12.9k/call**,
  **817k** uncached). Aside used **1.32×**, EgoLite **2.54×**, Chrome DevTools MCP **6.53×**, Playwright MCP **6.81×**,
  and `mozilla/firefox-mcp` **6.85×** (including Pi `partial_stream` usage on timed-out cells; on the 5 tasks every arm
  passed, ratios are **1.00× / 1.17× / 1.87× / 3.28× / 5.11× / 4.31×**).
- **Tool calls & execution modes ([#191](https://github.com/junyeong-nero/kitsune-benchmark/issues/191)):**
  Code-execution arms averaged **13.9–17.4 calls/task** (Aside 13.9, Kitsune 17.0, EgoLite 17.4). The other three MCP
  servers averaged **33.6–62.1 calls/task** (Chrome DevTools 33.6, Playwright 44.1, mozilla 62.1) and acted purely as
  single-action tools in this Neon run: Playwright MCP requested `browser_run_code_unsafe` **0 times** on Neon (in
  contrast to **92 times across 8 of 18 attempts** on the [2026-12-16 Opus run](2026-12-16-webarena-pro-six-arm-pi-opus.md),
  where it behaved as mixed execution; see also `junyeong-nero/kitsune#772` for Kitsune-repo assets). Tool calls are not
  equivalent units of work across code-execution and single-action arms, and a strictly single-action Playwright MCP
  cohort across models should be run as a distinct configuration with code execution disabled. Chrome DevTools MCP had
  the lowest tool-error rate (**1.0%**), but large page snapshots pushed its cache-inclusive input per call to **42.5k**
  vs Kitsune's **12.6k**.
- **Notable task splits:** Only **Kitsune** (26 calls, 465k) and **Playwright MCP** (79 calls, 3,434k) passed
  `wap-204` (Penpot canvas), with Kitsune using **7.4× less cache-inclusive input**. Only **EgoLite** (31 calls,
  1,405k) passed `wap-193` (Notion). With one repeat per cell, single-run splits do not isolate tool capability from
  model or execution-strategy variance.
- **Exclusions:** `wap-057` (`firefly`) and `wap-171` (`nextcloud`) are excluded for all arms because their
  `linux/amd64` PHP runtimes crash with `Segmentation fault (11)` under Colima/Rosetta on Apple Silicon. One Aside cell
  (`wap-227`, Peppermint) failed in `sign_in` (`infra_error`) due to a shared `localhost` HttpOnly `session` cookie.

Repeated on `claude-opus-5-5` with the same pins: [2026-12-16 report](2026-12-16-webarena-pro-six-arm-pi-opus.md).

Public per-attempt metrics: [2026-12-15 five-arm CSV](2026-12-15-webarena-pro-five-arm-pi-neon.csv) and
[2026-12-14 Kitsune CSV](2026-12-14-kitsune-0.9.1-pi-neon.csv) (see also the
[2026-12-14 Kitsune vs Claude report](2026-12-14-kitsune-0.9.1-pi-neon.md)). Recompute with
`python3 summary.py docs/results/<csv>`.

## Totals

### All graded attempts (18 tasks; Aside 17)

| Arm | Passed | Timeouts | Calls (mean) | Tool errors | Input (mean) | Input / call | Cached / uncached | Output | Median s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Kitsune `0.9.1` (`851b0d4`)** | **10/18** | **0** | 306 (17.0) | 22 (7.2%) | **3,865k (215k)** | **12.6k** | 78.0% / **848k** | 88.4k | 130.2 |
| **EgoLite `0.6.4.33`** | **10/18** | **0** | 313 (17.4) | 38 (12.1%) | 9,847k (547k) | 31.5k | 85.2% / 1,454k | 132.3k | 141.4 |
| **Aside `2.26.1213`** | 8/17\* | **0** | **237 (13.9)** | 19 (8.0%) | 4,996k (294k) | 21.1k | 80.2% / 987k | **82.1k** | **114.5** |
| **Chrome DevTools `1.16.0`** | 9/18 | **0** | 604 (33.6) | **6 (1.0%)** | 25,698k (1,428k) | 42.5k | **91.1%** / 2,289k | 90.1k | 155.6 |
| **Playwright MCP `0.0.87`** | 9/18 | 1 | 794 (44.1)† | 13 (1.6%) | 26,282k (1,460k)† | 33.1k | 90.3% / 2,542k | 92.6k | 173.8 |
| **`mozilla/firefox-mcp` `0.11.2`** | 7/18 | 4 | 1,117 (62.1)† | 47 (4.2%) | 27,018k (1,501k)† | 24.2k | 88.7% / 3,043k | 112.4k | 247.0 |

\*`aside` excludes `wap-227` (`infra_error` at `sign_in`).  
†Includes `partial_stream` usage recorded by Pi up to the 600 s timeout (lower bound). Excluding timed-out cells
(`summary.py` default): Playwright MCP is 20,735k input / 658 calls across 17 cells (mean 1,220k / 38.7);
`mozilla/firefox-mcp` is 16,350k input / 710 calls across 14 cells (mean 1,168k / 50.7).

### Matched task subsets (vs Kitsune = 1.00×)

| Subset | Kitsune | Aside | EgoLite | Chrome DevTools | Playwright MCP | `mozilla/firefox-mcp` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **17 common tasks** (excl. `wap-227`), input | **3,795k (1.00×)** | 4,996k (1.32×) | 9,640k (2.54×) | 24,771k (6.53×) | 25,853k (6.81×) | 26,000k (6.85×) |
| **17 common tasks**, mean calls | 17.3 | **13.9** | 17.8 | 34.1 | 45.2 | 62.8 |
| **5 tasks every arm passed** (`128,142,199,231,238`), input | **372k (1.00×)** | 436k (1.17×) | 697k (1.87×) | 1,222k (3.28×) | 1,899k (5.11×) | 1,602k (4.31×) |
| **5 tasks every arm passed**, mean calls | 8.8 | **7.4** | 8.2 | 10.4 | 17.8 | 23.8 |
| **7 tasks all 5 non-mozilla arms passed**, input | **1,012k (1.00×)** | 1,569k (1.55×) | 1,782k (1.76×) | 9,958k (9.84×) | 7,121k (7.04×) | — |

Input counts every input token (`input + cacheWrite + cacheRead`); `cached_input` is the cache-read subset. Usage
counts are provider token counters, not billed cost.

## Per-task results (status · calls / input)

`P` = pass (`1.0`), `F` = fail, `T` = 600 s timeout (`partial_stream` usage), `I` = `infra_error`.

| Task | Site | Kitsune | Aside | EgoLite | Chrome DevTools | Playwright MCP | `mozilla/firefox-mcp` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `wap-001` | `acidwave` | F 25 / 261k | F 15 / 193k | F 24 / 492k | F 23 / 670k | F 29 / 609k | F 40 / 819k |
| `wap-003` | `acidwave` | F 15 / 139k | F 14 / 271k | F 20 / 451k | F 83 / 3,072k | F 58 / 2,096k | T 84 / 2,123k |
| `wap-042` | `erp-next` | **P** 35 / 439k | **P** 31 / 791k | **P** 19 / 524k | **P** 64 / 4,511k | **P** 80 / 1,983k | T 108 / 2,218k |
| `wap-079` | `flight-search` | F 9 / 69k | F 12 / 146k | F 15 / 263k | F 30 / 999k | F 22 / 392k | F 30 / 389k |
| `wap-096` | `jobportal` | F 14 / 236k | F 14 / 263k | F 14 / 430k | F 32 / 1,203k | F 43 / 1,525k | F 77 / 2,828k |
| `wap-099` | `mattermost` | F 15 / 135k | F 3 / 23k | F 9 / 142k | F 10 / 227k | F 26 / 300k | F 39 / 480k |
| `wap-128` | `metabase` | **P** 9 / 52k | **P** 7 / 80k | **P** 8 / 125k | **P** 6 / 89k | **P** 18 / 396k | **P** 19 / 178k |
| `wap-142` | `minerva-lite` | **P** 12 / 83k | **P** 9 / 88k | **P** 13 / 227k | **P** 14 / 288k | **P** 22 / 476k | **P** 31 / 387k |
| `wap-150` | `mydrive` | **P** 33 / 568k | **P** 23 / 296k | **P** 21 / 711k | **P** 46 / 1,454k | T 136 / 5,547k | **P** 165 / 3,009k |
| `wap-151` | `mydrive` | **P** 22 / 201k | **P** 19 / 342k | **P** 20 / 560k | **P** 87 / 4,225k | **P** 83 / 3,239k | T 111 / 3,074k |
| `wap-193` | `notion` | F 16 / 135k | F 10 / 94k | **P** 31 / 1,405k | F 18 / 423k | F 18 / 238k | F 39 / 629k |
| `wap-199` | `password-manager` | **P** 2 / 6k | **P** 2 / 10k | **P** 2 / 23k | **P** 3 / 36k | **P** 3 / 23k | **P** 7 / 51k |
| `wap-204` | `penpot` | **P** 26 / 465k | F 18 / 347k | F 44 / 2,163k | F 56 / 2,324k | **P** 79 / 3,434k | T 104 / 3,252k |
| `wap-227` | `peppermint` | **P** 12 / 69k | I (`sign_in`) | **P** 10 / 208k | **P** 25 / 926k | **P** 25 / 429k | **P** 49 / 1,018k |
| `wap-231` | `pipedrive` | **P** 7 / 52k | **P** 5 / 53k | **P** 6 / 76k | **P** 6 / 113k | **P** 13 / 111k | **P** 21 / 204k |
| `wap-238` | `thunderbird` | **P** 14 / 179k | **P** 14 / 205k | **P** 12 / 246k | **P** 23 / 694k | **P** 33 / 893k | **P** 41 / 782k |
| `wap-247` | `travelmap` | F 23 / 343k | F 18 / 608k | F 27 / 846k | F 53 / 2,699k | F 65 / 2,207k | F 84 / 2,537k |
| `wap-261` | `x-lite` | F 17 / 433k | F 23 / 1,185k | F 18 / 954k | F 25 / 1,742k | F 41 / 2,384k | F 68 / 3,039k |

*Excluded on arm64 host:* `wap-057` (`firefly`) and `wap-171` (`nextcloud`).

## Conditions and reproduction

- **Agent / harness:** `pi 1.10.0`, `google/antigravity-gemini-4-neon`, isolated `--agent-dir`, MCP `exposure: "direct"`,
  `autoEnableCodemode: false` for MCP arms; `--no-mcp --tools bash` for CLI arms (`aside`, `egolite`). Budget: 600 s per
  cell.
- **Browser / tool pins:**
  - `kitsune`: `0.9.1` (`851b0d4`), private bridge + headless Playwright Firefox, run 2026-12-14.
  - `chrome-devtools`: `chrome-devtools-mcp 1.16.0` (37 tools) connected via `--browserUrl` to isolated headless Google
    Chrome `159.0.8154.59` with CDP pre-login, run 2026-12-15.
  - `playwright`: `@playwright/mcp 0.0.87` (25 tools), isolated headless Playwright Firefox `162.0` (`v1586`), run
    2026-12-15.
  - `mozilla`: `@mozilla/firefox-mcp 0.11.2` (`cd3bc80`, 37 tools), `--connect-existing` on headless Playwright Firefox
    `162.0` signed in over WebDriver BiDi, run 2026-12-15.
  - `aside`: Aside CLI `2.26.1213.1715` (`Aside.app 2.0.2650.118`), existing profile, run 2026-12-15.
  - `egolite`: `ego-browser 0.6.4.33` (`ego lite.app`, Chromium `158.0.8127.89`), existing profile, run 2026-12-15.
- **Site host & reruns:** Local Apple Silicon macOS with Colima (Linux arm64 VM, Rosetta for `linux/amd64` images) and
  WebArena-Pro Core `42f4a076`. One site container ran at a time with `DOCKER-USER` egress blocked during execution.
  One transient `wap-247/egolite` `sign_in` failure was retried once; 18 cells interrupted mid-run by an Antigravity API
  quota reset (`incomplete`, 3–4 s) were cleared and re-executed after the quota window reset.
- **Command (per cell):**
  `python3 benchmark.py --execute --model google/antigravity-gemini-4-neon --arm <arm> --task <id> --out runs/20261215-pi-neon-5arm/<id>/<arm>`
- **Private artifact IDs:** `runs/20261214-pi-neon-kitsune/` and `runs/20261215-pi-neon-5arm/` (kept local; not
  published).
