# MiniWoB++: six browser tools on Pi / Neon high

**24 December 2026 · 36 tasks × 6 arms · 216 graded attempts · seed 2 · one trial per cell.**
[Public per-attempt CSV](2026-12-24-miniwob-six-arm-neon-high.csv) · [Setup](../pilots.md)

EgoLite passed 35 tasks and Aside 34. Kitsune **v0.9.3 (4355008)**, Chrome DevTools and Playwright
passed 33 each, but not the same 33. Kitsune used the fewest input tokens and tool calls and had the
shortest median agent time. This is one diagnostic subset and one seed, not a general ranking or an official
MiniWoB++ leaderboard result. A one-task difference here is 2.8 percentage points.

## Results

| Arm | Pass | Basic /6 | Visual /10 | Precision /10 | Dynamic /10 | Calls | Errors | Image blocks | Median agent s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EgoLite | 35/36 | 6 | 10 | 10 | 9 | 170 | 10 (5.9%) | 43 | 41.37 |
| Aside | 34/36 | 6 | 10 | 9 | 9 | 154 | 3 (1.9%) | 35 | 32.92 |
| Kitsune v0.9.3 (4355008) | 33/36 | 6 | 10 | 8 | 9 | 146 | 5 (3.4%) | 48 | 29.33 |
| Chrome DevTools | 33/36 | 6 | 10 | 8 | 9 | 227 | 1 (0.4%) | 35 | 31.84 |
| Playwright | 33/36 | 6 | 10 | 8 | 9 | 292 | 13 (4.5%) | 44 | 47.03 |
| Mozilla | 27/36 | 5 | 9 | 4 | 9 | 413 | 1 (0.2%) | 81 | 44.55 |
| **Total** | **195/216** | **35** | **59** | **47** | **54** | **1,402** | **33 (2.4%)** | **286** | **36.12** |

| Arm | Total input | Cache read | Uncached input | Output | Input vs Kitsune | Input on 24 common passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kitsune v0.9.3 (4355008) | 731,603 | 278,500 | 453,103 | 57,624 | 1.00× | 346,948 (1.00×) |
| Aside | 901,199 | 375,131 | 526,068 | 48,573 | 1.23× | 503,900 (1.45×) |
| EgoLite | 1,930,307 | 1,215,590 | 714,717 | 84,178 | 2.64× | 1,024,006 (2.95×) |
| Chrome DevTools | 2,401,538 | 1,601,114 | 800,424 | 48,730 | 3.28× | 1,455,251 (4.19×) |
| Playwright | 2,402,635 | 1,561,209 | 841,426 | 78,954 | 3.28× | 1,443,003 (4.16×) |
| Mozilla | 3,263,840 | 2,253,216 | 1,010,624 | 76,687 | 4.46× | 1,481,966 (4.27×) |

Input includes cache reads and writes. Uncached input subtracts cache reads, not writes. These are token
receipts, not prices. Calls count model tool invocations, not underlying actions: scripts can bundle actions.
Image blocks count returned `image` entries in `tool_execution_end`, not unique screenshots or tokens.
The common-pass comparison excludes tasks on which early exits could reduce usage, but also drops hard tasks.

## All 21 non-passes

Nine agents finished without submitting, eight attempts received a non-timeout raw −1, two received partial
credit (0.6), and two hit the native 120 s task timer. **No 180 s agent timeout** occurred. The CSV stores
binary scores; the native outcomes below distinguish non-passes. Every task passed on at least one arm.

