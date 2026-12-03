# Four Firefox MCP servers on WebArena-Pro, 13 tasks: Kitsune `571ca21`

**3 December 2026 · 52 attempts (`claude` subscription) · one repeat per cell.** The four portable arms of the
[2026-12-02 run](2026-12-02-webarena-pro-firefox-family.md) again, on the same 13 tasks, with Kitsune at main
`571ca21`. That commit is the code of the Kitsune 0.9.0 release: the release PR (kitsune#714) changes only version
numbers. Aside and EgoLite were not run.

![WebArena-Pro, 13 tasks, 52 attempts, Claude Code. Passed: Kitsune 12/13, dh1011/firefox-mcp 13/13, Playwright MCP 13/13, mozilla/firefox-mcp 12/13. Mean input tokens per attempt: Kitsune 86k, dh1011 82k, Playwright MCP 239k, mozilla 411k. Mean tool calls per attempt: Kitsune 8.1, dh1011 6.9, Playwright MCP 16.4, mozilla 32.8.](../assets/2026-12-03-webarena-pro-four-arm-claude.svg)

**Outcome.** Pass rate does not separate the four servers; cost does.

- **Passes are one task apart, on the wording of an answer.**
  - dh1011 and Playwright MCP passed 13/13; Kitsune and mozilla passed 12/13.
  - Both misses are `wap-077`. All four agents reported the same flight. dh1011 and Playwright included its number
    (`DL6387`), which the answer check requires; Kitsune and mozilla did not.
  - On 2026-12-02 all four failed this task with the same flight.
- **Kitsune and dh1011 cost about the same.**
  - Input: Kitsune 1,113k vs dh1011 1,061k (+5%). Calls per task: 8.1 vs 6.9.
  - On the 12 tasks all four passed: 1,025k vs 911k (+13%).
  - dh1011's own input moved by 5% between the two runs, with no change to the server.
- **Playwright MCP used 2.8× Kitsune's input** (3,112k) and **`mozilla/firefox-mcp` 4.8×** (5,338k).
- **Against 2026-12-02 (`71e7cd0`):** Kitsune's fixed cost fell from 2,577 to 1,500 tokens per request. Its total
  input fell 4% (1,158k → 1,113k), with more calls (105 vs 96) and requests (118 vs 109).

[Metrics (CSV)](2026-12-03-webarena-pro-four-arm-claude.csv). Recompute with `python3 summary.py <csv>`. The CSV does
not carry requests (`num_turns`): those figures, and the estimate built on them, come from the private transcripts.

## Results (`claude` subscription, 52 attempts)

| Server | Fixed tokens | Passed | Calls | Mean calls | Tool errors | Input | Requests | Median s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `dh1011/firefox-mcp` `64212a5` | 904 | 13/13 | 90 | 6.9 | 8 | **1,061k** | 103 | 29.3 |
| **Kitsune** `571ca21` | 1,500 | 12/13 | 105 | 8.1 | 4 | **1,113k** | 118 | 32.6 |
| Playwright MCP 0.0.83 | 6,796 | 13/13 | 213 | 16.4 | 7 | 3,112k | 226 | 30.9 |
| `mozilla/firefox-mcp` `a8e26ab` | 7,978 | 12/13 | 426 | 32.8 | 22 | 5,338k | 439 | 45.5 |

- Input counts every input token, cached or not. Requests is Claude Code's `num_turns`. Subscription attempts have
  no billed cost.
- mozilla's `wap-142` row is a rerun; see [Setup](#setup). The original attempt is excluded.
- On the 12 tasks all four passed: dh1011 911k, Kitsune 1,025k (+13%), Playwright 2,803k, mozilla 5,158k.

**Fixed tokens** are the `tools/list` definitions plus the `initialize` instructions, which are sent with every
request. They were counted with `scripts/mcp_tools_cost.py` on 2026-12-03. The script's `count_tokens` call normally
uses `ANTHROPIC_API_KEY`. For this run it was replaced at runtime by the same request authenticated with the
subscription's OAuth token; nothing was committed and no API key was set. All four servers were measured this way.
dh1011, Playwright and mozilla reproduced their earlier figures exactly (904, 6,796 and 7,978). Kitsune `571ca21` lists
two tools at session start: 1,365 tool tokens and 135 instruction tokens.

**Per task** (calls / input; F = failed):

| Task | dh1011 | Kitsune | Playwright | mozilla |
| --- | --- | --- | --- | --- |
| wap-077 | 13 / 150k | F 9 / 88k | 21 / 309k | F 23 / 180k |
| wap-138 | 7 / 93k | 9 / 98k | 19 / 320k | 34 / 526k |
| wap-229 | 2 / 14k | 4 / 34k | 4 / 57k | 14 / 221k |
| wap-230 | 7 / 91k | 15 / 160k | 22 / 250k | 40 / 386k |
| wap-231 | 5 / 59k | 8 / 73k | 10 / 114k | 26 / 466k |
| wap-238 | 7 / 75k | 7 / 75k | 28 / 458k | 42 / 543k |
| wap-239 | 9 / 106k | 7 / 77k | 13 / 195k | 75 / 1,015k |
| wap-142 | 8 / 80k | 10 / 102k | 25 / 340k | 42 / 506k |
| wap-143 | 8 / 98k | 10 / 117k | 20 / 324k | 23 / 222k |
| wap-144 | 9 / 109k | 9 / 111k | 23 / 367k | 35 / 484k |
| wap-199 | 3 / 20k | 2 / 16k | 4 / 55k | 9 / 75k |
| wap-233 | 8 / 126k | 8 / 91k | 15 / 188k | 28 / 308k |
| wap-244 | 4 / 40k | 7 / 71k | 9 / 134k | 35 / 405k |

Kitsune used less input than dh1011 on 4 of the 13 tasks (3 of its 12 passes) and more on 9. The largest difference
is `wap-230`: 160k vs 91k, 15 calls vs 7.

## Compared with 2026-12-02

Same tasks, prompt, model, sites, harness and arm order. Only Kitsune's version changed.

| Server | Passed (12-02 → 12-03) | Calls | Input | Median s |
| --- | --- | --- | --- | --- |
| dh1011 `64212a5` | 12/13 → 13/13 | 89 → 90 | 1,112k → 1,061k (−5%) | 27.1 → 29.3 |
| Kitsune `71e7cd0` → `571ca21` | 12/13 → 12/13 | 96 → 105 | 1,158k → 1,113k (−4%) | 32.9 → 32.6 |
| Playwright MCP 0.0.83 | 12/13 → 13/13 | 236 → 213 | 3,367k → 3,112k (−8%) | 33.2 → 30.9 |
| mozilla `a8e26ab` | 12/13 → 12/13 | 446 → 426 | 5,411k → 5,338k (−1%) | 44.9 → 45.5 |

- **Only `wap-077` changed result.** dh1011 and Playwright passed it this time. On 2026-12-02 all four failed it
  with the same flight.
- **Kitsune's smaller fixed cost did not show up as a clearly smaller total.**
  - The 1,077 fewer tokens per request are worth about 127k over 118 requests. This estimate treats cached and
    uncached tokens alike.
  - Kitsune made 9 more calls than on 2026-12-02, and its total fell by only 45k (4%).
  - dh1011 and Playwright, which did not change, moved by 5% and 8%. A 4% change is within that variation.
- **The Kitsune–dh1011 gap is about the same:** +4% on 2026-12-02 and +5% now.
  - Kitsune is still cheaper on some tasks and dearer on others: 5 of 13 lower on 2026-12-02, 4 now.
  - The [5c0771a check](2026-12-03-kitsune-main-5c0771a-claude.md) had the same pattern. It had a smaller first
    request, more calls, and total input level with `71e7cd0`.

## Reading

- **`wap-077` measures the answer's wording.** All four agents reported the same Delta flight: 3:30 PM to 6:49 PM,
  6h 19m, $309. The check needs the flight number. Whether the agent wrote it changed between runs for the same
  server, so a one-task pass difference here says nothing about the tool.
- **Calls drive cost here, not fixed cost.** Per request, Kitsune's fixed cost is now 596 tokens above dh1011's.
  Before kitsune#698 it was 1,673. The remaining gap is mostly Kitsune's 15 extra calls (105 vs 90), and `wap-230`
  accounts for 8 of them.
- **Playwright and mozilla pay per step.** They took 16 and 33 calls per task against 7–8 for the two small-surface
  servers, and each call returns a snapshot. mozilla's `wap-239` took 75 calls and 1,015k input.
- **Tool errors.**
  - Kitsune: 4, each a stopped script costing one extra call:
    - a selector that matched two elements;
    - a ref passed to `tab.query`;
    - a stale ref after navigation;
    - an element not found.
  - dh1011: 8, mostly a target that matched nothing (`main`, a `getByText`) or the wrong kind of element, plus one
    unclosed quote and one date format. The command stopped at that step and reported the rest as not run.
  - Playwright: 7, mostly refs missing from the current snapshot.
  - mozilla: 22. Of these, 13 are `new_page` failing with `BiDi command timeout: browsingContext.create` once per
    attempt, as on 2026-12-02.

## Setup

- **Matrix:**
  `python3 benchmark.py --execute --harness claude --arm kitsune --arm playwright --arm mozilla --arm dh1011`, run
  at `2dcd13b`. The plan listed exactly 52 cells: 13 tasks × 4 arms, serial. Arm filters keep the full matrix's
  order, so the starting arm rotates by task as on 2026-12-02.
  - 600 s timeout, the four-way prompt and rules, graded by WebArena-Pro Core.
  - All 52 cells ran in one session (15:33–16:29 KST) with no infrastructure stop and no usage-limit stop.
  - Every cell recorded `api_key_source: none`.
- **Versions:**
  - Kitsune: main `571ca21`, from a detached worktree with a locked `uv sync`, on a private bridge, home, token and
    ports per attempt.
  - Playwright MCP: 0.0.83 (`package.json`).
  - `mozilla/firefox-mcp`: `a8e26ab` (v0.11.1).
  - `dh1011/firefox-mcp`: `64212a5` (v0.1.3).
  - These are the same builds as 2026-12-02.
- **Sites:** WebArena-Pro `42f4a076` in a Codespace (4 cores, 16 GB). Container egress was blocked with the
  [documented rules](../running.md) and the ports were forwarded over SSH.
- **Browsers:** Playwright's Firefox (Nightly build) for all four, headless, on throwaway profiles. Sign-in as on
  2026-12-02: Playwright with `--storage-state`, Kitsune through its cookie API, and dh1011 and mozilla through
  WebDriver BiDi `storage.setCookie`. mozilla attached with `--connect-existing`.
- **One rerun, mozilla `wap-142`.**
  - In the original attempt (48 calls, 636k input, 106 s), the agent chose the correct section (CRN 222178) and
    submitted it.
  - From then on minerva-lite answered "Internal Server Error" on every page, `/` included, also after a 15-second
    wait. The registration was not recorded.
  - The other three servers passed this task on the same seed, and mozilla passed it on 2026-12-02.
  - This was counted as a site failure and the cell was rerun once, from a worktree at `2dcd13b` on restarted sites.
    The rerun passed: 42 calls, 506k input.
  - The container's log was lost when the Codespace restarted, so the server-side cause is not confirmed. Counting
    the original attempt instead, mozilla is 11/13 with 5,468k input.
- **Shared site host.** From 16:26 another session started acidwave and mydrive containers on the same Codespace while
  the last four cells (`wap-244`, thunderbird) ran, and erp-next after the run. Its tasks use none of this run's sites,
  and the container creation times match this run's own resets. All four `wap-244` attempts passed.
- **Private:** transcripts are in `runs/four-arm-claude*/` and are not published.

## Limits

- One repeat per cell. The Kitsune–dh1011 order and the one-task pass differences are within run-to-run variation.
  The ×3 and ×5 gaps are not.
- The task set holds only tasks these tools already passed. It says nothing about which tool solves harder tasks.
  - On 2026-12-03, after this run, kitsune-benchmark#164 replaced this 13-task set with 33 new tasks.
  - This is the last run of the 13. To reproduce it, check out `2dcd13b`.
- mozilla's `new_page` timeout appeared in every attempt. As on 2026-12-02, it may come from Playwright's Firefox
  build rather than from the server.
