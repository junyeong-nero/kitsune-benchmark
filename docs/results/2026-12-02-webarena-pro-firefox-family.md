# Firefox-family MCP servers on WebArena-Pro, 13 tasks

**2 December 2026 · 52 attempts (`claude` subscription) + 27 (`claude-api`, partial) · one repeat per cell.** Issue #158,
step 3, repeated on WebArena-Pro because the 12 local fixtures are saturated. The four servers that passed 12/12
[locally](2026-12-02-firefox-family-local-claude-api.md) ran the new 13-task WebArena-Pro set under Claude Code
(`claude-opus-5-5`).

**Outcome.** All four servers passed **12/13**, and all four failed the same task (`wap-077`) with the same flight in
their answer, so pass rate does not separate them. Cost does:

- **Kitsune (`71e7cd0`) and `dh1011/firefox-mcp` cost about the same:** 1,158k vs 1,112k input (+4%), 7.4 vs 6.8 calls
  per task. On the local fixtures Kitsune used 47% more. Which of the two is cheaper changed between the two billing
  cohorts on the same six tasks, so at one repeat they are not distinguishable.
- **Playwright MCP used 2.9× Kitsune's input** (3,367k) and **`mozilla/firefox-mcp` 4.7×** (5,411k).

[Subscription metrics (CSV)](2026-12-02-webarena-pro-firefox-family-claude.csv) ·
[API-key partial metrics (CSV)](2026-12-02-webarena-pro-firefox-family-claude-api-partial.csv). Recompute with
`python3 summary.py <csv>`.

## Task set

The four-way set was cut from 26 tasks to 13 for this run and from now on
([manifest](../../four-way/testset/webarena-pro.json)). In nine earlier runs of the 26, 13 tasks failed on every arm
every time and 12 passed on every arm every time. The 13 kept are the 12 that always passed plus `wap-077`, the only
task whose result ever changed. They cover minerva-lite (4), pipedrive (4), thunderbird (3), flight-search (1) and
password-manager (1); 7 are from the test split and 6 from dev.

This set was chosen to compare **cost on tasks the tools can do**. It cannot rank tools by success: every tool here
already passed these tasks.

## Results (`claude` subscription, 52 attempts)

| Server | Fixed tokens | Passed | Calls | Mean calls | Tool errors | Input | Requests | Median s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `dh1011/firefox-mcp` `64212a5` | 904 | 12/13 | 89 | 6.8 | 3 | **1,112k** | 102 | 27.1 |
| **Kitsune** `71e7cd0` | 2,577 | 12/13 | 96 | 7.4 | 3 | **1,158k** | 109 | 32.9 |
| Playwright MCP 0.0.83 | 6,796 | 12/13 | 236 | 18.2 | 15 | 3,367k | 249 | 33.2 |
| `mozilla/firefox-mcp` `a8e26ab` | 7,978 | 12/13 | 446 | 34.3 | 18 | 5,411k | 459 | 44.9 |

Input counts every input token, cached or not. Requests is Claude Code's `num_turns`. Subscription attempts have no
billed cost.

On the 12 tasks all four passed: dh1011 980k, Kitsune 1,052k (+7%), Playwright 3,094k, mozilla 5,129k.

**Per task** (calls / input; F = failed):

| Task | dh1011 | Kitsune | Playwright | mozilla |
| --- | --- | --- | --- | --- |
| wap-077 | F 11 / 132k | F 10 / 106k | F 20 / 273k | F 32 / 282k |
| wap-138 | 7 / 93k | 9 / 97k | 22 / 334k | 35 / 444k |
| wap-229 | 2 / 14k | 3 / 33k | 5 / 57k | 15 / 153k |
| wap-230 | 10 / 126k | 9 / 96k | 18 / 195k | 35 / 458k |
| wap-231 | 5 / 59k | 6 / 64k | 9 / 85k | 27 / 313k |
| wap-238 | 8 / 89k | 7 / 90k | 26 / 473k | 48 / 543k |
| wap-239 | 8 / 95k | 8 / 82k | 42 / 382k | 89 / 1,300k |
| wap-142 | 10 / 122k | 13 / 143k | 24 / 441k | 41 / 421k |
| wap-143 | 7 / 99k | 6 / 67k | 17 / 326k | 31 / 376k |
| wap-144 | 8 / 118k | 12 / 228k | 22 / 403k | 36 / 458k |
| wap-199 | 2 / 14k | 2 / 20k | 4 / 44k | 9 / 75k |
| wap-233 | 7 / 109k | 7 / 86k | 15 / 188k | 23 / 293k |
| wap-244 | 4 / 40k | 4 / 48k | 12 / 167k | 25 / 295k |

