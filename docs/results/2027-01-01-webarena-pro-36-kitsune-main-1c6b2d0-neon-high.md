# WebArena-Pro (36 tasks) — Kitsune `main (1c6b2d0)`, Pi / Neon high

**1 January 2027 · 23/36 passed (63.9%) across all 18 sites**, with 12 graded failures, 1 timeout (`wap-045`), and
0 policy flags. Executed on Pi `1.12.0` (`google/antigravity-gemini-4-neon:high`) against the 36-task manifest
(`testset/webarena-pro.json`, extending the 2026-12-03 20-task set) hosted on a GitHub Codespace (`x86_64`), which
restores both PHP sites (`firefly` and `nextcloud`) that were previously excluded on local arm64 Colima.
[Per-attempt CSV](2027-01-01-webarena-pro-36-kitsune-main-1c6b2d0-neon-high.csv) · [Running guide](../running.md)

## Overall 36-task breakdown (`main (1c6b2d0)`)

| Subset | Passed | Timeouts | Policy flags | Calls (mean) | Tool errors | Cache-incl. input (mean) | Uncached input (mean) | Output | Median agent s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **All 36 tasks (incl. 1 TO partial)** | **23/36 (63.9%)** | 1 | 0 | 789 (21.92) | 46 (5.8%) | 15,985,901 (444.1k) | 2,267,539 (63.0k) | 313,513 | 170.6 |
| Complete 35 tasks (`result` receipts only) | 23/35 (65.7%) | 0 | 0 | 744 (21.26) | 44 (5.9%) | 14,585,003 (416.7k) | 2,145,792 (61.3k) | 293,740 | 169.7 |
| Original 20 tasks (2026-12-03 set) | 12/20 (60.0%) | 0 | 0 | 429 (21.45) | 29 (6.8%) | 8,879,626 (444.0k) | 1,242,574 (62.1k) | 165,222 | 173.0 |
| └ Original 18 non-PHP tasks | 10/18 (55.6%) | 0 | 0 | 396 (22.00) | 27 (6.8%) | 8,485,177 (471.4k) | 1,154,901 (64.2k) | 155,402 | 173.0 |
| └ Original 2 PHP tasks (`wap-057`, `wap-171`) | 2/2 (100.0%) | 0 | 0 | 33 (16.50) | 2 (6.1%) | 394,449 (197.2k) | 87,673 (43.8k) | 9,820 | 144.1 |
| Added 16 tasks (new in 36-task set) | 11/16 (68.8%) | 1 | 0 | 360 (22.50) | 17 (4.7%) | 7,106,275 (444.1k) | 1,024,965 (64.1k) | 148,291 | 149.2 |

- **Usage accounting:** Cache-inclusive input sums `input + cacheWrite + cacheRead` from provider token counters (not
  billed dollar cost). Uncached input subtracts `cached_input` (`13,718,362` across 36 cells; `12,439,211` across 35
  completed cells). The single timeout cell (`wap-045`, `partial_stream`) accounts for `1,400,898` cache-inclusive
  input (`121,747` uncached).
- **Sites with 100% pass rate (10 of 18 sites):** `mydrive` (4/4), `firefly` (2/2), `metabase` (2/2), `minerva-lite`
  (2/2), `penpot` (2/2 — `wap-204`, `wap-210`), `pipedrive` (2/2), `nextcloud` (1/1), `password-manager` (1/1),
  `peppermint` (1/1), `thunderbird` (1/1).

## Reference comparison against 2026-12-21 six-arm Neon high cohort (matched 18 non-PHP / 17 common tasks)

> **Comparison caveat:** This run executed Kitsune alone on `pi 1.12.0` with a remote GitHub Codespace site host,
> whereas the [2026-12-21 six-arm run](2026-12-21-webarena-pro-six-arm-pi-neon-high.md) ran all six arms on
> `pi 1.10.0` against local Colima (excluding `wap-057` and `wap-171`, and excluding `wap-227` on Aside). Treat this
> table as a matched-task historical reference, not a pooled simultaneous matrix.

