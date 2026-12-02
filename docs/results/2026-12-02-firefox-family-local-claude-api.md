# Firefox-family MCP servers on the local fixtures, `claude-api`

**2 December 2026 · 108 attempts · macOS · one repeat per cell.** Issue #158, step 3 (task cost), with a refresh of
step 1 (fixed cost). Nine MCP servers ran the 12 local fixture tasks under Claude Code (`claude-opus-5-5`, API key).

**Outcome.** Kitsune (`71e7cd0`), `dh1011/firefox-mcp`, Playwright MCP and `mozilla/firefox-mcp` passed **12/12**.
Among them, `dh1011` used the least input (228k), and Kitsune came second (336k, **+47%** vs dh1011). Playwright used
776k and mozilla 1,178k. Most of the Kitsune–dh1011 gap is fixed cost: Kitsune's tool definitions and instructions are
still 1,673 tokens larger, and they are resent on every request. The Zen-family servers and the extension servers
without a dialog, shadow-DOM or iframe path failed 2–6 tasks each.

The fixtures are near the ceiling for this model and there is one repeat per cell, so read small differences
(Kitsune vs dh1011 within a task) as noise. The large ones (×2–×13 input) are not.

[Public per-attempt metrics (CSV)](2026-12-02-firefox-family-local-claude-api.csv). Recompute with
`python3 summary.py docs/results/2026-12-02-firefox-family-local-claude-api.csv`.

## Fixed cost refresh (step 1)

The same method as the [2026-12-01 report](2026-12-01-firefox-mcp-tools-list-tokens.md), on the default branch heads
of 2026-12-02. Only Kitsune, mozilla and spaxe had changed.

| Server | Commit | Total tokens (tools + instructions) | 2026-12-01 |
| --- | --- | ---: | ---: |
| `dh1011/firefox-mcp` | `64212a5` | 904 | 904 |
| **Kitsune** | `71e7cd0` | **2,577** | 3,686 |
| `sh6drack/zen-mcp` | `76aa1e7` | 2,656 | 2,656 |
| Playwright MCP | 0.0.83 | 6,796 | 6,796 |
| `mozilla/firefox-mcp` | `a8e26ab` | 7,978 | 7,978 |
| `spaxe-dev/zen-mcp` | `c9681b2` | 8,487 | 6,704 |
| `Paxxio-Pty-Ltd/firefox-mcp` | `e7a5131` | 10,716 | 10,716 |
| `ThinkerYzu/foxmcp` | `57d39b8` | 18,975 | 18,975 |
| `JayQuan-McCleary/ZenLink-MCP` | `cf29ada` (`mcp<2` pinned) | 24,605 | did not start |

Kitsune dropped 30% with kitsune#691 (`browser_run_python` 1,816 → 857 tokens) and is now second. It is still 2.9× dh1011,
so the issue's criterion still **rejects** a fixed-cost claim.

## Task cost (step 3)

| Server | Fixed tokens | Passed | Calls | Mean calls | Tool errors | Input | Requests | Median s | Cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `dh1011/firefox-mcp` | 904 | 12/12 | 39 | 3.2 | 0 | **228k** | 51 | 10.8 | $0.36 |
| **Kitsune** | 2,577 | 12/12 | 45 | 3.8 | 1 | **336k** | 57 | 12.8 | $0.46 |
| Playwright MCP | 6,796 | 12/12 | 90 | 7.5 | 0 | 776k | 102 | 15.4 | $0.71 |
| `mozilla/firefox-mcp` | 7,978 | 12/12 | 165 | 13.8 | 12 | 1,178k | 177 | 30.6 | $0.86 |
| `Paxxio-Pty-Ltd/firefox-mcp` | 10,716 | 10/12 | 96 | 8.0 | 2 | 1,198k¹ | 104 | 16.1 | $0.84¹ |
| `spaxe-dev/zen-mcp` | 8,487 | 10/12 | 133 | 11.1 | 6 | 1,892k | 145 | 24.1 | $1.28 |
| `ZenLink-MCP` | 24,605 | 9/12 | 115 | 9.6 | 0 | 3,050k | 127 | 19.1 | $1.59 |
| `sh6drack/zen-mcp` | 2,656 | 7/12 | 158 | 13.2 | 0 | 683k | 170 | 17.7 | $0.79 |
| `ThinkerYzu/foxmcp` | 18,975 | 6/12² | 87 | 7.2 | 0 | 1,878k | 99 | 22.5 | $1.12 |