Kitsune used less input than dh1011 on 5 of the 13 tasks and more on 8. The largest single difference is `wap-144`
(228k vs 118k).

## The `claude-api` cohort (partial)

The run started on the API key and stopped at the 28th attempt when the key ran out of credit. The 27 attempts before
it are kept as a separate cohort; the failed 28th is excluded. Six tasks have all four servers:

| Server | Passed (6 tasks) | Calls | Input | Cost |
| --- | ---: | ---: | ---: | ---: |
| dh1011 | 5/6 | 41 | 457k | $0.58 |
| Kitsune | 5/6 | 46 | 506k | $0.61 |
| Playwright MCP | 6/6 | 102 | 1,343k | $0.99 |
| mozilla | 5/6 | 187 | 2,045k | $1.25 |

The same six tasks on the subscription: dh1011 515k, Kitsune 485k, Playwright 1,417k, mozilla 2,194k. Kitsune is 11%
above dh1011 in one cohort and 6% below in the other.

## Reading

- **Kitsune vs dh1011.** The fixed-cost gap that decided the local comparison matters less here. Tasks take about twice
  as many requests and pages are larger, so page content outweighs tool definitions. Kitsune's larger definitions still
  cost about 109 requests × 1,673 tokens ≈ 182k of its 1,158k (an estimate that treats cached and uncached tokens
  alike). Without that difference Kitsune would be below dh1011, so kitsune#698 is still worth doing.
- **`wap-077` measures the answer's wording, not the tool.** All four servers reported the same flight (Delta, 3:30 PM
  to 6:49 PM, 6h 19m, $309) in both cohorts. The only pass, Playwright on the API key, also gave the flight number
  (`DL6387`). This matches the earlier Kitsune checks, where this task changed "on the agent's answer".
- **Playwright and mozilla pay per step.** They took 18 and 34 calls per task against 7 for the two one-tool servers,
  and each call returns a snapshot. mozilla's `wap-239` took 89 calls and 1,300k input.
- **Tool errors.**
  - mozilla: 13 of 18 were `new_page` failing with `BiDi command timeout: browsingContext.create`, once per attempt, as
    on the local fixtures. See Limits.
  - Playwright: mostly 5-second action timeouts and refs missing from the current snapshot.
  - Kitsune: three stopped scripts (a ref passed to `tab.query`, a stale ref after navigation, an element not found).
    Each cost one extra call.

## Setup

- **Matrix:** `python3 benchmark.py --execute --harness claude --arm kitsune --arm dh1011 --arm playwright --arm mozilla`.
  13 tasks × 4 arms, serial, starting arm rotating by task, 600 s timeout, the four-way prompt and rules, graded by
  WebArena-Pro Core.
- **Sites:** WebArena-Pro `42f4a076` in a Codespace (4 cores, 16 GB), container egress blocked, ports forwarded over SSH.
- **Browsers:** Playwright's Firefox 156 (Nightly build) for all four, headless, on throwaway profiles.
- **Sign-in:** Core's cookies were set before the timer started.
  - Playwright: `--storage-state`. Kitsune: its cookie API.
  - dh1011: WebDriver BiDi `storage.setCookie` on the browser the harness starts for its extension.
  - mozilla: the same, then the server attached with `--connect-existing`. Its default mode launches a fresh browser,
    which cannot be signed in beforehand. This differs from the local run, which used the default mode.
- **Interruptions:**
  - The subscription run hit the 5-hour usage limit at the 27th attempt. The remaining 26 cells ran after the reset, in
    the same order, on restarted sites. The interrupted attempt is excluded and was rerun.
  - The first start of each run stopped in site preparation before any agent ran, so those cells have no attempts.
    On the subscription run the Core helper script in `/tmp` was gone after a Codespace restart. On the API run the
    cause is unknown; the same command passed when repeated.
- **Private:** transcripts are in `runs/wap-family-13*/` and are not published.

## Limits

- One repeat per cell. The Kitsune–dh1011 order is within run-to-run variation; the ×3 and ×5 gaps are not.
- The task set holds only tasks these tools already pass. It says nothing about which tool solves harder tasks.
- mozilla's `new_page` timeout appeared in every attempt, in both launch modes. It may come from Playwright's Firefox
  build and not from the server. It costs mozilla one or two calls per attempt, a small part of its 34.
- The subscription cohort ran in two sessions about six hours apart.