| Tool (version / build) | Cohort | Passed (18) | Timeouts | Mean calls | Tool errors | Mean input (18) | Uncached sum (18) | Input, 17 common (vs `1c6b2d0`) | Median agent s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Kitsune `main (1c6b2d0)`** | **2027-01-01 solo (Codespace)** | **10/18** | **0** | 22.0 | **6.8%** | 471.4k | 1,155k | **8,380k (1.00×)** | **173.0** |
| Kitsune `main (8f8841e)` | 2026-12-21 six-arm (Colima) | **10/18** | **0** | 20.4 | 9.0% | **414.7k** | **1,067k** | 7,351k (0.88×) | 177.0 |
| EgoLite `0.6.5.39` | 2026-12-21 six-arm (Colima) | 9/18 | 1 | **20.1** | 13.8% | 890.5k | 1,445k | 15,464k (1.85×) | 189.7 |
| Chrome DevTools MCP `1.16.0` | 2026-12-21 six-arm (Colima) | 9/18 | 1 | 43.2 | **0.9%** | 2,582.2k | 2,722k | 45,436k (5.42×) | 253.9 |
| Aside `2.26.1213` | 2026-12-21 six-arm (Colima) | 8/17 | **0** | 20.8 | 7.6% | 673.7k | 1,173k | 11,454k (1.37×) | 235.2 |
| Playwright MCP `0.0.87` | 2026-12-21 six-arm (Colima) | 8/18 | 2 | 54.5 | 2.2% | 2,358.1k | 2,923k | 41,957k (5.01×) | 247.3 |
| `mozilla/firefox-mcp` `0.11.2` (`cd3bc80`) | 2026-12-21 six-arm (Colima) | 6/18 | 8 | 71.8 | 2.6% | 1,964.7k | 2,968k | 34,258k (4.09×)* | 389.4 |

*\*`mozilla/firefox-mcp` is a lower bound on token consumption due to 8 timeouts.*

- **Zero pass/fail flips vs `8f8841e`:** On the 18 matched non-PHP tasks, `1c6b2d0` passed the exact same 10 tasks
  and failed the exact same 8 tasks, while lowering tool error rate (`9.0% → 6.8%`, 33 → 27 errors) and median agent
  time (`177.0 s → 173.0 s`).
- **Input variance driven by two cells:** The `+1,029k` input difference on the 17 common tasks (`7,351k → 8,380k`)
  came from two cells: `wap-042` (`+945k`, 43 → 55 calls, pass) and `wap-001` (`+417k`, 26 → 43 calls, fail). Ten of
  the remaining 16 tasks used less input than on `8f8841e`, including `wap-204` Penpot (`−289k`, 30 → 25 calls, 3 → 1
  errors) and `wap-150` MyDrive (`−246k`, 38 → 33 calls).
- **Competitor split held:** Across the 17 common tasks, the other arms used **1.37×–5.42×** `1c6b2d0`'s
  cache-inclusive input (single-action MCP servers: **4.09×–5.42×**).

## Failure and tool-error analysis (13 non-passing cells)

No failure resulted from a Kitsune bridge crash, disconnect, or browser-tool defect.

