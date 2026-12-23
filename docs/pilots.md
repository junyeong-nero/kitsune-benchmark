# MiniWoB++ and VisualWebArena pilots

`pilot.py` runs **Pi + Kitsune only**. Run `python3 pilot.py --help` for the tracks available in your checkout.
MiniWoB++ is included on this branch. VisualWebArena is a separate, deferred adapter (#225); skip its commands
unless `vwa` appears in `--help`. These are diagnostic subsets, not official leaderboard runs.
Never pool their scores with WebArena-Pro or with each other. The WAP matrix remains in `benchmark.py`.

## Setup and planning

Use Python 3.11+, Git and **separate clean checkouts** of the upstream projects. No upstream task files are copied
into this repository. Pin the commits below; the runner checks them and refuses dirty sources.

```sh
git clone https://github.com/Farama-Foundation/miniwob-plusplus.git ../miniwob-plusplus
git -C ../miniwob-plusplus checkout --detach b128d8472480aa7df5152d87d3b4f0d5995eaa7d
git clone https://github.com/web-arena-x/visualwebarena.git ../visualwebarena
git -C ../visualwebarena checkout --detach 89f5af29305c3d1e9f97ce4421462060a70c9a03

python3 pilot.py --source ../miniwob-plusplus miniwob
python3 pilot.py --source ../visualwebarena vwa
```

Planning reads local files only. Execution requires the [agent host setup](running.md#setup), including Node,
Playwright Firefox, Pi authentication and a clean dedicated `BENCH_KITSUNE_CHECKOUT` with `uv sync --locked`.
No WAP host, WAP login or Core checkout is needed. `--execute` invokes a model and can incur charges. Set
`--model provider/id[:thinking]` explicitly for comparisons. Global options go **before** the track name. Repeat
`--task` after the track name to select a subset; omitting it selects the original six. Use a fresh `--out` per run.

## MiniWoB++ — [#224](https://github.com/junyeong-nero/kitsune-benchmark/issues/224)

```sh
python3 pilot.py --source ../miniwob-plusplus --execute --out runs/mini-42 miniwob \
  --task enter-text --task click-button --seed 42 --episode-seconds 120
```

Basic tasks: `click-button`, `enter-text`, `choose-list`, `click-checkboxes`, `drag-box`, `use-slider`.

For the separate 30-task set (ten each for visual recognition, precise manipulation and changing UI), use
`--extended` **instead of** `--task`. A single extended task can also be selected with `--task` alone.
The ordered lists are in `framework/miniwob.py`. These categories describe the UI, not the strategy: some
visual answers can be inferred from DOM attributes. The grader checks the resulting state, not how it was reached.
See the [seed-2 results and grading controls](results/miniwob-extended-neon.md). To run the controls without
Pi, use `python3 scripts/check_miniwob.py ../miniwob-plusplus` (Playwright Firefox required).

```sh
python3 pilot.py --source ../miniwob-plusplus miniwob --extended --seed 2
python3 pilot.py --source ../miniwob-plusplus --model google/antigravity-gemini-4-neon \
  --execute --out runs/mini-extended-2 miniwob --extended --seed 2
```

Each attempt serves one upstream HTML page and its assets on a temporary loopback port. A harness script calls
`Math.seedrandom` with the numeric seed (default 42) and starts the native episode after load. No agent page
execution is allowed. The first terminal callback reports raw and time-adjusted rewards; reloads and second
starts cannot replace it. This is a cooperative browser benchmark, not tamper-proof grading.

- The pilot extends the usual 10-second timer to **120 seconds** by default. Use `--episode-seconds 10` to test
  the short budget. The separate Pi wall clock is episode duration + 60 seconds, including startup and reply.
- Full credit requires `raw_reward == 1` before episode expiry. Partial reward is recorded, not counted as a pass.
  The agent's claim of success is irrelevant. An unopened or unfinished episode gets zero on a completed attempt;
  a page opened but never initialized is an infrastructure error. An agent timeout is not an episode timeout.
- Run different seeds in different directories. Compare identical seeds and budgets; for example, some checkbox
  instances legitimately request no selections.

## VisualWebArena — [#225](https://github.com/junyeong-nero/kitsune-benchmark/issues/225)

Provision the upstream [Reddit and/or Shopping snapshots](https://github.com/web-arena-x/visualwebarena/blob/89f5af29305c3d1e9f97ce4421462060a70c9a03/environment_docker/README.md)
on an isolated site host. Use the VWA snapshots, **not** public sites or similarly named WAP sites. Check the
configured origin, seed data and rendered images manually first. The runner checks HTTP 200 HTML on the same
origin, not snapshot identity or image availability. It does not install, reset or stop your sites.

```sh
uv venv --python 3.12 ../vwa-pilot-env
PY=../vwa-pilot-env/bin/python
uv pip install --python "$PY" nltk==3.9.2
"$PY" -m nltk.downloader -d ../vwa-pilot-env/nltk_data punkt_tab
"$PY" pilot.py --source ../visualwebarena --execute --out runs/vwa-smoke vwa \
  --task reddit-64 --reddit http://127.0.0.1:9999
"$PY" pilot.py --source ../visualwebarena --execute --out runs/vwa-both vwa \
  --reddit http://127.0.0.1:9999 --shopping http://127.0.0.1:7770
```

Use the actual origins reachable from both the harness and Firefox. No credentials in URLs. The six guest tasks
are `reddit-64`, `reddit-87`, `reddit-95`, `shopping-192`, `shopping-193`, `shopping-199`. IDs are site-local
`task_id` values in `config_files/vwa/test_<site>.raw.json`, not list indexes. The prompt includes the upstream
intent and task URL, not the reference. Images are on the page; choose a model that accepts screenshot results.
Login, site writes/resets, separate reference images, multi-site tasks and other graders are out of scope.

The harness grades the `FINAL ANSWER:` line against every `must_include` group, respecting ` |OR| ` alternatives,
case/quote normalization, whole-token checks for one-token references and substring checks otherwise. The adapter
mirrors upstream `StringEvaluator` but uses NLTK 3.9.2 with `punkt_tab` rather than the older 3.8.1 pickle-based
resource. This checks the answer, not whether a screenshot was used. Pi has a 600-second limit per task.

## Evidence and failures

Each task gets a private Kitsune home, token, ports and headless Firefox. Only browser MCP tools are exposed.
`plan.json` records the source SHA, model, browser and Pi versions, benchmark revision and actual Kitsune build.
Check `ready <sha>` against that build. `results.jsonl` contains the status, score, usage, tool calls, compliance
and timing. **Keep the output private**, including URLs, transcripts, audit files and runtime logs. Review flagged
attempts before comparing results. There is no automatic resume. Setup/grade errors (`infra_error`), agent errors
(`error`) and interruptions (`stopped`) stop the run and are not graded failures. Check checkout pins, runtime
logs, tokenizer installation and origin reachability before retrying in a new directory.

Offline tests: `python3 -m unittest discover -s tests -v`. For a live check, start with one
selected task and verify a real tool call, the expected page, a grade and the intended build before expanding.