| Task | Non-passes | Evidence |
| --- | --- | --- |
| `drag-box`, `drag-circle`, `drag-single-shape`, `drag-items`, `drag-sort-numbers` | Mozilla (5 unfinished) | The agent did not complete the requested pointer gestures. The pinned [UID drag implementation](https://github.com/mozilla/firefox-mcp/blob/cd3bc8026f1ac3a2f9b1c282eb8c72f8e6b31b3d/src/firefox/dom.ts#L488) dispatches HTML drag events rather than a mouse path. |
| `grid-coordinate` | Mozilla (episode timeout) | The agent finished after expiry. This is not evidence that the submitted coordinate was wrong. |
| `drag-items-grid` | Mozilla (unfinished); Playwright, Chrome DevTools and Aside (−1 each) | Only Kitsune and EgoLite passed. Kitsune used an off-center drop at (12,26) within the destination. [Earlier controls](miniwob-extended-neon.md) found the result sensitive to the endpoint. |
| `resize-textarea` | Kitsune and Mozilla (unfinished) | Both stopped before submission. Playwright used `browser_run_code_unsafe` for page.mouse move/down/move/up, not page evaluation. See [Kitsune #823](https://github.com/junyeong-nero/kitsune/issues/823). |
| `highlight-text-2` | Kitsune (unfinished); Playwright (episode timeout) | Kitsune could not establish the selection. The fallback rejected a triple click and lacked the optional native click dependency. Mozilla tried Firefox find and keyboard selection and passed. See [Kitsune #822](https://github.com/junyeong-nero/kitsune/issues/822). |
| `scroll-text-2` | Chrome DevTools (−1) | After several keyboard scroll attempts the native position check failed. The transcript does not establish the final scroll offset. |
| `button-delay` | Kitsune and EgoLite (0.6 each); Playwright, Chrome DevTools and Mozilla (−1 each) | Only Aside got full credit. A 2 s target requires less than 15% error. Kitsune slept 2.15 s *after* click one returned; bridge click timestamps were 2.679 s apart. EgoLite requested a 2.3 s sleep. The three other arms used separate click and wait calls. |
| `form-sequence-3` | Aside (−1) | The agent reported that the dropdown was still unset when it pressed the requested button. |

Kitsune's five tool errors were two `tab.info()['id']` lookups, one missing `PIL` import and two trusted click
errors. Only the two trusted click errors occurred on a failed task. The two outstanding interaction gaps are
native resize and text selection; timing is a separate script issue. [Independent controls](miniwob-extended-neon.md)
showed a deadline measured from the start of click one can recover full credit. No control was substituted for a grade.

## Run integrity and reproduction

- Benchmark `8441e005e284f79de604b7a26efe54958f3f9dcf`, MiniWoB++ `b128d8472480aa7df5152d87d3b4f0d5995eaa7d`,
  Kitsune v0.9.3 (`4355008749c46ed0c2935380d08095bb8090cf54`), clean checkouts. Pi 1.11.0,
  `google/antigravity-gemini-4-neon:high`. Firefox 162.0, Playwright MCP 0.0.87, Mozilla `cd3bc80`,
  Chrome DevTools MCP 1.16.0 / Chrome 160.0.8195.44, Aside 2.26.1213.1715, EgoLite 0.6.5.39 / Chromium
  158.0.8127.89. The CLI arms used existing macOS app profiles, dedicated tabs or task spaces, and the
  task-bound screenshot relay (Python MCP 1.26.0); four MCP arms used isolated browsers.
- Run `mini-full-8441e00-seed2`, approximately 07:45–10:43 KST. Serial rotation by task, starting with
  Kitsune, Playwright, Chrome DevTools, Mozilla, Aside, EgoLite. Six basic and 30 extended tasks, not all 130
  upstream pages. The first episode's raw reward must equal 1. A missing submission is zero, not an agent timeout.
- One infrastructure interruption before cell 147 (`highlight-text-2`, Chrome DevTools) produced no agent
  transcript. The setup error was archived separately; its precise cause was not logged. Resume verified the same
  plan and versions, preserved the 146 graded cells and retried only the interrupted cell before continuing.
  The runtime compared each Kitsune ready revision to the plan. All 36 Kitsune result rows matched `4355008`.
- All 216 ordered task/arm keys and transcript names were distinct. Re-parsing all transcripts reproduced usage,
  tool counts, errors, completion and automated compliance results. All 216 had usage receipts; none were flagged
  for page evaluation or filesystem review. Automated checks are not a guarantee of policy compliance.

```sh
python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon:high \
  --execute --out runs/mini-full-8441e00-seed2 miniwob --all-arms --all-tasks --seed 2
python3 summary.py docs/results/2026-12-24-miniwob-six-arm-neon-high.csv --exclude-flagged
```

For a new run use a fresh output directory. See [setup and resume](../pilots.md) for the environment and
`--resume` instructions. The CSV contains only numeric metrics and trial labels; do not publish raw transcripts.
