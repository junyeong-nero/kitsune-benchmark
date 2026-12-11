# Six arms on the 20-task WebArena-Pro set: Kitsune 0.9.0 (`1104bad`)

**3–4 December 2026 · 120 attempts (`claude` subscription) · one repeat per cell.** First run of the
[20-task set](../running.md) sampled over 18 sites, with all six arms: Kitsune (`1104bad`, the 0.9.0 release),
`dh1011/firefox-mcp`, Playwright MCP, `mozilla/firefox-mcp`, Aside and EgoLite, under Claude Code (`claude-opus-5-5`).

![WebArena-Pro, 20 tasks on 18 sites, 120 attempts, Claude Code. Passed: Kitsune 10/20, Playwright MCP 10/20, mozilla/firefox-mcp 11/20, Aside 9/19, EgoLite 12/20. Mean input tokens per attempt without wap-247: Kitsune 209k, Playwright MCP 649k, mozilla 1,421k, Aside 319k, EgoLite 532k.](../assets/2026-12-04-webarena-pro-grouped.svg)

The figure leaves out `dh1011/firefox-mcp` (in the tables below) and, for input and calls, `wap-247`.

**Corrected on 2026-12-10: Kitsune 10/20, not 11/20.** Its `wap-079` pass came from a grading defect
([#170](https://github.com/junyeong-nero/kitsune-benchmark/issues/170)), not from a booking. The harness gave Core the
agent's answer as its last action, and a fallback check matched `(?i)select` against "preselected" in Kitsune's answer.
The grader now accepts only backend and answer checks. Re-grading the stored rubric results of this run changes no
other cell, and `wap-079` failed on every arm.

**Outcome.**

- **Passes are between 9 and 12 of 20 and do not rank the tools.** Nine tasks passed on every arm and eight on none.
  Of the three that split, one is a real tool difference (`wap-204`, drawing in Penpot), one turned on the agent's
  approach with the same result on screen, and one was a sign-in failure of the harness.
- **Cost separates them, as before.** On the nine tasks every arm passed, Kitsune used the least input (1,427k),
  then dh1011 (2,218k), Aside (2,678k), EgoLite (4,368k), Playwright MCP (6,800k) and mozilla (15,880k).
- **The new set is not saturated, but it is not discriminating either:** 17 of 20 tasks gave the same result on
  every arm.
- **Three tasks are ambiguous** (`wap-079`, `wap-128`, `wap-171`; see Reading): without them, passes are EgoLite 11/17,
  mozilla 10/17, Kitsune, dh1011 and Playwright MCP 9/17, Aside 8/16.

[Public per-attempt metrics (CSV)](2026-12-04-webarena-pro-six-arm-claude.csv). Recompute with
`python3 summary.py docs/results/2026-12-04-webarena-pro-six-arm-claude.csv`.

## Results

| Arm | Passed | Mean score | Calls | Mean calls | Tool errors | Input | Timeouts | Median s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EgoLite 0.6.4 | 12/20 | 0.67 | 357 | 17.9 | 41 | 10,598k | 0 | 82 |
| `mozilla/firefox-mcp` `a8e26ab` | 11/20 | 0.62 | 1,488 | 74.4 | 106 | 27,652k | 0 | 80 |
| **Kitsune** `1104bad` | 10/20 | 0.53 | 274 | 13.7 | 23 | 3,980k¹ | 1 | 74 |
| `dh1011/firefox-mcp` `64212a5` | 10/20 | 0.53 | 350 | 17.5 | 57 | 6,331k¹ | 1 | 54 |
| Playwright MCP 0.0.83 | 10/20 | 0.57 | 731 | 36.5 | 34 | 12,337k¹ | 1 | 58 |
| Aside 1.26 | 9/19² | 0.52 | 292 | 14.6 | 57 | 5,783k¹ | 1 | 75 |

Input counts every input token, cached or not. Mean score is the mean rubric score; a partial score is not a pass.

1. A 600-second timeout leaves no usage receipt, so these totals cover 19 attempts (all four timeouts are `wap-247`).
2. `wap-227` on Aside is excluded: the harness could not sign Aside in to Peppermint (see Setup problems). Its
   score, calls and input are still in the row's other columns.

**The nine tasks every arm passed:**

| Arm | Calls | Input | Requests |
| --- | ---: | ---: | ---: |
| Kitsune | 105 | 1,427k | 114 |
| dh1011 | 133 | 2,218k | 142 |
| Aside | 125 | 2,678k | 134 |
| EgoLite | 138 | 4,368k | 147 |
| Playwright MCP | 393 | 6,800k | 402 |
| mozilla | 844 | 15,880k | 853 |

**Per task** (P pass, F fail, T timeout; calls / input):

| Task | Site | Kitsune | dh1011 | Playwright | mozilla | EgoLite | Aside |
| --- | --- | --- | --- | --- | --- | --- | --- |
| wap-001 | acidwave | F 22 / 534k | F 47 / 1,369k | F 34 / 673k | F 70 / 1,263k | F 28 / 733k | F 14 / 216k |
| wap-003 | acidwave | F 5 / 42k | F 7 / 56k | F 63 / 910k | F 49 / 669k | F 12 / 257k | F 9 / 134k |
| wap-042 | erp-next | P 25 / 462k | P 29 / 585k | P 60 / 1,059k | P 144 / 3,100k | P 25 / 575k | P 43 / 1,231k |
| wap-057 | firefly | P 4 / 36k | P 3 / 38k | P 25 / 497k | P 23 / 138k | P 3 / 70k | P 3 / 48k |
| wap-079 | flight-search | F 15 / 171k | F 14 / 170k | F 32 / 394k | F 42 / 520k | F 21 / 523k | F 14 / 276k |
| wap-096 | jobportal | F 10 / 155k | F 18 / 302k | F 31 / 706k | F 88 / 1,653k | F 18 / 563k | F 16 / 304k |
| wap-099 | mattermost | F 12 / 138k | F 8 / 59k | F 11 / 111k | F 37 / 392k | F 7 / 145k | F 8 / 112k |
| wap-128 | metabase | P 9 / 87k | P 12 / 165k | P 16 / 255k | P 25 / 269k | P 12 / 270k | P 10 / 168k |
| wap-142 | minerva-lite | P 11 / 114k | P 10 / 123k | P 20 / 415k | P 33 / 373k | P 9 / 220k | P 11 / 163k |
| wap-150 | mydrive | P 19 / 279k | P 41 / 865k | P 184 / 3,390k | P 231 / 2,373k | P 49 / 2,260k | P 17 / 312k |
| wap-151 | mydrive | P 20 / 254k | P 25 / 334k | P 49 / 737k | P 282 / 8,257k | P 24 / 612k | P 12 / 229k |
| wap-171 | nextcloud | F 13 / 144k | F 8 / 98k | F 25 / 262k | F 55 / 660k | F 18 / 476k | F 12 / 215k |
| wap-193 | notion | F 26 / 600k | F 51 / 1,152k | F 23 / 244k | F 43 / 692k | **P** 43 / 1,397k | F 29 / 651k |
| wap-199 | password-manager | P 2 / 16k | P 3 / 19k | P 4 / 44k | P 9 / 75k | P 2 / 45k | P 3 / 38k |
| wap-204 | penpot | F 22 / 373k | F 18 / 258k | F 49 / 863k | **P** 126 / 3,655k | **P** 27 / 709k | F 25 / 521k |
| wap-227 | peppermint | P 10 / 110k | P 10 / 108k | P 19 / 297k | P 61 / 933k | P 10 / 224k | excluded² |
| wap-231 | pipedrive | P 6 / 75k | P 5 / 33k | P 10 / 116k | P 45 / 688k | P 6 / 133k | P 7 / 133k |
| wap-238 | thunderbird | P 9 / 103k | P 5 / 58k | P 25 / 288k | P 52 / 608k | P 8 / 184k | P 19 / 355k |
| wap-247 | travelmap | T 19 | T 20 | T 22 | F 37 / 646k | F 18 / 495k | T 20 |
| wap-261 | x-lite | F 15 / 285k | F 16 / 540k | F 29 / 1,076k | F 36 / 689k | F 17 / 709k | F 16 / 628k |

## Reading

**The tasks that split**

- **`wap-204` (Penpot) is the one tool difference.** The task draws a board, shapes and text on Penpot's canvas.
  - mozilla and EgoLite passed. Playwright MCP and Aside reached 0.67 (four of six rubric nodes).
  - Kitsune and dh1011 scored 0: both created the file and could draw nothing. Both send synthetic pointer events
    from an extension, and Penpot's canvas rejects them (`Element.setPointerCapture: Invalid pointer id`). Kitsune's
    real-mouse click needs an OS helper and Accessibility permission that the benchmark runtime does not have.
- **`wap-193` (Notion): only EgoLite passed.** Every agent reported a new page with two five-column tables. EgoLite's
  were inline table-view databases; the others' were plain tables. The grader accepts one kind.
- **`wap-227` (Peppermint): Aside's miss is the harness's**, not the tool's (excluded above).

**The tasks nobody passed**

- `wap-001` and `wap-003` (acidwave) need the content of songs: lyrics language and genre. The site shows neither as
  text, and no agent could listen. Every agent said so and changed nothing.
- `wap-247` (travelmap) needs a price from every listing's page. Four arms ran out of the 600 seconds; mozilla and
  EgoLite answered Vaud at about $32 and were graded wrong.
- `wap-096`, `wap-099`, `wap-171` and `wap-261` failed on every arm with the tool working. `wap-096` and `wap-261`
  also failed on every arm in the first set.

**Ambiguous tasks**

The wording of these three leaves a choice that the grader does not accept, so one attempt per cell says nothing about
the tool ([#179](https://github.com/junyeong-nero/kitsune-benchmark/issues/179)). The tasks are upstream's and are
unchanged.

- **`wap-079` (flight-search)** asks to "choose a ticket"; the grader needs a booking. All six agents named the same
  round trip (Air Canada AC2453 out on 3 May) and none booked. Kitsune's pass in the original report was the grading
  defect above. The task failed on every arm in all nine earlier runs.
- **`wap-128` (Metabase)** asks which product category has the most products. Metabase holds the seeded `My DB` and
  its built-in `Sample Database`. All six arms here read `My DB` and answered "Accessories". Kitsune main `4fe56c1`
  later counted `Sample Database` and answered "Widget" (fail), then passed on a repeat of the same build. This run's
  six passes are one sample each of that choice.
- **`wap-171` (Nextcloud)** asks to create `/marketing/strategy.md`, and the site already shows a `Marketing` folder.
  Kitsune, dh1011, Playwright MCP and Aside put the file there, and the grader's request for `/marketing` got a 404.
  Kitsune `4fe56c1` passed it once and failed it once in the same way. This run's results are one sample each of that
  choice.

**Cost**

- **Kitsune used the least input on the common passes**: 64% of dh1011's, 53% of Aside's, 21% of Playwright MCP's
  and 9% of mozilla's. On the [13-task runs](2026-12-03-webarena-pro-four-arm-claude.md) Kitsune and dh1011 were
  within a few percent of each other; here most of the gap is the two mydrive tasks (533k vs 1,199k). One repeat:
  read the Kitsune–dh1011 order as provisional.
- **mozilla pays most per step.** 74 calls per attempt; `wap-151` alone took 282 calls and 8.3M input tokens.
- **Kitsune's 23 tool errors** were 21 stopped scripts (a failed browser operation inside a script), one script
  deadline and one Python error. Five of the stopped scripts are the Penpot canvas attempts.

## Setup

- **Matrix:** `python3 benchmark.py --execute --harness claude`: 20 tasks × 6 arms, serial, starting arm rotating by
  task, 600 s timeout, graded by WebArena-Pro Core `42f4a076`.
- **Browsers:**
  - Kitsune, dh1011, Playwright MCP, mozilla: Playwright's Firefox 156 (Nightly build), headless, a new profile per
    attempt, English.
  - Aside and EgoLite: the installed apps with their existing profiles. Both are Chromium-based, and the profile
    language here is Korean, so sites that translate their UI (erp-next, Penpot) were shown in Korean to these two.
- **Sites:** 18 sites in a Codespace (4 cores, 16 GB), ports forwarded over SSH, container egress blocked while
  flight-search ran.
- **Sign-in:** before the timer, from Core's storage state (cookies and localStorage). Aside signs in through each
  site's login form.
- **Private:** transcripts are in `runs/full20-*/` and are not published.

## Setup problems found in this run

The run was started ten times. Each stop was before or outside an agent's timed work, and no stopped cell is
counted; each was rerun, except `wap-227` on Aside.

| Stop | Cause | Fix |
| --- | --- | --- |
| Aside, erp-next | The login button's name is translated ("Login" is "로그인" in a Korean profile) | Click by selector |
| Aside, Penpot | The app profile sends every site's cookies to each site, because cookies belong to a host, not a port. Past 32 cookies Penpot answers 500 | Expire the cookies a page can see before signing in |
| EgoLite, Penpot | The first version of that fix read cookies over CDP, which EgoLite does not allow | Expire them from the page |
| Subscription limit, twice | 5-hour usage limit at attempts 76 and 92 | Continued after the reset |
| Site host | The Codespace stopped on its idle timeout during both waits | Restarted with the sites still needed |

**Not fixed: Aside cannot sign in to Peppermint in this profile.** Another site left an HttpOnly cookie named
`session` on `localhost`. Peppermint keeps its own sign-in in a `session` cookie that its page sets, and a page
cannot replace an HttpOnly cookie. The login script reported success because the page looked signed in for a
moment; the agent then found the login form. The script now checks again after the page settles and stops the run
if the sign-in did not hold.

## Limits

- One repeat per cell.
- **Aside and EgoLite did not run under the same conditions as the other four**: a different browser engine, an
  existing profile shared by all 18 sites, and a Korean UI on two sites. Their cells may have been affected by other
  sites' cookies in ways that did not show as a sign-in failure.
- Seventeen of 20 tasks gave the same result on every arm, so this set mostly measures cost. Only `wap-204` separated
  tools on success, and it has one repeat.
- mozilla's `new_page` times out in this Firefox build on every attempt (see the
  [2026-12-02 report](2026-12-02-webarena-pro-firefox-family.md)); that adds one or two calls per attempt.
- The run spans about 18 hours with three site-host restarts.
