# Kitsune main `5c0771a` vs `71e7cd0` on the local fixtures, `claude`

**3 December 2026 · 24 attempts · macOS · one repeat per cell.** A one-off check of the Kitsune fixes for
kitsune#698, #699 and #701 on the 12 local fixtures, Kitsune arm only, under Claude Code (`claude-opus-5-5`,
subscription). The local track was retired in `41af78f`, so this ran from a throwaway worktree of this repository at
`9bc786b`, the commit that produced the [2026-12-02 local report](2026-12-02-firefox-family-local-claude-api.md).
That report used the API key. To compare under one harness, both Kitsune versions ran here: main (`5c0771a`) and
`71e7cd0`, the baseline the issues cite.

**Outcome.** Both versions passed **12/12**. Main used **285k input vs 351k (−19%)**, 39 calls vs 41 and 51 requests
vs 53. Per request, main's input is 1,038 tokens smaller. The first request of each attempt is about 1,100 tokens smaller
(4,994 vs 6,096 on average), so most of the saving is fixed cost: the code-first `tools/list` went from six tools to two
(#698). On the seven tasks where both versions made the same number of calls, main used 14% less input.

[Public per-attempt metrics: main `5c0771a` (CSV)](2026-12-03-kitsune-local-claude-subscription-5c0771a.csv),
[`71e7cd0` (CSV)](2026-12-03-kitsune-local-claude-subscription-71e7cd0.csv). Recompute with
`python3 summary.py docs/results/<csv>`.

## Totals

| Kitsune | Harness | Passed | Calls | Requests | Input | Cached input | Tool errors | Median s | Cost |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **main `5c0771a`** | `claude` | 12/12 | **39** | **51** | **285k** | 235k | 0 | 11.1 | $0.56 |
| `71e7cd0` | `claude` | 12/12 | 41 | 53 | 351k | 297k | 2 | 12.6 | $0.60 |
| `71e7cd0` ([2026-12-02](2026-12-02-firefox-family-local-claude-api.md)) | `claude-api` | 12/12 | 45 | 57 | 336k | — | 1 | 12.8 | $0.46 |

Input counts every input token, cached or not. Requests is Claude Code's `num_turns`. Cost is Claude Code's estimate;
the subscription cells were not billed per token. Every cell recorded `apiKeySource: none`.

The 2026-12-02 row is a different cohort (API key) and is shown only for reference: the same `71e7cd0` made 4 fewer
calls under `claude` than under `claude-api` here, so run-to-run variation is at least that large.

**Per task** (calls / input):

| Task | main `5c0771a` | `71e7cd0` | `71e7cd0`, `claude-api` (12-02) |
| --- | --- | --- | --- |
| dispatch | 3 / 22k | 3 / 27k | 3 / 24k |
| preferences | 3 / 22k | 3 / 27k | 3 / 24k |
| directory | 4 / 28k | 4 / 33k | 6 / 39k |
| catalog | 3 / 22k | 3 / 21k | 3 / 19k |
| ticket | 3 / 23k | 4 / 35k | 4 / 31k |
| mail | 2 / 16k | 2 / 20k | 4 / 26k |
| pager | 4 / 29k | 3 / 28k | 3 / 26k |
| confirm | 2 / 16k | 4 / 35k | 2 / 18k |
| lazy | 5 / 34k | 4 / 34k | 5 / 32k |
| shadow | 4 / 28k | 4 / 33k | 6 / 48k |
| frame | 2 / 16k | 3 / 26k | 2 / 18k |
| wizard | 4 / 29k | 4 / 34k | 4 / 31k |

## Issue checks

| Issue | Acceptance on the local fixtures | Main `5c0771a` | Verdict |
| --- | --- | --- | --- |
| #698 fixed cost | 12/12 with no more calls | 12/12; 39 calls vs 41 (`71e7cd0`, `claude`) and 45 (`claude-api`); input −19% | Met |
| #699 snapshot text | the script snapshot after the click shows the selected value; fewer calls on `shadow` and `directory` | Shown in both (below). `shadow` 4 and `directory` 4 calls, the same as `71e7cd0` under `claude` | Snapshot: met. Calls: fewer than the 12-02 run (6 and 6), not fewer than `71e7cd0` here |
| #701 `browser_tabs new` | no attempt takes a snapshot as its first script after `browser_tabs new` | 0 of 12. `browser_tabs` now lists only the handoff request (#698), so every attempt opened the page with `browser.new_tab()` and read it in the same script | Met; the path no longer exists |

**#699, `shadow`.** On main the agent clicked "Team, annual", printed the click result (`text "Team, annual ($120/yr)"`),
then took `tab.snapshot()` in its own call. That snapshot now has `status "Team, annual ($120/yr)" [ref=e5]`, and
the next call submitted. On `71e7cd0` the same snapshot had no status line, and the agent printed `t.text()` in the same
script to find `Selected: Team, annual ($120/yr)`. Both took 4 calls: on main the extra read was a snapshot that showed
the value, on `71e7cd0` a text read. dh1011 took 3 on 2026-12-02 (API key).

**#699, `directory`.** On main the agent confirmed straight from the click result (`text "York Central"`) and took no
separate snapshot before submitting. On `71e7cd0` it printed `t.snapshot()` after the click, and that snapshot did not
show "York Central". Because main's attempt never took that snapshot, it was checked directly (below).

**Direct check (#699).** A script on a private runtime of each version typed "York", clicked "York Central"
(`directory`), clicked "Team, annual" (`shadow`) and printed the default `tab.snapshot()`. Nothing was submitted.

| Fixture | main `5c0771a` | `71e7cd0` |
| --- | --- | --- |
| `directory` | `status "York Central" [ref=e7]` between the textbox and the button | no line for the selection |
| `shadow` | `status "Team, annual ($120/yr)" [ref=e13]` | no line for the selection |

**#701 on `71e7cd0`.** One attempt (`catalog`) opened the page with `browser_tabs new`, which returned a snapshot with
the table text. Its first script was `print(tab.text()); print(tab.snapshot())`, which read the page again: the pattern
in #701. The other 11 opened it with `browser.new_tab()` in a script.

## Reading

- **The saving is mostly fixed cost.** First-request context fell by about 1,100 tokens, and input per request by
  1,038. The code-first listing on main has `browser_run_python` and a handoff-only `browser_tabs`; on `71e7cd0` it also
  had `browser_take_screenshot`, `browser_resume`, `browser_tools_call` and `browser_ask_user`. No attempt in either
  run needed a recovery tool.
- **Calls moved by ±1–2 per task in both directions** (`ticket`, `confirm`, `frame` fewer on main; `pager`, `lazy` more).
  At one repeat these are within run-to-run variation. Totals: 39 vs 41.
- **`71e7cd0`'s two tool errors** were both in `confirm`. `browser.new_tab()` timed out with "the page has not been
  parsed yet", then the next `tab.snapshot()` timed out. After `time.sleep(3)` the page read normally and the task
  passed (64.7 s, 4 calls). It happened once. Main had no tool errors.
- **Table text is still a separate read on main.** In `catalog`, `pager` and `lazy` the default snapshot showed the
  controls but not the table, so the agent called `tab.text()` in its own call. In `lazy`, `tab.wait_for(text="Busan")`
  succeeded, but the snapshot printed with it had no table, which cost one more call. #699 lists `<output>` and
  `role=status/alert/log` only, so this is outside it. Not filed.

## Setup

- **Runner:** `python3 local.py --execute --harness claude --arm kitsune --out …` from a detached worktree at
  `9bc786b`, once with `BENCH_KITSUNE_CHECKOUT` on a detached Kitsune worktree at `5c0771a` and once on one at
  `71e7cd0`. Each checkout was synced with `uv sync --locked`. The plan was checked first with `python3 local.py
  --harness claude --arm kitsune`: 12 cells, `claude`, `claude-opus-5-5`, 300 s timeout.
- **Order:** main first, then `71e7cd0`, serial, in task order. The local track's rules, prompt and grading applied: a
  pass needs exactly one correct submission at the fixture server.
- **Agent:** Claude Code 2.1.334, `--strict-mcp-config`, `--setting-sources ''`. `ANTHROPIC_API_KEY` was not passed.
- **Browser:** Playwright's Firefox 156.0 (Nightly build), headless, on a throwaway profile. Each attempt had a private
  Kitsune bridge, `KITSUNE_HOME`, token and ports (`four-way/scripts/kitsune_runtime.py`). The operator's own bridge on
  47651/47652 was not touched.
- **Private:** transcripts and runtime logs stayed in the throwaway worktree, which was removed after this report.

## Limits

- One repeat per cell on 12 near-ceiling fixtures. The input change (−19%, consistent per request) is the evidence; the
  call differences per task are not.
- The 2026-12-02 baseline used the API key and this run used the subscription. Only the two rows of this run are
  compared directly.
- The fixtures are small pages, so fixed cost is a larger share of input than on WebArena-Pro.
