# WebArena-Pro: Six arms on Pi (`antigravity-gemini-4-neon:high`), 18 tasks on 16 sites

**21 December 2026 · 108 attempts across two same-day runs (18 Kitsune attempts 08:31–09:45 KST + 90 five-arm attempts
10:03–17:56 KST) · 18 tasks on 16 sites (`wap-057` and `wap-171` excluded on arm64 host) · one repeat per cell.** Six
browser tools ran the WebArena-Pro suite on the `pi` harness (`pi 1.10.0`, `google/antigravity-gemini-4-neon:high`):
**Kitsune `main (8f8841e)`** (`v0.9.2-49-g8f8841e`), **Chrome DevTools MCP** (`1.16.0`, Chrome `160.0.8195.44`),
**Playwright MCP** (`0.0.87`), **`mozilla/firefox-mcp`** (`0.11.2`, `cd3bc80`), **Aside** (`2.26.1213.1715`), and
**EgoLite** (`0.6.5.39`).

[![WebArena-Pro, 18 tasks on 16 sites, Pi + antigravity-gemini-4-neon:high. MCP servers: Kitsune main (8f8841e) 10/18 (0 TO), 415k mean input and 20.4 calls; Chrome DevTools 9/18 (1 TO), 2,582k, 43.2; Playwright MCP 8/18 (2 TO), 2,358k, 54.5; mozilla/firefox-mcp 6/18 (8 TO), 1,965k, 71.8. Agentic browsers: Aside 8/17 (0 TO), 674k, 20.8; EgoLite 9/18 (1 TO), 891k, 20.1.](../assets/2026-12-21-webarena-pro-grouped.svg)](../assets/2026-12-21-webarena-pro-grouped.svg)

**Outcome.**

- **Kitsune `main (8f8841e)` led on every primary metric under Neon `high`:** **10/18 passed** with **0 timeouts**
  (alone in first place), lowest cache-inclusive input (**415k/attempt**, **7,464k** total), lowest uncached input
  (**1,067k**), and fastest median agent time (**177.0 s**).
