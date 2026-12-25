# MiniWoB++ — three new seeds on Kitsune candidate (5939c95)

**25 December 2026 · 106/108 full-credit trials (98.15%) on seeds 7, 19 and 73.** Including the
[previous seed 2 run](2026-12-24-miniwob-kitsune-5939c95-neon-high.md), the same build passed 142/144
(98.61%). Keep the new seeds separate when estimating performance on unseen instances: seed 2 was used
during development. Each seed is one trial of each of the same 36 tasks, not 36 new task types.

| Seed / CSV | Basic | Visual | Precision | Dynamic | Pass | Input incl. cache | Cache reads | Output | Calls | Tool errors | Median agent s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [7](2026-12-25-miniwob-5939c95-seed7.csv) | 6 | 10 | 10 | 10 | 36/36 | 667,482 | 256,702 | 46,991 | 137 | 4 | 28.28 |
| [19](2026-12-25-miniwob-5939c95-seed19.csv) | 6 | 10 | 9 | 10 | 35/36 | 587,285 | 194,212 | 42,377 | 130 | 0 | 29.17 |
| [73](2026-12-25-miniwob-5939c95-seed73.csv) | 6 | 10 | 10 | 9 | 35/36 | 625,184 | 219,862 | 44,403 | 135 | 0 | 27.58 |
| **New seeds** | **18** | **30** | **29** | **29** | **106/108** | **1,879,951** | **670,776** | **133,771** | **402** | **4** | **28.20** |
| [2 (earlier)](2026-12-24-miniwob-kitsune-5939c95-neon-high.csv) | 6 | 10 | 10 | 10 | 36/36 | 707,617 | 260,435 | 53,330 | 146 | 1 | 35.30 |
| **All four** | **24** | **40** | **39** | **39** | **142/144** | **2,587,568** | **931,211** | **187,101** | **548** | **5** | **29.61** |

Across the new trials there were 1,209,175 uncached input tokens (total minus cache reads), 141 returned
image blocks and 4 errors in 402 model tool calls (1.0%). Tokens are usage receipts, not billed prices.
All four errors occurred on seed 7 and were recovered: treating query bounds as a dict, an ambiguous
shape selector, looking up the tab ID in `info()` and importing unavailable `PIL`. Neither failed trial
had a tool error. Successful dispatch alone is not evidence of the requested page outcome.

## What varied

34 tasks passed on all four seeds; the other two passed on three each. No task failed twice.
`highlight-text-2` ([#822](https://github.com/junyeong-nero/kitsune/issues/822)) and `resize-textarea`
([#823](https://github.com/junyeong-nero/kitsune/issues/823)) passed 4/4 each. The model selected the
requested paragraph with `select_text` and used a separate resize handle. These pages exercise a scripted
handle, not native operating-system input.

- **Seed 19, `drag-items-grid`: raw −1.** The correct source (slot 7) was dragged to the center of the
  correct target (slot 5), but the sortable list inserted the source after the target, in slot 6. The
  agent's final message acknowledged the miss. All three passing trials used explicit offsets, while this
  one used the default center. The layouts differ, so the association does not prove an offset would fix
  this case. A useful next check is a controlled drop-position sweep on the same layout.
- **Seed 73, `button-delay`: raw 0.6.** The page asked for 1 second. The agent accounted for the first
  click's processing time but targeted 1.15 seconds. The script measured 1.160 seconds between call starts;
  the bridge logged clicks 1.174 seconds apart. The [native grader](https://github.com/Farama-Foundation/miniwob-plusplus/blob/b128d8472480aa7df5152d87d3b4f0d5995eaa7d/miniwob/html/miniwob/button-delay.html#L35-L52)
  requires **strictly less than 15%** deviation for full credit. Seed 19 also asked for 1 second; the agent
  targeted 1.10 and passed. Prefer the requested interval itself over adding a safety margin when the goal
  is precise timing. No evidence here of a lost click or a grader mismatch.

## Evidence and reproduction

Private run IDs `mini-36-5939c95-seed7`, `mini-36-5939c95-seed19` and `mini-36-5939c95-seed73` ran
serially, approximately 01:06–02:08 KST. Clean Kitsune candidate `5939c953f9c5a7587221cb4cc06d3162e4003a7e`
(untagged, not v0.9.3); all 108 starts reported `ready 5939c95`. Benchmark `8cd1c5f` differs from the earlier
seed 2 runner `9bef22b` only in reports. MiniWoB++ `b128d8472480aa7df5152d87d3b4f0d5995eaa7d`, Firefox
162.0, Pi 1.11.0, `google/antigravity-gemini-4-neon:high`, Kitsune MCP only. The plans match except for seed.
A fresh private runtime per cell, 120 s episode and 180 s agent limits. Only a first-episode raw reward of 1
passes. No retries, exclusions, timeouts, infrastructure failures or automated policy flags. All 144 transcripts
were re-parsed to verify model, completion, tool calls, errors, usage and compliance against recorded rows.

After [setup](../pilots.md), use fresh output directories:

```sh
for seed in 7 19 73; do
  python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon:high \
    --execute --out "runs/mini-36-5939c95-seed$seed" miniwob --arm kitsune --all-tasks --seed "$seed" || break
done
```

The pass rates apply only to this subset. No other browser tool or
model was run on the three new seeds; do not use this sweep to rerank the six-arm comparison.
