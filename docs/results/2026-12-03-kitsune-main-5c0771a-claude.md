# WebArena-Pro: Kitsune main (`5c0771a`) on Claude Code (subscription)

**3 December 2026 · 13 attempts · Kitsune arm only · one repeat per cell.** Kitsune main at `5c0771a` includes the
fixes for kitsune#698 (smaller fixed cost), #699 (state nodes in the default snapshot) and #701 (`browser_tabs new`).
It ran on the 13-task set with the `claude` subscription harness and passed **11/13**. The baseline is Kitsune
`71e7cd0` in the [2026-12-02 run](2026-12-02-webarena-pro-firefox-family.md), same harness, which passed 12/13.

**Outcome.**

- **Passes:** one fewer. `wap-077` failed as before (flight number left out of the answer). `wap-230` failed for the
  first time: the agent typed the task's sentence-final period into a subject the task gave "exactly". It noticed the
  period and kept it. No tool error caused either failure. In [three repeats](#wap-230-repeats) of `wap-230` per
  version, both passed 3/3 and no agent typed the period.
- **Fixed cost is lower; total input is not.** Each attempt's first request was about 1,100 tokens smaller
  (5,040 vs 6,144 on average). Input per request fell by 928 tokens. Main made 11 more calls (107 vs 96), so total input
  ended level: 1,163k vs 1,158k. On the 11 tasks both versions passed: 955k vs 956k.
- **Snapshots are the same size.** The default `tab.snapshot()` of the same page has the same size in both versions,
  and no snapshot in either run had a `status` line. On these sites, #699 changed nothing.

[Public per-attempt metrics (CSV)](2026-12-03-kitsune-main-5c0771a-claude.csv). Baseline:
[2026-12-02 subscription CSV](2026-12-02-webarena-pro-firefox-family-claude.csv) (`arm=kitsune` rows). Recompute with
`python3 summary.py docs/results/<csv>`.

## Totals

| Kitsune | Harness | Passed | Calls | Mean calls | Tool errors | Requests | Input | Cached input | Median s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **main `5c0771a`** (this run) | `claude` | 11/13 | 107 | 8.2 | 7 | 120 | 1,163k | 1,018k | 34.8 |
| `71e7cd0` ([2026-12-02](2026-12-02-webarena-pro-firefox-family.md)) | `claude` | 12/13 | 96 | 7.4 | 3 | 109 | 1,158k | 1,018k | 32.9 |

Input counts every input token, cached or not. Requests is Claude Code's `num_turns`. Every cell recorded
`apiKeySource: none`. Claude Code estimated $1.80 for this run; subscription attempts are not billed per token.

| Measure | main `5c0771a` | `71e7cd0` |
| --- | ---: | ---: |
| First request of an attempt, mean tokens | 5,040 | 6,144 |
| Input per request | 9,694 | 10,622 |
| Tools listed at session start | `browser_run_python`, `browser_tabs` | six (also screenshot, resume, tools_call, ask_user) |
| 11 tasks both passed: calls / input | 87 / 955k | 77 / 956k |

**Per task** (calls / input; F = failed):

| Task | Site | main `5c0771a` | `71e7cd0` |
| --- | --- | --- | --- |
| wap-077 | flight-search | F 7 / 63k | F 10 / 106k |
| wap-138 | minerva-lite | 9 / 97k | 9 / 97k |
| wap-229 | pipedrive | 3 / 29k | 3 / 33k |
| wap-230 | pipedrive | **F** 13 / 145k | 9 / 96k |
| wap-231 | pipedrive | 6 / 75k | 6 / 64k |
| wap-238 | thunderbird | 10 / 117k | 7 / 90k |
| wap-239 | thunderbird | 6 / 65k | 8 / 82k |
| wap-142 | minerva-lite | 12 / 120k | 13 / 143k |
| wap-143 | minerva-lite | 10 / 99k | 6 / 67k |
| wap-144 | minerva-lite | 9 / 102k | 12 / 228k |
| wap-199 | password-manager | 3 / 23k | 2 / 20k |
| wap-233 | pipedrive | 13 / 165k | 7 / 86k |
| wap-244 | thunderbird | 6 / 64k | 4 / 48k |

Main used fewer calls on 4 tasks, the same on 3 and more on 6. The run-to-run spread is wide: `wap-144` lost 126k, and
`wap-233` gained 79k.

## Failures

- **`wap-077`:** the same flight as in every earlier run (Delta, 3:30 PM to 6:49 PM, 6h 19m, $309), without `DL6387`.
  `answer_match` fails on the answer's wording.
- **`wap-230`:** the agent found both Nimbus deals and picked the lower one correctly ($60,600). It filled the subject
  as `Benchmark task: follow up on lower-value Nimbus deal.`, with the period that ends the task sentence, then wrote
  "I added the period at the end of the subject, but it's probably just the end of the task sentence. I'll check
  whether the activity can be edited to remove it." It did not find an edit control and finished. The grader's regex
  has no period. The one tool error in this attempt (`snapshot(target="role=dialog")` before the form appeared) cost one
  call and did not affect the subject.

  Every earlier `wap-230` attempt on record passed, and none of them typed the period: 13 attempts, from five
  Kitsune-only runs and four arms in each of the two 2026-12-02 cohorts.

## wap-230 repeats

To check whether the `wap-230` failure recurs, the cell was run three more times for each version, alternating
(`5c0771a`, `71e7cd0`, `5c0771a`, …), from 13:17 to 13:24 KST the same day. Each was one
`python3 benchmark.py --execute --harness claude --arm kitsune --task wap-230` run with `BENCH_KITSUNE_CHECKOUT` on a
fresh detached worktree at that commit. The setup was the same as below: runner `ac3a92c`, Claude Code 2.1.334, the same
Codespace started again, egress blocked (checked from two containers), SSH `-L` forwarding, sites reset per attempt.

| Repeat | Kitsune | Result | Calls | Tool errors | Requests | Input | Agent s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | main `5c0771a` | pass | 14 | 1 | 15 | 137k | 43.3 |
| 1 | `71e7cd0` | pass | 14 | 4 | 15 | 172k | 44.0 |
| 2 | main `5c0771a` | pass | 11 | 1 | 12 | 108k | 39.5 |
| 2 | `71e7cd0` | pass | 9 | 0 | 10 | 98k | 35.9 |
| 3 | main `5c0771a` | pass | 10 | 1 | 11 | 89k | 40.3 |
| 3 | `71e7cd0` | pass | 12 | 0 | 13 | 130k | 33.7 |

- **3/3 for both versions.** Every attempt typed the subject as `Benchmark task: follow up on lower-value Nimbus deal`,
  without the period, and `backend_state` matched. All six recorded `apiKeySource: none`.
- On the `claude` harness, `wap-230` on main is now 3/4 and on `71e7cd0` 4/4 (counting 2026-12-02). The single
  failure is one trailing period in 20 `wap-230` attempts on record.
- Main's one tool error per attempt is the same `snapshot(target="role=dialog")` before the form appeared as in the
  failed attempt. `71e7cd0`'s four errors in repeat 1 were a `not_found`, two `browser_take_screenshot` calls on the
  read-only user tab and a `browser_tabs select` with `tab_id`; it passed anyway.
- Calls and input: 35 calls and 333k for main, 35 calls and 401k for `71e7cd0`.
- Transcripts are in `runs/wap230-rep-<commit>-<n>/` and are not published.

## Issue checks on WebArena-Pro

| Issue | Acceptance item that concerns WebArena-Pro | Result | Verdict |
| --- | --- | --- | --- |
| #698 | The Kitsune arm shows no drop in passes | 11/13 vs 12/13. The lost pass is `wap-230`, on the subject's trailing period (above). Repeated three times per version: 3/3 vs 3/3 | Met. The one lost pass did not recur and came from the agent's reading of the task, not a tool error. Three repeats cannot rule out a rare failure on either version |
| #699 | Snapshot size on the WebArena-Pro tasks is reported before and after | Below | Reported |
| #701 | No first-script snapshot after `browser_tabs new` (stated for the local fixtures) | Main made no `browser_tabs` call; every attempt opened its page with `browser.new_tab()`. On `71e7cd0`, 2 of 13 attempts used `browser_tabs new` (`wap-239`, `wap-233`); neither first script was a snapshot | Met here too; the `new` action is no longer listed |

**Snapshot size (#699).** Measured from the transcripts: snapshot lines (`- …`) printed by scripts that called
`tab.snapshot()`.

| | main `5c0771a` | `71e7cd0` |
| --- | ---: | ---: |
| `tab.snapshot()` calls | 27 | 27 |
| Snapshot lines / characters printed | 880 / 36.4k | 985 / 38.9k |
| `status` lines in any snapshot | 0 | 0 |

The totals depend on what each agent printed: it often cut the output (`[:3000]`) or passed a `target`. Where both
versions took the default snapshot of the same page, the size matched exactly. These are the flight-search start page
(21 lines, 1,088 characters, then 20 lines, 1,006), the Thunderbird inbox (97 lines, 3,941 characters, in `wap-238` and
`wap-244`) and the Minerva start page (34 lines, 1,242 characters). The pages these tasks visit show no `<output>` or
`role=status/alert/log` element in a snapshot, so the #699 change adds nothing to them.

The local-fixture results for these issues are in
[the 2026-12-03 local report](https://github.com/junyeong-nero/kitsune-benchmark/pull/162).

## Reading

- **Fixed cost fell by the same amount as on the local fixtures**, about 1,100 tokens per request. On these tasks it
  is about 11% of input per request, against about 20% on the fixtures. 120 requests × 1,105 ≈ 133k is about what
  main saved. The 11 extra calls used it up.
- **The extra calls are not tied to the removed tools.** No attempt in either run needed a screenshot or a recovery
  tool. The largest increases are:
  - `wap-233`: the agent opened all 32 Lead and Negotiation deals to check that they were open, as on `4e3f6c1`
    (2026-11-26). It hit the 100-operation limit and a `NameError` on the way.
  - `wap-143`: it paged the class search twice before searching by course number.
  - `wap-238`: it called `help(tab.query)` after a field warning, as `71e7cd0` did in `wap-239`.
- **Tool errors (7):**
  - `not_found` 3: a dialog that was not open yet (`wap-230`), and two elements in `wap-142`.
  - `unsupported_selector` 1: a ref passed to `tab.query` (`wap-229`), the same as one of `71e7cd0`'s three.
  - `stale_ref` 1 (`wap-144`).
  - `script_error` 1 and `script_operation_limit` 1 (`wap-233`).

  Each cost one call. The `stale_ref` error text still says "call browser_snapshot again", although its hint names
  `tab.snapshot()`. The code-first surface has no `browser_snapshot`. #685 fixed the hints, but this message text comes
  from the extension. Not filed.

## Setup

- **Command:** `python3 benchmark.py --execute --harness claude --arm kitsune --out runs/wap-kitsune-main-5c0771a`, the
  13 cells in matrix order. The plan was printed first (13 cells, `claude`, `claude-opus-5-5`, isolated, 600 s).
- **Runner:** this repository at `ac3a92c`. `BENCH_KITSUNE_CHECKOUT` pointed at a detached Kitsune worktree at
  `5c0771a`, synced with `uv sync --locked`. Each attempt had a private bridge, `KITSUNE_HOME`, token and ports, and
  Playwright's Firefox 156 (Nightly build), headless, on a throwaway profile. Claude Code 2.1.334; the baseline used
  2.1.333.
- **Sites:** WebArena-Pro `42f4a076` in the same Codespace as the baseline (4 cores, 16 GB), restarted for this run. The
  sites were started again, container egress was blocked again (checked from a container), and ports were forwarded
  over SSH (`-L`). Each attempt recreated its sites and signed in before the timer started.
- **Time:** 12:52 to 13:06 KST, with no interruptions or exclusions.
- **Grading:** unchanged. Rubrics that escalate to `llm_judge` fail with `configuration_error`, as in every earlier run.
- **Private:** transcripts and runtime logs are in `runs/wap-kitsune-main-5c0771a/` and are not published.

## Limits

- One repeat per cell, except `wap-230` (four per version, counting the 2026-12-02 baseline). The call and input
  differences per task are within the variation seen between earlier runs.
- The baseline ran a day earlier, as one arm of a four-arm run with a different arm order. This run had the Kitsune arm
  only.
- The snapshot sizes come from what the agents printed, not from a fixed set of pages.
