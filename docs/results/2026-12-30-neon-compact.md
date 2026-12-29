# Neon High: compact trace and snapshot guide experiments

29–30 Dec 2026. Two **separate** focused Kitsune WAP experiments, not release gates. Each used three
paired repeats per task, alternating which variant ran first across successive pairs. All 36 attempts
were graded with complete usage receipts, no agent timeouts and no automated policy flags. Each pair
had identical raw scores. Do not pool the two experiments: the task sets differ.

| Experiment / variant | Pass | Input incl. cache | Uncached | Output | Calls | Errors | Median agent s | Total agent s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Operations off | 6/9 | 8,222,231 | 867,368 | 118,928 | 286 | 20 | 323.044 | 2,939.969 |
| Operations on | 6/9 | 9,150,156 | 896,444 | 110,381 | 304 | 14 | 314.955 | 2,876.915 |
| Original guide | 6/9 | 8,768,123 | 862,023 | 78,290 | 302 | 8 | 292.081 | 2,578.782 |
| Updated guide | 6/9 | 7,221,221 | 826,878 | 81,338 | 308 | 16 | 328.142 | 2,559.368 |

## [Operations OFF vs ON](2026-12-30-neon-ops.csv)

Same `main (acce0d7)` with only `KITSUNE_COMPACT_OPERATIONS` changed, starting OFF. Selected the three
largest offline trace savings from the post-merge run in [#241](https://github.com/junyeong-nero/kitsune-benchmark/pull/241):
`261` X-lite (2/3 each), `204` Penpot and `042` ERPNext (full credit). This selection favors compression.

217 replies actually packed. Expanding the ordered routes on the ON trajectories adds 21,133 bytes and
6,927 estimated `o200k_base` tokens (275,125 → 268,198 with compression across all ON text blocks).
That 2.5% local saving did not translate into lower observed input: +11.3% total, +3.4% uncached.
Errors fell from 6.99% to 4.61%; paired median time change was −16.71 s. Keep opt-in.

## [Original vs updated guide](2026-12-30-neon-guide.csv)

`main (acce0d7)` vs [guide (0fd114e)](https://github.com/junyeong-nero/kitsune/pull/849), starting with the
updated guide. Both used Operations OFF. No special benchmark prompt. Tasks: `099`, `204`, `042`.
Across submitted Python scripts, 0/172 → 133/175 snapshot call expressions explicitly specified
`compact=True` (AST counts, not executed calls). 0 → 125 tool replies contained ref-first output rows.
The guide changed other wording to fit the same character budget. Input fell 17.6% overall and 4.1%
uncached; 82% of the overall reduction came from ERPNext. The paired median time change was −1.70 s.

- Mattermost: 59 → 57 calls, 3 → 2 errors. All six answers included the expected components with an
  expanded owner name and without the canonical semicolon. All six remained official misses ([#203](https://github.com/junyeong-nero/kitsune-benchmark/issues/203)).
- Penpot: all six passed. Calls 90 → 106, queries 52 → 74, clicks 61 → 76, errors 2 → 6. The updated
  guide runs had two ambiguous selections, a miss, a wait timeout, a Python key error and one unavailable
  native-input dependency also encountered by the baseline. Median time rose 292.08 → 328.14 s.
- ERPNext: all six passed, but errors rose 3 → 8. The overall error and latency tradeoff warrants more
  investigation before adopting the guide. These small samples do not establish causation.

## Conditions

`google/antigravity-gemini-4-neon:high`, Pi 1.11.0, Firefox 162.0, Python 3.13.5, benchmark `87f167f`,
Core `42f4a07`, local arm64 Colima, fixed site image IDs, 600 s agent budget, private Kitsune runtime and
macOS MCP worker isolation. Verified cell metadata, runtime revisions, model and thinking level, transcripts,
usage and errors. Same-build comparison checked independently; the two-build release gate requires distinct
commits. Guide comparison passed the gate for its selected 9 pairs only. CSV rows omit transcripts and site data.