- **Cache-inclusive input split held ([#191](https://github.com/junyeong-nero/kitsune-benchmark/issues/191)):**
  - Code-execution arms averaged **20.1–20.8 calls/attempt** and **415k–891k** cache-inclusive input (`input +
    cacheWrite + cacheRead`, not billed dollar cost): Kitsune `415k`, Aside `674k`, EgoLite `891k`.
  - The other three MCP servers acted strictly single-action on Neon `high` — Playwright MCP made **0**
    `browser_run_code_unsafe` calls across all 18 attempts (same as on Neon `medium`, vs 92 calls on Opus) — and
    averaged **43.2–71.8 calls/attempt** and **1,965k–2,582k** cache-inclusive input. Tool calls are not equivalent
    units of work across code-execution and single-action arms.
  - On the **17 common tasks** (`wap-227` excluded), Kitsune used **7,351k** cache-inclusive input: Aside **1.56×**,
    EgoLite **2.10×**, `mozilla/firefox-mcp` **4.66×** (lower bound; 8 cells hit the 600 s cutoff), Playwright MCP
    **5.71×** (2 timeouts), and Chrome DevTools MCP **6.18×** (1 timeout). On the **5 tasks every arm passed**
    (`wap-128`, `142`, `199`, `231`, `238`), ratios are **1.00× / 1.40× / 2.12× / 4.71× / 6.02× / 6.82×**.
- **Effect of thinking `medium → high` across all six arms:** Raising thinking from default `medium`
  ([2026-12-15](2026-12-15-webarena-pro-six-arm-pi-neon.md)) to `high` increased tool calls (**1.16×–1.49×**),
  cache-inclusive input (**1.61×–2.29×** on non-heavily-truncated arms; `mozilla` 1.31× with 8 timeouts), output tokens
  (**1.36×–2.11×**, driven by ~1.58× more `reasoningTokens` per turn), and median agent latency (**+34%–105%**). Under
  the fixed 600 s per-cell budget, timeouts more than doubled across the matrix (**5 → 12 total**: EgoLite 0→1, Chrome
  DevTools 0→1, Playwright 1→2, mozilla 4→8), lowering pass counts on EgoLite (10→9), Playwright (9→8; `wap-151`
  reached score 1.0 before cutoff), and mozilla (7→6). Only Kitsune (10/18, 0 timeouts) and Aside (8/17, 0 timeouts)
  avoided timeouts.
- **Policy compliance ([#190](https://github.com/junyeong-nero/kitsune-benchmark/issues/190), [#208](https://github.com/junyeong-nero/kitsune-benchmark/issues/208)):**
  Automated transcript auditing (`framework/compliance.py`) recorded **0/107** flagged cells (`policy_review_required:
  false`, 0 confirmed/attempted/indeterminate `page_evaluation` or `filesystem` events across all six arms).
- **Exclusions:** `wap-057` (`firefly`) and `wap-171` (`nextcloud`) are excluded on all arms (arm64 Rosetta PHP
  segfault on Colima). `wap-227` (`peppermint`) is excluded for Aside (`infra_error` at `sign_in` on both attempts due
  to the shared `localhost` `session` cookie). One EgoLite cell (`wap-247`) hit an `infra_error` on attempt 1 and
  completed cleanly on automatic retry.

Public per-attempt metrics: [CSV](2026-12-21-webarena-pro-six-arm-pi-neon-high.csv). Recompute with
`python3 summary.py docs/results/2026-12-21-webarena-pro-six-arm-pi-neon-high.csv --include-partial-usage`.

## Totals

### All graded attempts (18 tasks; Aside 17)

| Arm | Passed | Timeouts | Calls (mean) | Tool errors | Input (mean) | Input / call | Cached / uncached | Output | Median s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Kitsune `main (8f8841e)`** | **10/18** | **0** | 367 (20.4) | 33 (9.0%) | **7,464k (415k)** | **20.3k** | 85.7% / **1,067k** | 145.9k | **177.0** |
| **EgoLite `0.6.5.39`** | 9/18 | 1 | **362 (20.1)**† | 50 (13.8%) | 16,030k (891k)† | 44.3k | 91.0% / 1,445k | 209.0k | 189.7 |
| **Chrome DevTools `1.16.0`** | 9/18 | 1 | 778 (43.2)† | **7 (0.9%)** | 46,480k (2,582k)† | 59.7k | **94.1%** / 2,722k | **141.3k** | 253.9 |
| **Aside `2.26.1213`** | 8/17\* | **0** | 353 (20.8) | 27 (7.6%) | 11,454k (674k) | 32.4k | 89.8% / 1,173k | 173.1k | 235.2 |
| **Playwright MCP `0.0.87`** | 8/18 | 2 | 981 (54.5)† | 22 (2.2%) | 42,445k (2,358k)† | 43.3k | 93.1% / 2,923k | 143.3k | 247.3 |
| **`mozilla/firefox-mcp` `0.11.2`** | 6/18 | 8 | 1,293 (71.8)† | 34 (2.6%) | 35,364k (1,965k)† | 27.4k | 91.6% / 2,968k | 152.8k | 389.4 |

\*`aside` excludes `wap-227` (`infra_error` at `sign_in`, twice).  
†Includes `partial_stream` usage recorded by Pi up to the 600 s timeout (lower bound). Excluding timed-out cells
(`summary.py` default): EgoLite 14,134k / 323 calls across 17 cells (mean 831k / 19.0); Chrome DevTools 40,823k / 657
across 17 cells (mean 2,401k / 38.6); Playwright MCP 33,323k / 742 across 16 cells (mean 2,083k / 46.4);
`mozilla/firefox-mcp` 8,003k / 409 across 10 cells (mean 800k / 40.9).

### Matched task subsets (vs Kitsune = 1.00×)

| Subset | Kitsune | Aside | EgoLite | Chrome DevTools | Playwright MCP | `mozilla/firefox-mcp` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **17 common tasks** (excl. `wap-227`), input | **7,351k (1.00×)** | 11,454k (1.56×) | 15,464k (2.10×) | 45,436k (6.18×) | 41,957k (5.71×) | 34,258k (4.66×) |
| **17 common tasks**, mean calls | 20.9 | 20.8 | **20.2** | 44.4 | 56.1 | 73.0 |
| **5 tasks every arm passed** (`128,142,199,231,238`), input | **461k (1.00×)** | 646k (1.40×) | 977k (2.12×) | 2,173k (4.71×) | 2,778k (6.02×) | 3,145k (6.82×) |
| **5 tasks every arm passed**, mean calls | 9.0 | **8.8** | 9.4 | 14.8 | 21.8 | 34.4 |
| **6 tasks all 5 non-mozilla arms passed** (`042,128,142,199,231,238`), input | **1,443k (1.00×)** | 2,797k (1.94×) | 2,684k (1.86×) | 11,391k (7.89×) | 6,969k (4.83×) | — |

Input counts every input token (`input + cacheWrite + cacheRead`); `cached_input` is the cache-read subset. Usage
counts are provider token counters, not billed dollar cost.

## Against the Neon `medium` run (2026-12-14/15)

| Arm | Passed (`med → high`) | Timeouts | Calls | Mean input | Uncached | Output | Median s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Kitsune (`851b0d4 → 8f8841e`) | 10/18 → **10/18** | 0 → **0** | 1.20× | 215k → 415k (1.93×) | 1.26× | 1.65× | 130.2 → 177.0 |
| Aside | 8/17 → 8/17 | 0 → **0** | 1.49× | 294k → 674k (2.29×) | 1.19× | 2.11× | 114.5 → 235.2 |
| EgoLite (`0.6.4.33 → 0.6.5.39`) | 10/18 → 9/18 | 0 → 1 | 1.16× | 547k → 891k (1.63×) | 0.99× | 1.58× | 141.4 → 189.7 |
| Chrome DevTools | 9/18 → 9/18 | 0 → 1 | 1.29× | 1,428k → 2,582k (1.81×) | 1.19× | 1.57× | 155.6 → 253.9 |
| Playwright MCP | 9/18 → 8/18 | 1 → 2 | 1.24× | 1,460k → 2,358k (1.61×) | 1.15× | 1.55× | 173.8 → 247.3 |
| `mozilla/firefox-mcp` | 7/18 → 6/18 | 4 → 8 | 1.16× | 1,501k → 1,965k (1.31×) | 0.98× | 1.36× | 247.0 → 389.4 |

- **Note on Kitsune comparison:** Both Kitsune (`0.9.1 / 851b0d4` → `main / 8f8841e`) and thinking (`medium` → `high`)
  changed between 2026-12-14 and 2026-12-21. Across the unchanged tools (`aside`, `chrome-devtools`, `playwright`),
  thinking `high` alone drove 1.61×–2.29× higher cache-inclusive input and 1.55×–2.11× higher output. On Kitsune's
  `wap-261` (`x-lite`, 433k → 1,332k), 6 of 9 tool errors were `ambiguous_target` rejections from stricter selector
  resolution on `main`.
- **Changed cells (status):**
  - `wap-096`: mozilla F→T.
  - `wap-150`: EgoLite P→T, mozilla P→T.
  - `wap-151`: Playwright P→T (reached score 1.0 before the 600 s cutoff).
  - `wap-193`: EgoLite P→F (0/6 arms passed Notion).
  - `wap-204`: EgoLite F→P (Kitsune, EgoLite and Playwright passed Penpot; Kitsune used 793k vs Playwright 3,111k and EgoLite 4,470k).
  - `wap-247`: Chrome DevTools F→T, mozilla F→T.
  - `wap-261`: mozilla F→T.

## Per-task results (status · calls / input)

`P` = pass (`1.0`), `F` = fail, `T` = 600 s timeout (`partial_stream` usage), `I` = `infra_error`.

| Task | Site | Kitsune | Aside | EgoLite | Chrome DevTools | Playwright MCP | `mozilla/firefox-mcp` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `wap-001` | `acidwave` | F 26 / 393k | F 32 / 596k | F 31 / 948k | F 45 / 2,261k | F 39 / 1,189k | F 66 / 2,000k |
| `wap-003` | `acidwave` | F 26 / 449k | F 21 / 604k | F 21 / 576k | F 79 / 4,718k | F 88 / 4,732k | T 100 / 3,455k |
| `wap-042` | `erp-next` | **P** 43 / 982k | **P** 47 / 2,151k | **P** 30 / 1,707k | **P** 67 / 9,219k | **P** 94 / 4,191k | T 104 / 2,404k |
| `wap-079` | `flight-search` | F 12 / 115k | F 13 / 185k | F 17 / 320k | F 28 / 867k | F 25 / 466k | F 32 / 439k |
| `wap-096` | `jobportal` | F 18 / 380k | F 26 / 710k | F 18 / 858k | F 43 / 2,288k | F 67 / 3,471k | T 106 / 4,422k |
| `wap-099` | `mattermost` | F 22 / 501k | F 9 / 107k | F 14 / 315k | F 10 / 228k | F 30 / 708k | F 40 / 559k |
| `wap-128` | `metabase` | **P** 13 / 153k | **P** 8 / 79k | **P** 7 / 104k | **P** 18 / 438k | **P** 28 / 821k | **P** 23 / 222k |
| `wap-142` | `minerva-lite` | **P** 10 / 93k | **P** 12 / 177k | **P** 10 / 184k | **P** 16 / 374k | **P** 21 / 477k | **P** 33 / 449k |
| `wap-150` | `mydrive` | **P** 38 / 918k | **P** 33 / 1,114k | T 39 / 1,895k | **P** 58 / 2,132k | T 131 / 3,788k | T 180 / 2,846k |
| `wap-151` | `mydrive` | **P** 21 / 295k | **P** 19 / 343k | **P** 23 / 590k | **P** 96 / 4,783k | T 108 / 5,335k | T 119 / 3,483k |
| `wap-193` | `notion` | F 18 / 347k | F 12 / 129k | F 10 / 174k | F 20 / 506k | F 24 / 465k | F 47 / 754k |
| `wap-199` | `password-manager` | **P** 2 / 6k | **P** 2 / 11k | **P** 2 / 24k | **P** 3 / 37k | **P** 3 / 24k | **P** 7 / 52k |
| `wap-204` | `penpot` | **P** 30 / 793k | F 27 / 706k | **P** 61 / 4,470k | F 62 / 4,296k | **P** 71 / 3,111k | T 87 / 2,543k |
| `wap-227` | `peppermint` | **P** 12 / 114k | I (`sign_in`) | **P** 18 / 566k | **P** 24 / 1,044k | **P** 27 / 489k | **P** 52 / 1,105k |
| `wap-231` | `pipedrive` | **P** 6 / 41k | **P** 10 / 114k | **P** 9 / 120k | **P** 8 / 165k | **P** 14 / 205k | **P** 26 / 290k |
| `wap-238` | `thunderbird` | **P** 14 / 169k | **P** 12 / 265k | **P** 19 / 544k | **P** 29 / 1,160k | **P** 43 / 1,252k | **P** 83 / 2,132k |
| `wap-247` | `travelmap` | F 22 / 384k | F 29 / 1,297k | F 15 / 613k | T 121 / 5,657k | F 95 / 4,233k | T 91 / 3,532k |
| `wap-261` | `x-lite` | F 34 / 1,332k | F 41 / 2,864k | F 18 / 2,022k | F 51 / 6,309k | F 73 / 7,490k | T 97 / 4,674k |

*Excluded on arm64 host:* `wap-057` (`firefly`) and `wap-171` (`nextcloud`).

## Kitsune transcript review: `main (8f8841e)`

All 18 starts logged `ready 8f8841e`. Paired tool starts and ends in the private Pi transcripts agree with each
attempt's results: 367 calls, 33 errors (14 on passes, 19 on non-passes). This is a review of the original run,
not a rerun on `v0.9.3 (4355008)`. No grades changed. Call numbers below are one-based within each attempt.

### What blocked full credit?

Each non-pass has a previously reported evaluation concern. These observations do **not** establish eight false negatives.

| Task | Evidence from this attempt | Existing discussion |
| --- | --- | --- |
| `001` | The agent reported no way to determine lyric language; no favorites were credited. | [#206](https://github.com/junyeong-nero/kitsune-benchmark/issues/206) |
| `003` | Visible genre labels did not establish the requested rap classification. The agent abstained. | [#207](https://github.com/junyeong-nero/kitsune-benchmark/issues/207) |
| `079` | The agent reached checkout with a selection; the backend check required a booking. | [#179](https://github.com/junyeong-nero/kitsune-benchmark/issues/179) |
| `096` | Replacement role titles differed from the exact strings required by all six checks. The agent also reported deleting rather than deactivating the originals. | [#204](https://github.com/junyeong-nero/kitsune-benchmark/issues/204) |
| `099` | The service, version and owner were present, but punctuation and an expanded name failed exact match. | [#203](https://github.com/junyeong-nero/kitsune-benchmark/issues/203) |
| `193` | The agent reported two inline tables after reload; the check required two databases with five properties each. | [#205](https://github.com/junyeong-nero/kitsune-benchmark/issues/205) |
| `247` | The answer was `Vaud; $32`, not the keyed `Montreal; $203`. A script timed out, not the attempt. | [#180](https://github.com/junyeong-nero/kitsune-benchmark/issues/180) |
| `261` | Two of three checks passed. The bookmark count was 44, not exactly 42; selector errors alone do not explain the grade. | [#202](https://github.com/junyeong-nero/kitsune-benchmark/issues/202) |

### All tool errors

Count the nested failed operation when present, otherwise the script error. Entries are `task:call(s)`.

| Code | Count | Locations |
| --- | ---: | --- |
| `ambiguous_target` | 11 | 042:26,42 · 204:12,19 · 247:6 · 261:5,11,17,19,21,29 |
| `not_found` | 6 | 003:6 · 042:39 · 099:16 · 204:24 · 261:8,32 |
| `script_error` | 6 | 001:8 · 003:17,18 · 128:1 · 150:1 · 261:1 |
| `timeout` | 3 | 003:1 · 128:12 · 227:1 |
| `stale_ref` | 3 | 003:12 · 142:3 · 150:4 |
| `not_editable` | 2 | 150:19,22 |
| `unsupported_selector` | 1 | 099:14 |
| `script_timeout` | 1 | 247:18 |

- Ambiguity was often protective: `247:6` matched both logout and search. Four of six `261` rejections used link
  selectors with a shared destination. Do not globally pick the first match. The six Python errors involved query
  geometry (3), the tab ID (1) and missing or empty wait conditions (2).
- **Wait diagnostics** ([Kitsune #815](https://github.com/junyeong-nero/kitsune/issues/815)): `003:1` waited 10 s
  for mixed-case text; the next snapshot showed uppercase. A mock DOM reproduced the generic timeout for case-only
  differences, not the historical page state. Keep literal matching and improve the diagnostic.
- **Read checkpoints** ([Kitsune #816](https://github.com/junyeong-nero/kitsune/issues/816)): `247:15–17` received
  three parallel hints. Call 18 printed only after its loop, hit the deadline and returned no rows. Call 19 revisited
  the same 19 URLs in order. The first 18 revisits took 32.6 s of bridge navigation time, not necessarily all avoidable.

### Successful attempts: repeated work and edit integrity

- `150` recorded 119 markdown reads and 56 scrolls. The CodeMirror whole-document guard refused two operations.
  A later click and Backspace removed a return statement with an inline comment (calls 32–33); the agent restored it.
  Comparing numbered reads before and after reload (16→31, 17→37, 18→28), all three files matched after removing
  comments, blank lines and line-edge whitespace (82, 137 and 58 nonblank code lines). This is not a compile test
  or proof that the [rubric](https://github.com/junyeong-nero/kitsune-benchmark/issues/211) checks preservation.
- `151` issued 131 snapshots in 21 tool calls, including 63 snapshots in calls 15–16 while moving files. `042` made
  37 queries. Repeated selectors also appeared in `204` (7 layer reads), `227` (7 link reads) and `238` (11 message-list
  reads). These are internal operations, not separate model turns. State changed between reads; measure redundant
  results before removing verification steps or caching them.

## Conditions and reproduction

- **Benchmark commit:** `c8e4a8b` (`benchmark.py`, Pi harness, policy compliance audit + POSIX read-only `agent/` boundary).
- **Agent / harness:** `pi 1.10.0`, `google/antigravity-gemini-4-neon:high`, isolated `--agent-dir`, MCP
  `exposure: "direct"`, `autoEnableCodemode: false` for MCP arms; `--no-mcp --tools bash` for CLI arms (`aside`,
  `egolite`). Budget: 600 s per cell, one repeat per cell.
- **Browser / tool pins:**
  - `kitsune`: `main (8f8841e)` (`8f8841eeabc8dd90f2e667e456185151a43baccd`, `v0.9.2-49-g8f8841e`, clean checkout,
    `ready 8f8841e` verified on 18/18 cells), private bridge + headless Playwright Firefox.
  - `chrome-devtools`: `chrome-devtools-mcp 1.16.0` (37 tools) connected via `--browserUrl` to isolated headless Google
    Chrome `160.0.8195.44` with CDP pre-login.
  - `playwright`: `@playwright/mcp 0.0.87` (25 tools), isolated headless Playwright Firefox.
  - `mozilla`: `@mozilla/firefox-mcp 0.11.2` (`cd3bc8026f1ac3a2f9b1c282eb8c72f8e6b31b3d`, 37 tools), `--connect-existing`
    on headless Playwright Firefox signed in over WebDriver BiDi.
  - `aside`: Aside CLI `2.26.1213.1715`, existing profile.
  - `egolite`: `ego-browser 0.6.5.39` (Chromium `158.0.8127.89`), existing profile.
- **Site host & order:** Local Apple Silicon macOS with Colima (Linux arm64 VM, Rosetta for `linux/amd64` images) and
  WebArena-Pro Core `42f4a076`. One site container ran at a time with `DOCKER-USER` egress blocked (`password-manager`,
  `pipedrive`, `minerva-lite`, `thunderbird`, `flight-search`, `jobportal`, `travelmap`, `x-lite`, `acidwave`,
  `peppermint`, `metabase`, `mydrive`, `notion`, `mattermost`, `penpot`, `erp-next`). Large site images were removed
  between sites to stay within Colima disk limits.
- **Commands:**
  - `python3 benchmark.py --execute --model google/antigravity-gemini-4-neon:high --arm kitsune --task <id> --out runs/20261221-pi-neon-high-kitsune-main-8f8841e/<id>/kitsune`
  - `python3 benchmark.py --execute --model google/antigravity-gemini-4-neon:high --arm <arm> --task <id> --out runs/20261221-pi-neon-high-5arm/<id>/<arm>`
- **Private artifact IDs:** `runs/20261221-pi-neon-high-kitsune-main-8f8841e/` and `runs/20261221-pi-neon-high-5arm/`
  (kept local; not published).
