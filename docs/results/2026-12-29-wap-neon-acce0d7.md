# WebArena-Pro: Neon High before and after Kitsune #847 and #848

29 December 2026 · Kitsune only · **36/40 planned cells graded; coverage gate failed.**
Both untagged `main` builds passed the same 10 of 18 matched tasks. Every paired raw score matched.
The new build used fewer input tokens on 15 tasks and less agent time on 11. These are one-shot
observations, not an estimate of the causal effect of either PR. The opt-in formats were not used.

## Default settings: measured from Pi receipts

| Build / CSV | Pass | Fail | Input | Cache read | Uncached | Output | Calls | Tool errors | Median agent s | Total agent s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| [main (ec69c52)](2026-12-29-wap-neon-ec69c52.csv) | 10 | 8 | 7,550,142 | 6,428,106 | 1,122,036 | 156,755 | 368 | 26 (7.07%) | 180.461 | 3,803.844 |
| [main (acce0d7)](2026-12-29-wap-neon-acce0d7.csv) | 10 | 8 | 6,416,415 | 5,388,858 | 1,027,557 | 140,384 | 362 | 20 (5.52%) | 203.523 | 3,589.779 |

- Input −15.0%, uncached −8.4%, output −10.4%, calls −1.6%. Cache reads account for 91.7% of the
  total input reduction. These are not billing figures. Tool error rate fell by 1.54 percentage points
  using unrounded ratios. Summed tool event durations fell from 915.77 to 835.44 seconds.
- Total agent time fell 5.6%. The group medians rose 12.8%, but the median of the 18 within-task
  differences was −9.32 s. Large time reductions on `247` and `151` together exceed the net saving.
- Common passes only: input 3,885,135 → 3,583,357 (−7.8%), uncached 604,415 → 554,832 (−8.2%),
  total agent seconds 2,048.61 → 1,922.49 (−6.2%), calls 198 → 199, errors 13 → 10.
- Passes: `042, 128, 142, 150, 151, 199, 204, 227, 231, 238`. Misses: `001, 003, 079, 096, 099,
  193, 247, 261`. `261` scored 2/3. No grade overrides or agent timeouts.

| Focus task | Input before → after | Agent s before → after | Calls | Errors | Outcome |
|---|---:|---:|---:|---:|---|
| `150` MyDrive | 624,823 → 608,620 | 396.88 → 385.90 | 32 → 31 | 5 → 4 | Both 3/3; no independent code-equivalence claim |
| `151` MyDrive | 381,469 → 340,475 | 377.20 → 261.52 | 22 → 28 | 1 → 0 | Both pass |
| `099` Mattermost | 198,208 → 252,846 | 134.26 → 229.55 | 16 → 21 | 2 → 2 | Both fail; slower by 95.29 s |
| `204` Penpot | 714,238 → 868,173 | 310.93 → 278.93 | 31 → 33 | 0 → 0 | Both 6/6; not a separate layer-identity check |

## Compact options: offline estimate only

[Selector traversal](https://github.com/junyeong-nero/kitsune/pull/847) is active by default.
[Compact responses](https://github.com/junyeong-nero/kitsune/pull/848) require opt-in. The harness set
`KITSUNE_COMPACT_OPERATIONS=0` and no recorded Neon script requested `compact=True`. No model prompts
were modified. Do not attribute the measured input difference to compression.

On the **362 post-merge** replies, reserializing the text blocks with `o200k_base` as a proxy gave
248,465 tokens. Factoring common operation fields saved 6,333 tokens across 206 eligible responses;
expanding the ordered routes reproduced every original list. For the 35 scripts with a single direct
snapshot print and structural refs, short refs saved a further 5,397 of 22,636 tokens after trace packing.
Together that would be 236,735 tokens (−4.7%) in this text-only sample, not a measured reduction in
Neon context, cost or elapsed time. A separate private Firefox smoke test confirmed the same click
and readback with and without both options (292 → 180 bytes on one synthetic response).

## Evidence and exclusions

- Clean Kitsune checkouts `ec69c52e5feeae4596e184c5e668439452bc0e46` and
  `acce0d7b66ca70aabb69bfee07f90a2f94ae90c9`. Both report 0.9.3; neither is the release tag.
  Benchmark `87f167f`, WAP Core `42f4a07`, Pi 1.11.0, `google/antigravity-gemini-4-neon:high`,
  Firefox 162.0, Kitsune Python 3.13.5. Local macOS arm64 / Colima. Private per-cell browser runtimes,
  macOS MCP worker profile, 600 s agent limit. No other model or browser tool arm.
- Task order: `199, 231, 142, 238, 079, 096, 247, 261, 001, 003, 227, 128, 150, 151, 193, 099,
  204, 042, 057, 171`. New build first at odd positions, old first at even positions. Site images
  pinned by ID. Both variants use the same Core task and reset procedure.
- All 36 retained receipts checked against transcripts, ready/build pins, model, thinking level,
  images and automated policy audit. 730 starts, 730 ends, zero flags. The [matrix gate](../release-matrix-gate.md)
  returned 1: 18/20 matched pairs. Coverage is not a release pass.
- Before any agent ran on Firefly `057` or Nextcloud `171`, the [preflight](../php-site-preflight.md)
  blocked both builds. Docker free space during startup was 2,039,705,600 and 2,053,287,936 bytes,
  respectively, below the 2 GiB floor. Nextcloud also reported slow startup. This run did not isolate
  the Office failure seen previously. No old grades substituted for missing trials.
