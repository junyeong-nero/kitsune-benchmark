# Running the benchmark

[Documentation index](README.md) · [Project README](../README.md)

`benchmark.py` plans or executes one serial matrix: 36 WebArena-Pro tasks × 7 browser arms on Pi
(`claude-opus-5-5` by default; override with `--model`), **252 attempts**.

| Arms | Where |
| --- | --- |
| Aside, EgoLite | macOS agent host only (signed apps) |
| Playwright MCP, Kitsune, Chrome DevTools MCP, `mozilla/firefox-mcp`, `dh1011/firefox-mcp` | macOS, Windows or Linux agent host |

On Windows or Linux the default plan has the five portable arms: **180 attempts**. The local fixture track
(`local.py`, 12 loopback pages) was retired on 2026-12-02; its reports stay in [results](results/README.md).

**Task set: 36 tasks, a sample stratified over 18 sites; 28 test, 8 dev (paired in size with MiniWoB++'s 36-task `--all-tasks` set).**

- **Pool.** WebArena-Pro has 400 tasks on 20 sites. This harness grades only tasks whose every rubric node starts with
  a server-state or exact-answer check: 116 tasks, 85 of them on a single site
  ([pool](../testset/webarena-pro-pool.json)). `yt-lite` and `immich` have no such single-site task.
- **Sample.** Every site gets at least one task; remaining seats go by largest remainder in proportion to each site's
  single-site pool size. To preserve continuity with the 2026-12-03 20-task set, all 20 original tasks are kept and 16
  additional tasks are drawn with the same fixed seed:
  `python3 scripts/wap_manifest.py testset/webarena-pro-pool.json 42f4a076 testset/webarena-pro.json --sample 36 --base-sample 20 --seed 20261203`.
  No tool's results were used.
- **Why it changed.** The first set had 26 tasks on eight sites. In nine runs, 12 passed on every arm every time and
  13 failed on every arm every time; only `wap-077` changed, on the wording of the agent's answer. Eight of the 20
  come from that set (four from each group), because the draw ignores earlier results.
- **Checked without a model:**
  - All 85 single-site pool tasks prepare and grade, and none passes with no action (negative control).
  - Playwright MCP, Kitsune, `mozilla` and `dh1011` start signed in on each of the ten sites the first set did not
    use.
- **First run:** [2026-12-04, six arms](results/2026-12-04-webarena-pro-six-arm-claude.md). Nine tasks passed on every
  arm, eight on none, and three split; only `wap-204` (Penpot) separated tools.
- **Expect some failures that are not about the browser tool.** Both acidwave tasks need the content of songs. The
  mattermost task starts as an admin who is in no team (upstream's design).
- **Aside and EgoLite share one profile across all 18 sites, and cookies belong to the host, not the port.** Other
  sites' cookies can break a site: Penpot rejects more than 32, and an HttpOnly `session` cookie stops Aside signing in
  to Peppermint. Clear the app profile's `localhost` cookies before a run.
- Reports before 2026-12-03 use the 26 (or, on 2026-12-02, 13 of them).

Each attempt runs `pi --mode json --no-session` in an isolated `--agent-dir` (sharing `auth.json`, `models.json` and
`models-store.json` from `~/.pi/agent` or `PI_CODING_AGENT_DIR`, while isolating `mcp.json`, settings, extensions and
skills). MCP arms declare their tools directly (`exposure: "direct"`, `autoEnableCodemode: false`) with built-in tools
disabled; CLI arms (`aside`, `egolite`) run with `--no-mcp --tools bash`.
The starting arm rotates by task (Aside → EgoLite → Playwright MCP → Kitsune → mozilla → dh1011 → Chrome DevTools MCP).

## Setup

### 1. Agent host (macOS; for Windows see [Windows agent host](#windows-agent-host))

- Python 3.10+, Node/npm and `uv`
- A `pi` CLI authenticated (via `pi auth login` or provider API key env vars such as `ANTHROPIC_API_KEY`) with access to the chosen `--model`
- The signed Aside and EgoLite apps, installed and open, with `aside` and `ego-browser` on `PATH`

```sh
npm ci && npm run setup:firefox
# A separate checkout, not the user's running Kitsune installation:
git clone https://github.com/junyeong-nero/kitsune.git ../kitsune-bench-runtime
git -C ../kitsune-bench-runtime checkout 1104bad  # 0.9.0, the commit of the latest published run (2026-12-04)
uv sync --locked --directory ../kitsune-bench-runtime
export BENCH_KITSUNE_CHECKOUT="$(cd ../kitsune-bench-runtime && pwd)"

# The mozilla and dh1011 arms: built checkouts under one folder (commits of the 2026-12-02 run).
export BENCH_FAMILY_ROOT="$HOME/bench-family" && mkdir -p "$BENCH_FAMILY_ROOT" && cd "$BENCH_FAMILY_ROOT"
git clone https://github.com/mozilla/firefox-mcp mozilla_firefox-mcp && (cd mozilla_firefox-mcp && git checkout a8e26ab && npm ci && npm run build)
git clone https://github.com/dh1011/firefox-mcp dh1011_firefox-mcp && (cd dh1011_firefox-mcp && git checkout 64212a5 && npm ci && npm run build)
```

- To test another Kitsune build (for example main), check out that commit in the runtime checkout, run
  `uv sync --locked` there and name the commit in the run directory (`--out runs/<name>-<sha>`). `benchmark.py` prints
  `ready <sha>` for each Kitsune cell.
- Before any Kitsune cell runs, `benchmark.py` checks `uv sync --locked --check` on the checkout and stops on a stale
  `.venv`.
- `chrome-devtools` runs an isolated headless Chrome (`--headless=new`, temporary user-data-dir; override binary with
  `BENCH_CHROME`), injects WebArena-Pro cookies and `localStorage` over CDP, and attaches `chrome-devtools-mcp` via
  `--browserUrl`.
- `mozilla` and `dh1011` run in Playwright's Firefox on a throwaway profile, which the runner starts and signs in over
  WebDriver BiDi. `mozilla` attaches to it with `--connect-existing`; the `dh1011` extension is installed temporarily
  and paired by the runner.

> [!WARNING]
> - The Aside and EgoLite arms **use the active app profiles**. Use a dedicated OS account.
> - The other four arms use isolated headless Firefox. Kitsune gets a private bridge, home, token and ports per
>   attempt; the user's own Kitsune bridge and profiles are not touched.
> - Do not start a second benchmark on the same sites or profiles.

### 2. Site host

Use a disposable Linux Docker host, preferably separate from a memory-constrained agent host. Site resets destroy
changes. The 18 images take about 28 GB and the running sites about 5 GB of RAM. On the site host, in a checkout of
this repository (a Codespace of it works):

```sh
scripts/site_host.sh  # rerun after a restart; WAP_ROOT=<dir> clones Core somewhere other than ~/webarena-pro
```

Rerun it after a restart, but not during a run: it keeps an existing image store, clone and egress rules, and
`env start` leaves running sites up. In order, it:

- **In a Codespace** (`CODESPACES=true` or `/workspaces` exists) only, moves containerd's storage to a file system in
  `/tmp`, because the Docker image store (32 GB) is too small and `/tmp` has about 110 GB free. It stops dockerd and
  containerd, creates a 90 GB ext4 file `/tmp/ctrd.img`, attaches it with `losetup --find --show` (creating the free
  `/dev/loopN` node if the Codespace lacks it; the number differs between restarts) and mounts it on
  `/var/lib/containerd`. Nothing is deleted: a failed mount leaves the old store intact, with dockerd and containerd
  stopped until the next run. Then it starts containerd and dockerd (`--dns 168.63.129.16`). It prints whether it took
  this step.
- Installs `uv` if missing, clones WebArena-Pro to `~/webarena-pro` at `42f4a076`, runs
  `uv sync --python 3.12 --locked` and installs Playwright's Firefox.
- Starts the 18 sites: `WP_URL_MODE=port uv run webarena-pro env start acidwave mydrive … x-lite --wait-timeout 900`.
- Applies the egress rules of step 3 once the sites are ready.
- Prints each site's port and HTTP status, then `BENCH_WAP_CORE=<path>`: set that on the agent host too.

A directory in `/tmp` does not work in place of the image file: `/tmp` has default ACLs that the image layers
inherit, and containers then fail with `Permission denied`.

> [!WARNING]
> - **A Codespace restart costs about 15–20 minutes.** `/tmp` is emptied (the image file with about 28 GB of pulled
>   images, and `/tmp/wap_core.py`) and the egress rules are gone; `env start` for the 18 sites took about 15 minutes.
>   Rerun `scripts/site_host.sh` there and `scripts/forward_sites.sh` on the agent host.
> - **Codespaces spending limits stop the site host mid-run.** When the account reaches its limit, GitHub stops the
>   Codespace and `gh codespace ssh` fails with `HTTP 402: Usage of this codespace is currently disallowed: There is a
>   billing issue ...`. The next cell then hangs in `prepare` for up to 15 minutes
>   ([#172](https://github.com/junyeong-nero/kitsune-benchmark/issues/172)). Check the spending limit and remaining
>   usage before a run.

### 3. Block container internet egress

Needed for the flight-search task. Disable container internet egress on the site host while still allowing localhost and forwarded clients to reach the sites. Otherwise the flight-search backend geolocates the host, and prepare rejects any environment other than US/USD.

On a Docker host with the default `172.17.0.0/16` bridge and the iptables backend, the run used these rules;
`scripts/site_host.sh` inserts them in this order, and again when rerun after a host restart. On another bridge, adapt
them in the script. They affect every container on that bridge, not just the selected apps.

```sh
sudo iptables -I DOCKER-USER -s 172.17.0.0/16 -m conntrack --ctstate NEW ! -d 10.0.0.0/8 -j REJECT
sudo iptables -I DOCKER-USER -s 172.17.0.0/16 -d 172.16.0.0/12 -j RETURN
sudo iptables -I DOCKER-USER -s 172.17.0.0/16 -d 192.168.0.0/16 -j RETURN
```

### 4. Connect the agent host to the sites

**Local Core:** put `uv` on `PATH` and leave `BENCH_WAP_SSH` unset.

**Codespace:** run `scripts/site_host.sh` there, then on the agent host:

```sh
export CS=your-codespace-name
scripts/forward_sites.sh
export BENCH_WAP_SSH="gh codespace ssh -c $CS --" BENCH_WAP_SCRIPT=/tmp/wap_core.py
export BENCH_WAP_CORE=/absolute/remote/path/to/webarena-pro-core  # as printed by site_host.sh
```

`scripts/forward_sites.sh` copies `framework/wap_core.py` to `/tmp/wap_core.py` in the Codespace, starts the
SSH forward (`-N -L`) of the 18 site ports in the background and records its PID in `/tmp/forward_sites.$CS.pid`
(log next to it). Stop it with `kill -- -"$(cat /tmp/forward_sites.$CS.pid)"`.

The runner does not start, pay for or stop a Codespace.

> [!WARNING]
> Forward the ports over SSH (`-L`), not with `gh codespace ports forward`. Under parallel load, that
> forwarder drops requests: in four tabs walking Travelmap pages, 6–7 of 189 page requests never reached the
> site and timed out after 15 s, in each of two runs. Over SSH it was 0 of 189, also twice (kitsune#605).
> `gh codespace cp` fails on a remote `/tmp` path, hence the `ssh … cat` copy in `forward_sites.sh`.

## Run

```sh
python3 benchmark.py                                                   # print the plan; no model/browser/site access
python3 benchmark.py --execute --task wap-199 --out runs/smoke         # optional one-task smoke
python3 benchmark.py --execute                                         # full matrix on default model (claude-opus-5-5)
python3 benchmark.py --execute --model anthropic/claude-opus-5-5:high  # override model / thinking level
```

`--task`, `--harness` and `--arm` repeat and combine; a subset keeps the full matrix's order.
`npm run benchmark -- <args>` is equivalent on macOS and Linux.

**Billing and credentials**

- Pi uses credentials from `~/.pi/agent/auth.json` (or `PI_CODING_AGENT_DIR/auth.json`) and forwarded provider env vars
  (such as `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`).
- There is no per-attempt spending cap. `cost_usd` is Pi's client-side estimate summed across assistant turns.

**Output and stopping**

- Each execution creates a **new** directory (default `runs/<timestamp>`) with `plan.json`, one private transcript per cell
  and a flushed `results.jsonl`.
- Each Kitsune attempt keeps `<attempt>-runtime/` next to its transcript: `bridge.log`, `firefox.log` and
  `audit.json` (the bridge's command audit, without typed values or secrets). Start there when a Kitsune cell fails.
- A graded failure or a 600-second agent timeout does not stop the matrix.
- A Claude cell without a `result` event (a timeout or an agent crash) has its `tokens` summed from the stream's API
  requests, with `output` and `cost_usd` empty and `usage_source: partial_stream`. `summary.py` counts timeouts apart
  from other errors and leaves partial usage out of input and receipts unless given `--include-partial-usage`.
- Infrastructure errors, other agent errors and `billing_mismatch` **stop** it for inspection. Never read a partial run as failures.
- **To stop a run**, also one started in the background (`nohup … &`), send SIGTERM: `kill <benchmark.py pid>`.
  The current cell's browser runtime and agent are torn down, `results.jsonl` ends with a `stopped` row and the exit
  status is 130.
- There is no automatic quota retry or resume; rerun the remaining cells with filters into a new `--out`.
- **Do not publish the raw output directory:** it may contain site data and auth material.

**Before and after**

- **Before:** check credentials, API balance and subscription quota, site availability, disk and memory.
- **After:** stop port forwarding, then stop or delete the disposable site host and its private `/tmp/wap-bench/` auth states.

## Measurement

- Every attempt recreates its sites from seed and signs the assigned browser in **before** the timer starts.
- Core grades the final server state and/or the `FINAL ANSWER:` value. No credit comes from agent claims or a trajectory judge.
- A failed rubric node's `cause` names the backend or answer check that failed it. An `llm_judge configuration_error`
  in the `reason` of older results is expected, not a setup problem: no judge is configured, and it could not award credit.
- `agent_seconds` excludes setup and grading.
- `input` includes cache reads; `cached_input` is a subset of it, not additional tokens.
- A tool call is not a click: CLI scripts and Kitsune Python calls can batch several operations.
- `claude-api` and `claude` are reported as separate cohorts, even though the harness is identical.

The [task manifest](../testset/webarena-pro.json) gives the selection criteria.

## Policy compliance and execution boundary

Every cell transcript is audited by `framework/compliance.py` for two policy rules across all arms (CLI `./browser`,
Kitsune Python, Playwright `browser_run_code`, and MCP tools):

- **`page_evaluation` (#190):** direct eval MCP tools (`evaluate_script`, `browser_evaluate`, `eval`,
  `Runtime.evaluate`, `execute_script`) and code-embedded page evaluation calls (`page.evaluate`, `frame.evaluate`,
  `locator.evaluate`, `evaluateAll`, `evaluateHandle`, `$eval`, `$$eval`, `eval_on_selector`,
  `cdp("Runtime.evaluate", ...)`, `b.eval`, `t.eval`, `tab.eval`, `page.addScriptTag`, `page.addInitScript`).
  Harmless mentions in strings/comments and non-invoked property checks (e.g. `typeof page.evaluate`,
  `locator.textContent()`, `page.title()`, `t.info()`) are not flagged.
- **`filesystem` (#208):** agent-authored file access in Python (`open`, `io.open`, `codecs.open`, `pathlib.Path`
  operations, `os.*` file operations, `shutil.*`, `tempfile.*`, `sqlite3.connect` except `:memory:`, `fileinput`, and
  dynamic imports/reflection such as `__import__`, `importlib.import_module`, `getattr(builtins, ...)`), JavaScript
  (`require('fs')`/`node:fs`/`fs/promises`, `import('fs')`, `fs.*`, `Deno.write*`/`read*`, `Bun.write`/`file`), and
  shell (`bash` commands other than `./browser '<js>'`, redirections `>`/`>>`/`<`, file utilities).

Each finding is paired strictly by `toolCallId` and classified into a non-overlapping per-(call, rule) status separate
from `tool_errors`:

- **`confirmed`:** statically clear forbidden operation whose tool call completed without error or interruption.
- **`attempted`:** statically clear forbidden operation whose tool call errored, timed out, hit an operation limit
  (`script_operation_limit`, `script_timeout`), or was aborted/unpaired without a `tool_execution_end`.
- **`indeterminate`:** dynamic or unresolvable target (e.g. `getattr(t, name)(...)`, `obj[fn](...)`, dynamic import
  variable), optional call with unconfirmed execution (`page.evaluate?.(...)`), or an eval tool end seen without start
  arguments/metadata.

Compliance diagnostics are strictly sanitized: `results.jsonl` and exported CSVs record only counts, status
(`clean` | `review_required`), `policy_review_required`, null-device exception counts, and safe event metadata
(`rule`, `status`, `kind`, `tool`, `tool_call_id`)—never file paths, code snippets, shell commands, URLs, cookies,
credentials, or page data. Raw grades (`score`, `graded`, `status`) and `tool_errors` are never altered.

**Comparable agent boundary**

- Each attempt separates harness-owned state (`wap/`, `<site>.json`, `storage-state.json`, and `pi-agent/` with
  `auth.json` and `mcp.json`) under a private `harness/` directory (`0o700`) from the agent subprocess working
  directory `agent/`.
- Before launching the agent on POSIX, `agent/` is locked read-only (`0o500`)—empty for MCP arms, and containing only
  the read-only executable `./browser` wrapper (`0o500`) for CLI arms (`aside`, `egolite`)—then restored to `0o700`
  before cleanup. Harness setup and teardown calls (`pre_login`, `aside_target`, `wap_login.js`, cookie expiry, `close`)
  run outside the agent transcript.
- Before launching the agent on Windows, `agent/` is write-restricted using built-in `icacls` (no elevation required on
  the user-owned temp directory) by applying an inheritable deny ACE `(OI)(CI)(W,DC)` for the current user—resolved as
  `*<SID>` via `whoami /user /fo csv /nh`, falling back to validated `USERDOMAIN\USERNAME` or `USERNAME`. Because
  `WRITE_DAC` is intentionally preserved (not denied), unprivileged teardown reliably removes the deny ACE via
  `icacls <agent> /remove:d <principal>` and clears read-only attributes in `finally:` before `TemporaryDirectory`
  cleanup, including after errors, timeouts, or interrupts. If `icacls` or principal lookup is unavailable or denied by
  host policy, the runner logs a sanitized warning (without paths or secrets) and falls back cleanly while keeping
  `harness/` directory separation and post-hoc compliance auditing active.

**Documented unavoidable exceptions**

- **Null device:** writes/redirections to `/dev/null`, `os.devnull`, or `NUL`/`nul` (including `2>/dev/null` or
  `>/dev/null` on `./browser '...'`) are recorded under `exceptions.null_device` rather than counted as filesystem
  violations.
- **CLI wrapper:** invoking `./browser '<js>'` in CLI arms (`aside`, `egolite`) is authorized; its JavaScript argument
  is still audited for both `page_evaluation` and `filesystem`.
- **Runtime `TMPDIR`/IPC:** OS temp directories and local IPC sockets/pipes used internally by the browser runtime,
  MCP server, or Pi harness are outside agent-authored code.

**Review before pooling:** any cell with `policy_review_required: true` must be reviewed and separated rather than
silently pooled into comparative numbers. `summary.py` prints `policy_review: N` whenever a group contains flagged
cells, exports compliance columns alongside unchanged raw grades, and supports `--exclude-flagged` to exclude flagged
cells from aggregated summary output.

## Windows agent host

The agent, the browsers and the MCP servers run on Windows; the sites stay on a Linux Docker host (a Codespace works).
The default plan has Playwright MCP, Kitsune, `mozilla` and `dh1011`. **Only the Playwright and Kitsune arms have been
run on Windows** (in the retired local track); the `mozilla` and `dh1011` setup code is written to be portable but is
untested there. Start with `--arm playwright --arm kitsune`.

Install `pi` and authenticate with `pi auth login` (or export the provider API key env var). Install `gh` and sign in
for the Codespace connection.

```powershell
npm ci
$env:PLAYWRIGHT_SKIP_BROWSER_GC = "1"; npx playwright install firefox
uv sync --locked --directory C:\path\to\kitsune
$env:BENCH_KITSUNE_CHECKOUT = "C:\path\to\kitsune"

# Sites in a Codespace (set up as in steps 2-3 above):
$env:CS = "your-codespace-name"
Get-Content framework\wap_core.py | gh codespace ssh -c $env:CS -- 'cat > /tmp/wap_core.py'
$env:BENCH_WAP_SSH = "gh codespace ssh -c $env:CS --"
$env:BENCH_WAP_SCRIPT = "/tmp/wap_core.py"
$env:BENCH_WAP_CORE = "/absolute/remote/path/to/webarena-pro-core"
# In another terminal, leave running:
$fwd = 9401,6001,9201,4801,6101,9001,5101,7301,3101,9301,3001,4601,7001,3201,9101,5201,4701,7101 | ForEach-Object { '-L', "${_}:localhost:${_}" }
gh codespace ssh -c $env:CS -- -N @fwd

uv run --no-project python benchmark.py --execute --arm playwright --arm kitsune --task wap-199  # smoke
uv run --no-project python benchmark.py --execute --arm playwright --arm kitsune
```

- If `pi` resolves to a `.cmd` or `.bat` shim, set `BENCH_PI` to a native `pi` executable. `cmd.exe` cannot pass
  the multi-line prompt.
- A Codespace's `/tmp` is emptied when it restarts: rerun `scripts/site_host.sh` there and copy `wap_core.py` again.
- `npm run setup:firefox` and `npm run benchmark` use POSIX shell syntax; use the commands above instead.
- For the `mozilla` and `dh1011` arms, build the two checkouts as in step 1 and set `BENCH_FAMILY_ROOT`.
- Each attempt enforces a write-restricted `agent/` working directory using built-in `icacls` (`(OI)(CI)(W,DC)`,
  leaving `WRITE_DAC` intact so unprivileged teardown removes the deny ACE with `/remove:d` before `TemporaryDirectory`
  cleanup). If `icacls` is unavailable or blocked by host policy, the runner logs a sanitized warning and continues with
  `harness/` separation and post-hoc compliance auditing still active.

## Analysis and tests

```sh
python3 summary.py runs/<timestamp>/results.jsonl --csv metrics.csv  # summary + shareable metrics, no transcripts
python3 summary.py metrics.csv --exclude-flagged                     # exclude policy_review_required cells from aggregates
python3 -m unittest discover -s tests -v                             # offline; no agent, browser or credentials
```
