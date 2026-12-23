# MiniWoB++ pilot verification (#224)

Local smoke, not a leaderboard result. Runner `6c98be2`, upstream `b128d84`, Kitsune **v0.9.3 (4355008)**,
Firefox 162.0, Pi 1.11.0, `google/antigravity-gemini-4-neon`, 120 s episode / 180 s agent limit. All seven
runtime starts reported `ready 4355008`. No tool errors or compliance flags. Each trial used a new runtime.

| Task | Seed | Raw reward | Calls | Agent seconds |
| --- | ---: | ---: | ---: | ---: |
| click-button | 42 | 1 | 3 | 18.721 |
| enter-text | 42 | 1 | 3 | 20.515 |
| choose-list | 42 | 1 | 3 | 20.023 |
| click-checkboxes | 42 | 1 | 3 | 18.265 |
| drag-box | 42 | 1 | 7 | 59.960 |
| use-slider | 42 | 1 | 3 | 29.703 |

`click-checkboxes` seed 42 requests no selection. A separate seed 2 trial requiring two selections also passed
(raw 1, three calls). Private run IDs: `pilot-mini-42-check`, `pilot-mini-42-rest`, `pilot-mini-2-check`.

Separately, a Playwright Firefox control harness acted on each upstream UI with a correct input, a wrong input,
and no input until timeout. All 18 raw and time-adjusted reward pairs matched the native page globals at episode
ID 1. Correct actions scored 1; incorrect and expired actions scored 0. Only expired actions set `episode_timeout`.
Controls used seed 3 for `click-button` to ensure an incorrect button existed, otherwise seed 42. These harness
reads are not part of any Pi trial. Offline tests also check partial credit, replay and agent timeout handling.