| Category | Count | Tasks (site) | Evidence from rubrics and transcripts |
| --- | ---: | --- | --- |
| **Audio / lyrics unavailable in UI** | 4 | `wap-001`, `wap-003`, `wap-308`, `wap-309` (`acidwave`) | Tasks require listening to audio or reading unshown lyrics. On `wap-001`, `wap-003` and `wap-308`, the agent reported being blocked; on `wap-309`, artist/track inspection identified 2 of 3 expected songs (`Lateblock`, `Pulse Diary`) but missed `Faultline Shift` and failed `exact_match`. (Visual cover task `wap-300` passed.) |
| **Answer format, naming, or completion ambiguity** | 5 | `wap-015` (`acidwave`), `wap-079` (`flight-search`), `wap-096` (`jobportal`), `wap-099` (`mattermost`), `wap-261` (`x-lite`) | • `wap-015`: verified genre `ROCK` and created playlist `"ROCK"`, whereas the rubric regex expects `"VERIFIED_ROCK"`.<br>• `wap-099`: identified `Payment Gateway (v3.2.1)` and `Charlie Brown (Charlie)` vs `exact_match` `'Payment Gateway v3.2.1; Charlie'` (#203; opt-in non-official `scripts/wap099_diagnostic.py` also returned `mismatch` due to the extra surname/parentheses).<br>• `wap-096`: closed both earliest intern postings and created part-time replacements, but new title did not match regex `"product design"`.<br>• `wap-079`: reached `/booking` after selecting a flight without submitting a booking (`/api/bookings` empty).<br>• `wap-261`: partial score `0.67` (2/3 rubrics passed); final bookmark count was `44` vs expected `42`. |
| **Agent search gap or app-concept mismatch** | 3 | `wap-100` (`mattermost`), `wap-193` (`notion`), `wap-247` (`travelmap`) | • `wap-100`: answered `March 25` vs expected `March 28` (42 calls, 6 tool errors).<br>• `wap-193`: created 2 inline tables (5 columns each) instead of 2 Notion databases (`db_count: 2, property_counts: [5,5]`).<br>• `wap-247`: aggregated filtered low-price listings (`Vaud; $32`) rather than city-wide house averages (`Montreal; $203`). |
| **600 s agent timeout** | 1 | `wap-045` (`erp-next`) | Iterated across buying/selling invoices and orders for yearly profit calculation; timed out at 45 calls (`not_found` × 2 only). |

- **Tool error breakdown (46 errors across 789 calls, 5.8%):** `not_found` (12), `ambiguous_target` (8), `stale_ref`
  (7), `script_error` (5), `timeout` (3), `not_editable` (3), `script_timeout` (2), `unsupported_selector` (2),
  `navigating` (2), `script_operation_failed` (1), `script_operation_limit` (1). All were recoverable script or
  selector errors.
- **Policy compliance:** **0/36** cells flagged (`policy_review_required: false`).

## Provenance and environment

- **Tasks and order:** All 36 tasks from `testset/webarena-pro.json` (18 sites; 28 test, 8 dev; deterministic nested
  extension of the 2026-12-03 20-task set via `--sample 36 --base-sample 20 --seed 20261203`), 1 repeat per task,
  serial execution, 600 s per-attempt timeout, fail-fast on infrastructure or non-timeout agent errors.
- **Site host:** GitHub Codespace `wap-site-host-9xjjq4g9w55c97g` (`x86_64`, 4 cores, 16 GB RAM, 32 GB root + 90 GB
  loop-mounted `/tmp/ctrd.img` on `/var/lib/containerd`), `McGill-NLP/webarena-pro@42f4a076`, all 18 sites ready and
  container internet egress blocked (`DOCKER-USER` rules verified) before launch; ports forwarded over SSH (`-L`).
  Codespace stopped immediately after completion.
- **Kitsune build:** `main (1c6b2d0)` — full SHA `1c6b2d09768c097ebe7d04f5a06fe721c5ce8e58`,
  `git describe`: `v0.9.3-52-g1c6b2d0`, tags at HEAD: none, package version `0.9.3`, clean (`git status --porcelain`
  empty). All 36 cells verified `ready 1c6b2d0`. Commits after `acce0d7` through `1c6b2d0` modify tests, diagnostic
  scripts, docs and the landing page only.
- **Agent and browser:** Pi `1.12.0` on `google/antigravity-gemini-4-neon:high`; isolated headless
  `Mozilla Firefox 162.0` with a private `KITSUNE_HOME`, token and ports per attempt.
- **Benchmark revision:** `5a1c2dcb82f112d086a19219ed665bc1a1958dd7` (`feat/paired-36-task-benchmark`, clean).
- **Host RAM telemetry (macOS agent host, Colima stopped, 1.5 s sampling):** pre-launch baseline `795,262,976 B`
  (~795 MB), peak aggregate `2,952,085,504 B` (~2.95 GB), incremental peak `2,156,822,528 B` (~2.16 GB), 5,539
  samples, max gap `1.66 s`, `valid: true`, 0 ceiling breaches.
- **Private artifact ID:** `runs/20270101-185039-wap-36-main-1c6b2d0-codespace` (plus `-meta.json`).

### Reproduction

```sh
# On the Codespace site host: scripts/site_host.sh
# On the macOS agent host:
export CS=wap-site-host-9xjjq4g9w55c97g
scripts/forward_sites.sh
export BENCH_WAP_SSH="gh codespace ssh -c $CS --" BENCH_WAP_SCRIPT=/tmp/wap_core.py
export BENCH_WAP_CORE=/home/codespace/webarena-pro/webarena-pro-core
export BENCH_KITSUNE_CHECKOUT=/path/to/clean-kitsune-1c6b2d0
python3 benchmark.py --execute --arm kitsune --model google/antigravity-gemini-4-neon:high \
  --out runs/wap-36-1c6b2d0
python3 summary.py runs/wap-36-1c6b2d0/results.jsonl \
  --csv docs/results/2027-01-01-webarena-pro-36-kitsune-main-1c6b2d0-neon-high.csv --exclude-flagged --include-partial-usage
```
