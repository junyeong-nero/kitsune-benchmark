# MiniWoB++ — Kitsune candidate (5939c95), Pi / Neon high

**24 December 2026 · 36/36 full credit on seed 2**, up from 33/36 for the Kitsune arm of the
[earlier six-arm run](2026-12-24-miniwob-six-arm-neon-high.md). The three previous misses passed and none of
the 33 previous passes regressed. This is a separate Kitsune-only run, not a replacement row for that matrix.
[Per-attempt CSV](2026-12-24-miniwob-kitsune-5939c95-neon-high.csv) · [Run instructions](../pilots.md)

| Metric | v0.9.3 (4355008) | Candidate (5939c95) |
| --- | ---: | ---: |
| Basic / visual / precision / dynamic passes | 6 / 10 / 8 / 9 | 6 / 10 / 10 / 10 |
| Tool calls | 146 | 146 |
| Tool errors | 5 (3.4%) | 1 (0.7%) |
| Input including cache reads | 731,603 | 707,617 |
| Cache reads | 278,500 | 260,435 |
| Uncached input | 453,103 | 447,182 |
| Output | 57,624 | 53,330 |
| Returned image blocks | 48 | 46 |
| Median agent seconds | 29.33 | 35.30 |
| Total agent seconds | 1,244.94 | 1,284.58 |

## What changed in the transcripts

| Task | Raw reward | Calls | Agent seconds | Observation |
| --- | --- | --- | --- | --- |
| `resize-textarea` | Unfinished → 1 | 6 → 5 | 63.02 → 39.90 | The initial field drag did not resize. The agent used the separate handle ref and translated offsets, reducing the width from 88 to 51 CSS px before submission. This is a jQuery UI handle, not a native resize grip ([#823](https://github.com/junyeong-nero/kitsune/issues/823)). |
| `highlight-text-2` | Unfinished → 1 | 11 → 3 | 100.93 → 33.14 | `tab.select_text` selected the second paragraph before submission ([#822](https://github.com/junyeong-nero/kitsune/issues/822)). |
| `button-delay` | 0.6 → 1 | 2 → 2 | 22.52 → 42.19 | The agent measured from before the first click using `time.monotonic()` and subtracted elapsed time from the sleep. Bridge click timestamps were 2.039 s apart versus 2.679 s before. These timestamps approximate the interval; the page's native grader decides the score. |

The timing change was **general API guidance**, not a change to click dispatch, the task prompt, seed, timer or
grading. On the preceding build (19260be), a separate scripted control using a full two-second sleep after
the first call returned scored 0.6 three times. Subtracting elapsed time from the interval scored 1 three times.
Neither those controls nor the standalone model smoke contributed to the 36 grades.

Total input fell 3.3%, driven by `highlight-text-2` alone saving 81,986 tokens. On the **33 common passes**,
input instead rose 10.4% (592,897 → 654,318) and calls rose 127 → 136. `click-shape` used four more calls
for API and SVG inspection (+32,740 input); `form-sequence-3` used two more (+19,727). Median agent time
rose 20.3%, total time 3.2%. The sole tool error was a `not_found` on `choose-date`; the agent took a fresh
snapshot and recovered. These observations do not isolate the effect of any one change: each build ran once,
and the earlier run interleaved other browser tools. No other seeds or models were tested here.

## Conditions and verification

- Clean untagged Kitsune candidate `5939c953f9c5a7587221cb4cc06d3162e4003a7e`, not the package version.
  Baseline `v0.9.3 (4355008)`. Benchmark `9bef22b` differs from baseline `8441e00` only in result docs/CSV.
  Upstream MiniWoB++ `b128d8472480aa7df5152d87d3b4f0d5995eaa7d`, Firefox 162.0, Pi 1.11.0,
  `google/antigravity-gemini-4-neon:high`. Private run `mini-36-5939c95-seed2`.
- Ordered plans match after filtering the earlier matrix to Kitsune. One new private runtime per attempt;
  all 36 starts reported `ready 5939c95`. Basic six plus the extended 30, not all upstream tasks. The first
  native raw reward must be 1 within 120 s; the agent has 180 s. No retries, timeouts, infrastructure errors,
  exclusions or automated policy flags. All 36 raw rewards were 1.
- Re-parsed both sets of 36 private Pi transcripts to confirm provider/model, completion, tool usage, errors,
  token receipts and audit results. Input includes cache reads and writes; uncached subtracts reads. Not billed cost.

```sh
python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon:high \
  --execute --out runs/mini-36-5939c95-seed2 miniwob --arm kitsune --all-tasks --seed 2
python3 summary.py docs/results/2026-12-24-miniwob-kitsune-5939c95-neon-high.csv
```
