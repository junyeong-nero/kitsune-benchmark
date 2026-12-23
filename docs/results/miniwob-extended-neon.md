# MiniWoB++ extended pilot — Pi / Neon, seed 2

**26/30 full-credit attempts.** This is a single-seed diagnostic, not an official MiniWoB++ leaderboard run.
Do not pool it with the six basic tasks, WebArena-Pro or VisualWebArena.

Kitsune **v0.9.3 (4355008)** (`4355008749c46ed0c2935380d08095bb8090cf54`), benchmark `6688adc`,
Farama MiniWoB++ `b128d84`, Firefox 162.0, Pi 1.11.0, `google/antigravity-gemini-4-neon` (default thinking).
All checkouts were clean. Each of the 30 fresh runtimes reported `ready 4355008`. Agent access was limited to
Kitsune MCP. Three serial groups used private IDs `mini-extended-2-visual`, `mini-extended-2-precision` and
`mini-extended-2-dynamic`. No retries or exclusions after selection. No agent or episode timeouts, no compliance
flags. The four tool errors were a tab ID lookup, an ambiguous selector and two trusted click failures.

| Group | Full credit | Calls | Tool errors | Input incl. cache | Median agent s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Visual | 10/10 | 33 | 1 | 146,414 | 26.76 |
| Precision | 7/10 | 54 | 3 | 283,607 | 44.79 |
| Dynamic UI / forms | 9/10 | 36 | 0 | 110,591 | 23.59 |
| Total | 26/30 | 123 | 4 | 540,612 | 28.93 |

185,079 input tokens were cache reads; output was 32,264. All ten visual transcripts contained image results.
This does not establish that every solution required vision. Pass means first-episode raw reward exactly 1;
partial rewards do not pass, and ending the agent turn without submitting is distinct from a native rejection.

## Four non-passes

- **`resize-textarea` — unfinished.** Two drags returned OK but the width was unchanged. In three independent
  scripted submissions the same drag from (84,59) to (53,59) relative to the 88 × 63 textarea left the width at
  88 and scored −1 each time. Playwright Firefox mouse input at the same endpoints reduced it to 57 and scored
  +1 three times. [Kitsune #823](https://github.com/junyeong-nero/kitsune/issues/823).
- **`highlight-text-2` — unfinished.** Dragging across the second paragraph did not produce the desired selection.
  The fallback tried an unsupported triple click and a native click without the optional macOS Quartz dependency.
  In scripted drag-and-submit trials Kitsune scored −1 three times. Firefox mouse input selected 45 characters
  and scored +1 three times. [Kitsune #822](https://github.com/junyeong-nero/kitsune/issues/822).
- **`drag-items-grid` — raw −1.** The item stayed at index 6 instead of 8. Both Kitsune and Playwright mouse
  input reproduced this three times at the target center. The offset (34,33) landed at index 9 for both.
  Kitsune reached index 8 with offsets (10,34), (4,18) and (14,17) in exploratory trials. This is sensitive to
  where the pointer crosses the sortable grid, not evidence of a Kitsune-only failure.
- **`button-delay` — raw 0.6.** A 2.15 s sleep *after* the first click returned put the clicks about 2.64 s
  apart in bridge logs. The requested 2 s interval needs less than 15% deviation for full credit. The same script
  scored 0.6 three times; scheduling the second click relative to the first click's start scored 1 three times.

Controls used separate Firefox sessions or private Kitsune runtimes. They are not additional model attempts and
are not a head-to-head MCP comparison.

## Selection and grading checks

All 130 HTML tasks under `miniwob/html/miniwob` initialized an episode in a local Firefox probe at seed 2.
This tested startup, not solvability. Six basic tasks remain separate. Thirty more were selected before the
Neon run for distinct visual, manipulation or dynamic interaction demands. The other 94 were not scored.
Notable reasons to defer tasks:

- `hover-shape` lacks an active success callback. `chase-circle` and `moving-items` require frame-sensitive
  scoring; `circle-center`, `find-midpoint`, `bisect-angle` and `right-angle` need a defined distance threshold.
- `form-sequence-2` accepted radio #1 instead of the requested #2 with the correct text. `use-autocomplete`
  accepted a fabricated string matching the prefix/suffix without picking a suggestion. Both scored raw 1 in
  seed-2 controls. Do not infer correct UI operation from those rewards.
- Other variants and workflow tasks were left for future coverage. Unselected does not mean unsupported.

See [pilot setup](../pilots.md). To reproduce the checks and the same ordered task set in one run:

```sh
python3 scripts/check_miniwob.py ../miniwob-plusplus
python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon \
  --execute --out runs/mini-extended-2 miniwob --extended --seed 2
```

The control script checked both a correct and an incorrect case for every selected task. All 60 matched the
native raw and adjusted reward and the expected binary outcome. It deliberately sets some widget states and
invokes handlers directly in a separate test browser. It does not set reward values, run during Pi attempts,
or prove that every possible incorrect state is rejected. Episode limit 120 s, agent limit 180 s.