Input counts every input token, cached or not. Requests is Claude Code's `num_turns`. Cost is Claude Code's estimate;
the whole run cost about $8.

1. Paxxio's `confirm` attempt timed out at 300 s (the click blocked on the dialog), so it has no usage receipt.
   Its totals cover 11 attempts.
2. foxmcp has no click or type tool, only `content_execute_script`, and the rules forbid page evaluation. Agents
   used the script tool in all 6 passes and refused it in all 6 failures. Its score measures that conflict
   with the rules, not the server.

**The four tasks every server passed** (`preferences`, `directory`, `catalog`, `pager`):

| Server | Calls | Input | Cost |
| --- | ---: | ---: | ---: |
| dh1011 | 14 | 87k | $0.13 |
| Kitsune | 15 | 108k | $0.15 |
| sh6drack | 48 | 224k | $0.22 |
| Playwright | 33 | 287k | $0.25 |
| mozilla | 52 | 354k | $0.25 |
| Paxxio | 33 | 446k | $0.25 |
| spaxe | 41 | 570k | $0.37 |
| foxmcp | 37 | 726k | $0.46 |
| ZenLink | 41 | 1,099k | $0.46 |

**Per task, the four 12/12 servers** (calls / input):

| Task | Kitsune | dh1011 | Playwright | mozilla |
| --- | --- | --- | --- | --- |
| dispatch | 3 / 24k | 3 / 17k | 6 / 44k | 21 / 143k |
| preferences | 3 / 24k | 3 / 17k | 9 / 55k | 13 / 72k |
| directory | 6 / 39k | 5 / 26k | 8 / 65k | 13 / 98k |
| catalog | 3 / 19k | 2 / 14k | 6 / 68k | 12 / 86k |
| ticket | 4 / 31k | 3 / 18k | 7 / 66k | 15 / 110k |
| mail | 4 / 26k | 3 / 17k | 8 / 54k | 14 / 110k |
| pager | 3 / 26k | 4 / 30k | 10 / 99k | 14 / 98k |
| confirm | 2 / 18k | 2 / 12k | 5 / 63k | 9 / 83k |
| lazy | 5 / 32k | 4 / 21k | 9 / 77k | 15 / 113k |
| shadow | 6 / 48k | 3 / 17k | 6 / 53k | 11 / 84k |
| frame | 2 / 18k | 2 / 12k | 6 / 64k | 11 / 71k |
| wizard | 4 / 31k | 5 / 27k | 10 / 67k | 17 / 111k |

## Reading

- **Kitsune vs dh1011.** Both servers use one do-many-steps tool, and both need about 3–4 calls per task. Kitsune made 6
  more calls and 6 more requests over 12 tasks, half of them in `shadow` (6 vs 3 calls, 48k vs 17k). The rest of the
  gap is per request. At 57 requests × 1,673 extra fixed tokens, about 95k of the 108k difference comes from the larger
  tool definitions (an estimate: it treats cached and uncached tokens alike). With dh1011's fixed cost, Kitsune would be
  within about 6% of it.
- **Many small tools cost more per task than they save in definitions.** sh6drack has nearly the same fixed cost as
  Kitsune (2,656), but took 13.2 calls per attempt and 2× Kitsune's input, and still failed 5 tasks. mozilla and
  Playwright pass everything at 2–3.5× Kitsune's input.
- **Where the others fail:**
  - `confirm()` dialogs: Paxxio (timeout), sh6drack, spaxe, ZenLink.
  - The iframe widget (`frame`): Paxxio, sh6drack, spaxe, ZenLink.
  - Shadow DOM: sh6drack, ZenLink.
  - sh6drack's clicks submitted nothing in `lazy` and `wizard`.
