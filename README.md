# Kitsune browser benchmark

The main benchmark runs on [WebArena-Pro](https://github.com/McGill-NLP/webarena-pro) (36 tasks). A separate
[MiniWoB++ pilot](docs/pilots.md) (36 tasks with `--all-tasks`) tests individual interactions and visual tasks.
The two 36-task tracks are paired in size but reported separately; the matrix and results below are WebArena-Pro only.

| | |
| --- | --- |
| **Tools (arms)** | Four-way: Aside CLI REPL · EgoLite CLI · Playwright MCP · Kitsune MCP. DevTools & other Firefox MCP servers: Chrome DevTools MCP · `mozilla/firefox-mcp` · `dh1011/firefox-mcp` |
| **Agent** | Pi (`pi --mode json`) on `claude-opus-5-5` (override with `--model provider/id[:thinking]`) |
| **Tasks** | 36 WebArena-Pro tasks, a sample stratified over 18 sites (28 test, 8 dev), extending the 2026-12-03 20-task set |
| **Total** | 36 × 7 = **252 attempts** on macOS; 36 × 5 = **180** on Windows or Linux (no Aside or EgoLite) |
| **Hosts** | Agent host: macOS, Windows or Linux. Site host: Linux with Docker |

Attempts run serially and the starting arm rotates by task. Codex is not in the matrix. The separate local fixture
track (12 loopback pages) was retired on 2026-12-02: every capable tool passed all of it. Results before 2026-12-04
use the earlier 26-task set or 13 tasks of it, which stopped separating tools ([why](docs/running.md)).

## How to run

Read the [running guide](docs/running.md) first: it covers setup, billing guards, output handling and measurement rules.

```sh
python3 benchmark.py                                       # print the plan; no model, browser or site access
python3 benchmark.py --execute                             # run with default model (claude-opus-5-5)
python3 benchmark.py --execute --model anthropic/claude-opus-5-5:high  # override model / thinking level
```

Execution needs an agent host, a site host and a few environment variables: see [setup](docs/running.md#setup), and
[Windows](docs/running.md#windows-agent-host) for a Windows agent host. `--arm`, `--task` and `--harness` select a subset.

Offline tests: `python3 -m unittest discover -s tests -v`. Grading tests need Core:
`"$BENCH_WAP_CORE/.venv/bin/python" -m unittest tests.test_wap_core -v`.

## Results

### Six arms on Pi (`antigravity-gemini-4-neon:high`), 18 tasks on 16 sites (latest)

[2026-12-21](docs/results/2026-12-21-webarena-pro-six-arm-pi-neon-high.md), 108 attempts across two same-day runs on
`pi 1.10.0` with `google/antigravity-gemini-4-neon:high` (`kitsune` `main (8f8841e)`, `egolite` `0.6.5.39`, Chrome
`160.0.8195.44`, and the same pins for the remaining arms) on local Colima (`wap-057` and `wap-171` excluded for arm64
Rosetta PHP segfaults).

[![WebArena-Pro, 18 tasks on 16 sites, Pi + antigravity-gemini-4-neon:high. MCP servers: Kitsune main (8f8841e) 10/18 (0 TO), 415k mean input and 20.4 calls; Chrome DevTools 9/18 (1 TO), 2,582k, 43.2; Playwright MCP 8/18 (2 TO), 2,358k, 54.5; mozilla/firefox-mcp 6/18 (8 TO), 1,965k, 71.8. Agentic browsers: Aside 8/17 (0 TO), 674k, 20.8; EgoLite 9/18 (1 TO), 891k, 20.1.](docs/assets/2026-12-21-webarena-pro-grouped.svg)](docs/results/2026-12-21-webarena-pro-six-arm-pi-neon-high.md)

| Tool | Passed (Neon `med → high`) | Timeouts | Mean calls | Mean input | Input, 17 common tasks |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Kitsune MCP `main (8f8841e)`** | 10/18 → **10/18** | **0** | 20.4 | **415k** | **7,351k (1.00×)** |
| EgoLite `0.6.5.39` | 10/18 → 9/18 | 1 | **20.1** | 891k | 15,464k (2.10×) |
| Chrome DevTools MCP `1.16.0` | 9/18 → 9/18 | 1 | 43.2 | 2,582k | 45,436k (6.18×) |
| Aside `2.26.1213` | 8/17 → 8/17 | **0** | 20.8 | 674k | 11,454k (1.56×) |
| Playwright MCP `0.0.87` | 9/18 → 8/18 | 2 | 54.5 | 2,358k | 41,957k (5.71×) |
| `mozilla/firefox-mcp` `0.11.2` (`cd3bc80`) | 7/18 → 6/18 | 8 | 71.8 | 1,965k | 34,258k (4.66×) |

- **Kitsune `main (8f8841e)` led under Neon `high`:** **10/18 passed** with **0 timeouts** (alone in first), lowest
  cache-inclusive input (**415k/attempt**, **1,067k** uncached), and fastest median agent time (**177.0 s**).
- **Cache-inclusive input split held ([#191](https://github.com/junyeong-nero/kitsune-benchmark/issues/191)):**
  Code-execution arms averaged 20.1–20.8 calls and 415k–891k cache-inclusive input (`input + cacheWrite + cacheRead`,
  not billed dollar cost). The other three MCP servers acted strictly single-action (Playwright MCP made **0**
  `browser_run_code_unsafe` calls on Neon `high`) and used **4.66×–6.18×** Kitsune's input on the 17 common tasks
  (**4.71×–6.82×** on the 5 tasks every arm passed; `mozilla` is a lower bound due to 8 timeouts).
- **Thinking `medium → high` increased tokens and timeouts across all arms:** calls rose 1.16×–1.49×, cache-inclusive
  input 1.61×–2.29× (1.31× on `mozilla` due to 8 timeouts), output 1.36×–2.11× (~1.58× more `reasoningTokens`/turn),
  and total timeouts jumped from **5 → 12** under the 600 s budget. Only Kitsune (`10/18`, 0 TO) and Aside (`8/17`,
  0 TO) had zero timeouts.
- **Policy compliance ([#190](https://github.com/junyeong-nero/kitsune-benchmark/issues/190), [#208](https://github.com/junyeong-nero/kitsune-benchmark/issues/208)):**
  **0/107** graded cells flagged across all six arms (`policy_review_required: false`).
- **Timeout accounting & exclusions:** Timeout cells include Pi `partial_stream` usage up to the 600 s cutoff
  (excluding them: EgoLite 831k across 17, Chrome DevTools 2,401k across 17, Playwright 2,083k across 16, mozilla 800k
  across 10). `wap-057` and `wap-171` are excluded, and Aside's `wap-227` failed `sign_in`.

### Six arms on Pi (`claude-opus-5-5`), 18 tasks on 16 sites

[2026-12-16](docs/results/2026-12-16-webarena-pro-six-arm-pi-opus.md), 108 attempts in one run: the Neon matrix below
again with the same tool pins, on `pi 1.10.0` with `claude-pro-max-native/claude-opus-5-5` (thinking `medium`), to see
whether its pattern holds on another model.

[![WebArena-Pro, 18 tasks on 16 sites, Pi + claude-opus-5-5. MCP servers: Kitsune 10/18, 222k input and 14.8 calls per attempt; Chrome DevTools 10/18, 975k, 42.7; Playwright MCP 10/18, 952k, 37.1; mozilla/firefox-mcp 9/18, 3,417k, 114.6. Agentic browsers: Aside 8/17, 234k, 12.8; EgoLite 9/18, 325k, 14.2.](docs/assets/2026-12-16-webarena-pro-grouped.svg)](docs/results/2026-12-16-webarena-pro-six-arm-pi-opus.md)

| Tool | Passed (Neon → Opus) | Timeouts | Mean calls | Mean input | Input, 17 common tasks |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Kitsune MCP `0.9.1` (`851b0d4`)** | 10/18 → **10/18** | **0** | 14.8 | **222k** | **3,933k (1.00×)** |
| Chrome DevTools MCP `1.16.0` | 9/18 → **10/18** | **0** | 42.7 | 975k | 17,060k (4.34×) |
| Playwright MCP `0.0.87` | 9/18 → **10/18** | 1 | 37.1 | 952k | 16,386k (4.17×) |
| EgoLite `0.6.4.33` | 10/18 → 9/18 | 1 | 14.2 | 325k | 5,717k (1.45×) |
| `mozilla/firefox-mcp` `0.11.2` (`cd3bc80`) | 7/18 → 9/18 | 1 | 114.6 | 3,417k | 60,236k (15.32×) |
| Aside `2.26.1213` | 8/17 → 8/17 | **0** | **12.8** | 234k | 3,974k (1.01×) |

- **The cache-inclusive input split held (execution modes differed; [#191](https://github.com/junyeong-nero/kitsune-benchmark/issues/191)):**
  - Code-execution tools (Kitsune, Aside, EgoLite) averaged 12.8–14.8 calls and 222k–325k cache-inclusive input per
    attempt (`input + cacheWrite + cacheRead`, not billed dollar cost).
  - Single-action MCP servers: Chrome DevTools MCP averaged 42.7 calls and 975k cache-inclusive input (4.34× Kitsune on
    the 17 common tasks), and `mozilla/firefox-mcp` averaged 114.6 calls and 3,417k (15.32×).
  - Mixed-execution MCP server: Playwright MCP averaged 37.1 calls and 952k cache-inclusive input (4.17× Kitsune on the
    17 common tasks), requesting `browser_run_code_unsafe` **92 times across 8 of 18 attempts** (out of 668 total calls;
    vs **0** on Neon), including loops and multi-action batches (e.g. `wap-042`, `wap-150`, `wap-151`, `wap-204`). Tool
    calls are not equivalent units of work across arms or models; a strictly single-action Playwright MCP cohort should
    be run as a distinct configuration with code execution disabled. Running Playwright code is not itself proof of page
    evaluation (tracked separately under [#190](https://github.com/junyeong-nero/kitsune-benchmark/issues/190); see also
    `junyeong-nero/kitsune#772` for Kitsune-repo assets).
  - Across the three non-Kitsune MCP servers, cache-inclusive input was **4.2×–15.3×** Kitsune on the 17 common tasks
    and **3.5×–6.4×** on the 5 tasks every arm passed on both models (provider token counters, not billed dollar cost).
- **Pass rate converged:** 16 of 18 tasks passed or failed on every arm (Neon: 13). Kitsune kept the same 10 passes
  with 0 timeouts.
  - `wap-204` (Penpot) passed on five arms; this is consistent with model or execution-strategy differences, though one
    repeat per cell does not isolate the model as the sole cause.
  - `wap-193` (Notion) failed on every arm.
- **`mozilla/firefox-mcp` gained passes but more than doubled its cache-inclusive input:** 114.6 calls and 3,417k input
  per attempt, with 261 tool errors (12.7%).
- **Policy-compliance audit ([#190](https://github.com/junyeong-nero/kitsune-benchmark/issues/190)):** Matching
  `tool_execution_start` and `tool_execution_end` by `toolCallId` found at least **13 successful Opus tool calls
  containing page evaluation across 10 cells** — Aside 4 (`wap-096`, `wap-247`), EgoLite 1 (`wap-096`), Playwright MCP
  4 (`wap-001`, `wap-003`, `wap-151`), and `mozilla/firefox-mcp` 4 (`wap-001`, `wap-003`, `wap-142`, `wap-261`). Two
  affected cells passed: Playwright MCP `wap-151` (`evaluateAll`, calls 27 and 31) and `mozilla/firefox-mcp` `wap-142`
  (`evaluate_script`, call 14). This does not prove those passes depended on page evaluation; raw grades above are
  preserved unchanged, and affected cells should be rerun or separated before drawing policy-compliant rankings.
- **Timeout accounting & exclusions:** as on Neon. Timeout cells (EgoLite, Playwright and mozilla, one each) include Pi
  `partial_stream` usage. `wap-057` and `wap-171` are excluded, and Aside's `wap-227` failed `sign_in`.

### Six arms on Pi (`antigravity-gemini-4-neon`), 18 tasks on 16 sites

[2026-12-15](docs/results/2026-12-15-webarena-pro-six-arm-pi-neon.md), 108 attempts across two days (`kitsune` 0.9.1
`851b0d4` on [2026-12-14](docs/results/2026-12-14-kitsune-0.9.1-pi-neon.md); five updated arms on 2026-12-15),
`pi 1.10.0` with `google/antigravity-gemini-4-neon` on local Colima (`wap-057` and `wap-171` excluded for arm64
Rosetta PHP segfaults).

[![WebArena-Pro, 18 tasks on 16 sites, Pi + antigravity-gemini-4-neon. MCP servers: Kitsune 10/18, 215k input and 17.0 calls per attempt; Chrome DevTools 9/18, 1,428k, 33.6; Playwright MCP 9/18, 1,460k, 44.1; mozilla/firefox-mcp 7/18, 1,501k, 62.1. Agentic browsers: Aside 8/17, 294k, 13.9; EgoLite 10/18, 547k, 17.4.](docs/assets/2026-12-15-webarena-pro-grouped.svg)](docs/results/2026-12-15-webarena-pro-six-arm-pi-neon.md)

| Tool | Passed | Timeouts | Mean calls | Mean input | Input, 17 common tasks |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Kitsune MCP `0.9.1` (`851b0d4`)** | **10/18** | **0** | 17.0 | **215k** | **3,795k (1.00×)** |
| EgoLite `0.6.4.33` | **10/18** | **0** | 17.4 | 547k | 9,640k (2.54×) |
| Aside `2.26.1213` | 8/17 | **0** | **13.9** | 294k | 4,996k (1.32×) |
| Chrome DevTools MCP `1.16.0` | 9/18 | **0** | 33.6 | 1,428k | 24,771k (6.53×) |
| Playwright MCP `0.0.87` | 9/18 | 1 | 44.1 | 1,460k | 25,853k (6.81×) |
| `mozilla/firefox-mcp` `0.11.2` (`cd3bc80`) | 7/18 | 4 | 62.1 | 1,501k | 26,000k (6.85×) |

- **Pass rate:** Kitsune and EgoLite tied at 10/18 with 0 timeouts. Only Kitsune (26 calls, 465k) and Playwright MCP
  (79 calls, 3,434k) passed `wap-204` (Penpot canvas), reversing Kitsune `0.9.0`'s 0-score on 2026-12-04. Only EgoLite
  passed `wap-193` (Notion). One repeat per cell does not isolate tool capability from model or strategy variance.
- **Cache-inclusive input & calls ([#191](https://github.com/junyeong-nero/kitsune-benchmark/issues/191)):**
  Code-execution tools averaged 13.9–17.4 calls/task and 215k–547k cache-inclusive input/attempt (`input + cacheWrite +
  cacheRead`, not billed dollar cost). The other three MCP servers averaged 33.6–62.1 calls and 1,428k–1,501k
  cache-inclusive input (**6.5×–6.9×** Kitsune on the 17 common tasks; **3.3×–5.1×** on the 5 tasks every arm passed)
  and acted strictly single-action on Neon: Playwright MCP made **0** `browser_run_code_unsafe` calls on Neon (unlike
  92 calls on Opus). Tool calls are not equivalent units across code-execution and single-action arms. Chrome DevTools
  MCP had the lowest tool-error rate (1.0%) but the largest per-call cache-inclusive input (42.5k vs Kitsune's 12.6k).
- **Timeout accounting & exclusions:** Timeout cells (Playwright 1, mozilla 4) include Pi `partial_stream` usage up to
  the 600 s cutoff (excluding them: Playwright 1,220k across 17 cells, mozilla 1,168k across 14). Aside excludes
  `wap-227` (`sign_in` failure from a shared `localhost` cookie).

### Six arms on Claude Code, 20 tasks on 18 sites (2026-12-04)

[2026-12-04](docs/results/2026-12-04-webarena-pro-six-arm-claude.md), the first run of the 20-task set, `claude`
subscription, 120 attempts. Kitsune is `1104bad`, the 0.9.0 release.

[![WebArena-Pro, 20 tasks on 18 sites, 2026-12-04. MCP servers: Kitsune 10/20, 209k input and 13.4 calls per attempt; Playwright MCP 10/20, 649k, 37.3; mozilla/firefox-mcp 11/20, 1,421k, 76.4. Agentic browsers, the same run: Aside 9/19, 319k, 14.9; EgoLite 12/20, 532k, 17.8.](docs/assets/2026-12-04-webarena-pro-grouped.svg)](docs/results/2026-12-04-webarena-pro-six-arm-claude.md)

The figure's input and calls leave out `wap-247` for every arm, because four arms timed out on it and a timeout has
no usage receipt. `dh1011/firefox-mcp` is in the table below and in the report, not in the figure.

| Tool | Passed | Mean calls | Input, the 9 tasks every arm passed |
| --- | ---: | ---: | ---: |
| EgoLite 0.6.4 | 12/20 | 17.9 | 4,368k |
| `mozilla/firefox-mcp` `a8e26ab` | 11/20 | 74.4 | 15,880k |
| Kitsune MCP `1104bad` | 10/20 | 13.7 | 1,427k |
| `dh1011/firefox-mcp` `64212a5` | 10/20 | 17.5 | 2,218k |
| Playwright MCP 0.0.83 | 10/20 | 36.5 | 6,800k |
| Aside 1.26 | 9/19 | 14.6 | 2,678k |

- **Pass rate does not rank the tools.** Nine tasks passed on every arm and eight on none, so 17 of 20 gave the same
  result everywhere.
- **One task separated tools: `wap-204`, drawing on Penpot's canvas.** mozilla and EgoLite passed it; Playwright MCP
  and Aside reached 0.67. Kitsune and dh1011 scored 0, because Penpot rejects their synthetic pointer events.
- **One other split was not about the tool:** on `wap-193` all six built the two tables and only EgoLite's kind was
  accepted. Kitsune's `wap-079` pass, first reported as 11/20, came from a grading defect
  ([#170](https://github.com/junyeong-nero/kitsune-benchmark/issues/170)); no arm booked the flight.
- **Three tasks are ambiguous** ([#179](https://github.com/junyeong-nero/kitsune-benchmark/issues/179)): `wap-079`
  asks to choose a flight but is graded on a booking, and `wap-128` and `wap-171` leave a database or folder choice
  that flipped between repeats of one Kitsune build. Without them, passes are EgoLite 11/17, mozilla 10/17, Kitsune,
  dh1011 and Playwright MCP 9/17, Aside 8/16.
- **Cost separates them.** On the nine common passes Kitsune used 64% of dh1011's input, 53% of Aside's, 33% of
  EgoLite's, 21% of Playwright MCP's and 9% of mozilla's. One repeat: the Kitsune–dh1011 order is provisional.
- **Aside and EgoLite ran under different conditions**: their own Chromium apps, one existing profile shared by all 18
  sites, and a Korean UI on two sites. One Aside cell is excluded because the harness could not sign it in.

### Four Firefox MCP servers, 13 tasks (history)

[2026-12-03](docs/results/2026-12-03-webarena-pro-four-arm-claude.md), 13 tasks, `claude` subscription, 52 attempts.
Kitsune is main `571ca21`, the 0.9.0 release code. Aside and EgoLite were not in this run.

[![WebArena-Pro, 13 tasks. MCP servers, 2026-12-03: Kitsune 12/13, 86k input and 8.1 calls per attempt; Playwright MCP 13/13, 239k, 16.4; mozilla/firefox-mcp 12/13, 411k, 32.8. Agentic browsers, the same 13 tasks from the 2026-11-20 run: Aside 12/13, 227k, 11.6; EgoLite 12/13, 176k, 7.8.](docs/assets/2026-12-03-webarena-pro-grouped.svg)](docs/results/2026-12-03-webarena-pro-four-arm-claude.md)

The figure shows three of this run's servers, then Aside and EgoLite on the same 13 tasks taken from the
[2026-11-20 run](docs/results/2026-11-20-webarena-pro-four-way.md) (`claude` subscription, `claude-opus-5-5`). Both
runs count calls and input the same way; for Aside and EgoLite a call is one CLI command running a JavaScript snippet.
`dh1011/firefox-mcp` appears only in the table below and in the
[report](docs/results/2026-12-03-webarena-pro-four-arm-claude.md), whose own figure shows all four servers.

| Tool | Passed | Mean calls | Input, 13 tasks | Fixed tokens |
| --- | ---: | ---: | ---: | ---: |
| `dh1011/firefox-mcp` `64212a5` | 13/13 | 6.9 | 1,061k | 904 |
| Kitsune MCP `571ca21` | 12/13 | 8.1 | 1,113k | 1,500 |
| Playwright MCP 0.0.83 | 13/13 | 16.4 | 3,112k | 6,796 |
| `mozilla/firefox-mcp` `a8e26ab` | 12/13 | 32.8 | 5,338k | 7,978 |

Pass rate does not separate them. Both misses are `wap-077`, where all four reported the same flight and only some
answers included its number. Cost separates the two small-surface servers from the other two:

- Kitsune used 5% more input than dh1011, which is within the run-to-run variation.
- Playwright MCP used 2.8× Kitsune's input, and mozilla 4.8×.
- Against 2026-12-02, Kitsune's fixed cost fell from 2,577 to 1,500 tokens, but its total input fell only 4%.

One mozilla cell was rerun after the site failed mid-attempt.

### Four-way, WebArena-Pro (history)

The last full run (2026-11-20) predates the current matrix: it compared Claude Code (subscription) with Codex.

[![WebArena-Pro four-way result](docs/assets/2026-11-20-webarena-pro-four-way.svg)](docs/results/2026-11-20-webarena-pro-four-way.md)

| Tool | Claude Code passes /26 | Codex passes /26 | Mean input per attempt (Claude / Codex) | Mean tool calls (Claude / Codex) |
| --- | ---: | ---: | ---: | ---: |
| Kitsune MCP | 13 | 12 | 283k / 414k | 14.0 / 15.8 |
| Playwright MCP | 13 | 12 | 660k / 809k | 29.8 / 35.1 |
| Aside CLI | 12 | 12 | 463k / 512k | 16.1 / 15.6 |
| EgoLite CLI | 12 | 12 | 360k / 622k | 12.8 / 17.5 |

Kitsune and Playwright passed the same tasks under each model. On the 12 tasks every tool solved, Kitsune used
39% (Claude) and 87% (Codex) of Playwright's input; this is not a general success-rate or latency advantage.

[Kitsune v0.8.2 release check](docs/results/2026-11-23-kitsune-0.8.2-claude-api.md) (2026-11-23, Kitsune arm
only, `claude-api`): 12/26 vs 13/26 on 2026-11-20. Only `wap-077` changed, and input and calls were within 1–2%: no
material change.

[Kitsune main `c7149a8` check](docs/results/2026-11-24-kitsune-main-c7149a8-claude-api.md) (2026-11-24, Kitsune arm only,
`claude-api`), after the #613–#619 fixes: 13/26. Only `wap-077` changed (the agent's reading); input fell 18% and tool errors
fell from 15 to 7. Transcript review filed [Kitsune #627–#635](https://github.com/junyeong-nero/kitsune/issues/627).

[Kitsune main `2ce7360` check](docs/results/2026-11-25-kitsune-main-2ce7360-claude-api.md) (2026-11-25, Kitsune arm only,
`claude-api`), after the #627–#635 fixes: 12/26. Only `wap-077` changed (the agent's answer); input fell 11%, tool calls 7% and
median time 14%, and tool errors rose from 7 to 12. Transcript review filed [Kitsune #648–#656](https://github.com/junyeong-nero/kitsune/issues/648).

[Kitsune main `0a8ada9` check](docs/results/2026-11-25-kitsune-main-0a8ada9-claude-api.md) (2026-11-25, Kitsune arm only,
`claude-api`), the v0.8.3 candidate, after the #648–#656 fixes: 13/26. Only `wap-077` changed (the agent's answer); input, calls
and time were within 3% of the `2ce7360` run on the common passes. Against v0.8.2, input is down 29% and calls 15%. Transcript
review filed [Kitsune #666–#670](https://github.com/junyeong-nero/kitsune/issues/666).

[Kitsune main `4e3f6c1` check](docs/results/2026-11-26-kitsune-main-4e3f6c1-claude-api.md) (2026-11-26, Kitsune arm only,
`claude-api`), after the #666–#670 fixes: 12/26. Only `wap-077` changed (the agent's answer); input fell 7%, tool calls 8% and
tool errors from 13 to 6. Transcript review filed
[Kitsune #678–#686](https://github.com/junyeong-nero/kitsune/issues/678).

### Firefox MCP servers (history)

[WebArena-Pro, 13 tasks](docs/results/2026-12-02-webarena-pro-firefox-family.md) (2026-12-02, `claude` subscription,
Kitsune `71e7cd0`, run with four arms):

| Tool | Passed | Mean calls | Input, 13 tasks |
| --- | ---: | ---: | ---: |
| `dh1011/firefox-mcp` | 12/13 | 6.8 | 1,112k |
| Kitsune MCP | 12/13 | 7.4 | 1,158k |
| Playwright MCP | 12/13 | 18.2 | 3,367k |
| `mozilla/firefox-mcp` | 12/13 | 34.3 | 5,411k |

All four failed the same task with the same answer, so only cost separates them; Kitsune and dh1011 are within
run-to-run variation. Fixed cost of nine servers' tool definitions:
[2026-12-01](docs/results/2026-12-01-firefox-mcp-tools-list-tokens.md).

[Kitsune main `5c0771a`](docs/results/2026-12-03-kitsune-main-5c0771a-claude.md) (2026-12-03, Kitsune arm only,
`claude`), after kitsune#698, #699 and #701: 11/13. The new failure, `wap-230`, came from the agent's answer (a
trailing period in the subject) and did not recur: 3/3 in three repeats, as for `71e7cd0`. The first request is about
1,100 tokens smaller, but 107 calls vs 96 left input level (1,163k vs 1,158k).

### Local fixtures (retired)

[First full run](docs/results/2026-11-23-local-windows.md) (2026-11-23, Windows 11, Claude Code `claude` subscription,
Kitsune `c957c5f`):

| Tool | Passed | Mean calls | Mean input per attempt | Tool errors | Median seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kitsune MCP | 12/12 | 3.3 | 32.5k | 0 | 16.0 |
| Playwright MCP | 12/12 | 7.3 | 65.7k | 0 | 18.6 |

No Windows-specific bug: every Kitsune bridge command succeeded and no browser or bridge process outlived its attempt.
The fixtures are near the ceiling for this model, so this is a compatibility check, not a tool ranking.

[Kitsune main `5c0771a` vs `71e7cd0`](docs/results/2026-12-03-kitsune-local-claude-subscription.md) (2026-12-03, one-off
check at `9bc786b`, Kitsune arm only, `claude`): both 12/12; main used 19% less input (285k vs 351k) and 39 calls vs 41,
mostly from the smaller fixed cost (kitsune#698).

## Docs

- [Running guide](docs/running.md)
- [Result reports](docs/results/README.md)
- [Documentation index](docs/README.md), including the [archive](docs/archive/README.md) of reports from retired harnesses