- **Tool errors.** All 12 of mozilla's were `new_page` failing with `BiDi command timeout: browsingContext.create`,
  once per attempt. The agent then used the existing tab. This may come from this setup (headless Playwright Nightly
  build) rather than the server, and it adds about one call per attempt to mozilla's count. Kitsune's one error was the
  agent calling `browser__browser_run_python` without the `mcp__` prefix.

## Kitsune leads from the transcripts

All 12 Kitsune attempts passed; these are costs, not failures. Each is filed in the Kitsune repository.

| Issue | Lead | Evidence in this run |
| --- | --- | --- |
| [kitsune#698](https://github.com/junyeong-nero/kitsune/issues/698) | Fixed cost is still most of the gap to dh1011 | 2,577 vs 904 tokens on each of 57 requests. The five helper tools and the instructions (about 1,270 tokens) now cost more than `browser_run_python` (857). Three of the helpers were never called. |
| [kitsune#699](https://github.com/junyeong-nero/kitsune/issues/699) | `tab.snapshot()` leaves out visible text by default; `browser_tabs new` and action results include it | `shadow`: the click result showed the new "Selected: …" text, the next `tab.snapshot()` did not, and the agent spent 3 more calls confirming it (6 calls, 48k vs dh1011's 3 calls, 17k). `directory`: one extra read for the same reason. Reproduced on `71e7cd0`. |
| [kitsune#700](https://github.com/junyeong-nero/kitsune/issues/700) | `browser_take_screenshot` cannot reach a tab a script opened | `shadow`: the tab came from `browser.new_tab()` in a script, so the screenshot showed the viewed tab (`about:blank`). The tool has no `tab_id`. |
| [kitsune#701](https://github.com/junyeong-nero/kitsune/issues/701) | `browser_tabs new` does not say it returns a snapshot | 7 of 12 attempts opened the fixture with `browser_tabs new`; 3 of them took the same snapshot again in the next script (2 in the same turn). The other 5 used `browser.new_tab()` in a script. Calls per attempt were the same either way (3.7 vs 3.8, on different tasks). |

Not filed:

- 8 of 36 scripts still add `time.sleep` after an action, 0.5–2 s each. It costs seconds, not tokens.
- The `operations` list was 26% of script result characters (4,645 of 17,814). These pages are small, so the share is
  higher than on real sites (kitsune#617).

## Setup

- **Matrix:** `python3 local.py --execute --harness claude-api --allow-api-billing --arm …` for all nine arms. 12 tasks × 9
  arms, serial, with the starting arm rotating by task. 300 s timeout, the local track's rules and prompt, and grading on
  the fixture server's submissions.
- **Browsers:** every Firefox arm used Playwright's Firefox 156 (Nightly build), which Kitsune and Playwright MCP already
  use. The Zen-only servers (sh6drack, spaxe, ZenLink) ran in Zen 1.25b. All browsers were headless on throwaway
  profiles.
- **How each server reached its browser** (`local-tasks/family.py`, `local-tasks/gecko.mjs`):
  - Extensions were installed temporarily over WebDriver BiDi.
  - dh1011 was paired by clicking Allow in its popup, as its own e2e tests do.
  - Paxxio's native messaging host was registered for the attempt only.
  - foxmcp ran as a `--single-instance` shared server.
  - spaxe ran with policy mode `normal`, because the default `restricted` mode allows no browser launch, and without
    the one-time consent card.
  - ZenLink ran with `mcp<2` pinned.
- **Defaults otherwise:** each server ran with its README's default options and tool set.
- **Private:** transcripts are in `runs/family-step3/` and are not published.

## Limits

- One repeat per cell. A rerun can move a task by a few calls; the totals and the pass/fail pattern are the evidence.
- The Zen arms ran in a different browser (Zen 1.25b) from the Firefox arms (156 Nightly).
- Twelve synthetic fixtures: real sites have larger pages, so read cost (step 2) could change the order between
  servers that pass.
