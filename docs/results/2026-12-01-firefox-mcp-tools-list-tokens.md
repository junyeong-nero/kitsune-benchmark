# Fixed cost of Firefox-family MCP servers: `tools/list` tokens

[Result reports](README.md) · Issue #158, step 1 · Data: [CSV](2026-12-01-firefox-mcp-tools-list-tokens.csv)

**Outcome: reject the fixed-cost claim.** Kitsune's `tools/list` + `initialize` instructions cost 3,686 tokens. Two
servers with comparable browsing ability (navigate, read, click, type, tabs) are lower by more than 10%:
`dh1011/firefox-mcp` (904, −75%) and `sh6drack/zen-mcp` (2,656, −28%). Kitsune is third of eight, and about half of
Playwright MCP (6,796) and `mozilla/firefox-mcp` (7,978). Per the issue's criteria, look at read cost (step 2) before
claiming anything about efficiency.

## Method

- Date 2026-12-01, macOS. Each server started with its README's default stdio command and no options other than
  `--headless` (mozilla) and the local track's Playwright flags; no browser extension was connected.
- Client: `scripts/mcp_tools_cost.py` sends `initialize`, `notifications/initialized` and `tools/list` (following
  `nextCursor`) over stdio and saves the raw result.
- Tokenizer: Anthropic `count_tokens` API, model `claude-opus-5-5`, for all servers.
  - `tool_tokens` = tokens of a one-word request with the tool definitions (`name`, `description`, `inputSchema`) minus
    the same request without tools.
  - `instructions_tokens` = the same difference with the server's `initialize.instructions` as system text (Claude
    Code includes these).
  - `total_net_of_preamble` subtracts 314 tokens: what a single empty tool adds, i.e. the tool-use system preamble that
    every server pays equally. The ranking and verdict are the same with or without it.
- Raw `tools/list` JSON and per-server rows: `artifacts/issue-158/` (not committed).

## Results

| Server | Commit / version | Browsing comparable | Tools | Tool tokens | Instr. tokens | **Total** | Net of preamble | vs Kitsune |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [`dh1011/firefox-mcp`](https://github.com/dh1011/firefox-mcp) | `64212a5` (v0.1.3) | yes | 1 | 745 | 159 | **904** | 590 | −75% |
| [`sh6drack/zen-mcp`](https://github.com/sh6drack/zen-mcp) | `76aa1e7` (v1.2.3) | yes | 20 | 2,656 | 0 | **2,656** | 2,342 | −28% |
| Kitsune | `2da5551` (v0.8.3-18) | yes | 6 | 3,410 | 276 | **3,686** | 3,372 | — |
| [`spaxe-dev/zen-mcp`](https://github.com/spaxe-dev/zen-mcp) | `d5d6021` (v0.6.3-8) | partial¹ | 17 | 6,301 | 403 | **6,704** | 6,390 | +82% |
| Playwright MCP (reference) | npm 0.0.83 | yes | 25 | 6,796 | 0 | **6,796** | 6,482 | +84% |
| [`mozilla/firefox-mcp`](https://github.com/mozilla/firefox-mcp) | `faddb6a` (v0.11.1-8) | yes | 37 | 7,463 | 515 | **7,978** | 7,664 | +116% |
| [`Paxxio-Pty-Ltd/firefox-mcp`](https://github.com/Paxxio-Pty-Ltd/firefox-mcp) | `e7a5131` (0.6.0) | yes | 30 | 10,716 | 0 | **10,716** | 10,402 | +191% |
| [`ThinkerYzu/foxmcp`](https://github.com/ThinkerYzu/foxmcp) | `57d39b8` (v1.7.0-22) | partial² | 49 | 18,975 | 0 | **18,975** | 18,661 | +415% |
| [`JayQuan-McCleary/ZenLink-MCP`](https://github.com/jayquan-mccleary/zenlink-mcp) | `cf29ada` (v2.1.3) | — | — | — | — | **did not start**³ | — | — |

1. `spaxe-dev/zen-mcp` exposes spaces, tabs and reads by default; click and type are reachable only through the
   `zen_tools_search` / `zen_tools_use` meta-tools, whose schemas cost tokens at call time.
2. `ThinkerYzu/foxmcp` has no click or type tool; those need `content_execute_script`. About half its tools are
   outside browsing (bookmarks, history, containers, windows, profiles).
3. ZenLink's `pyproject.toml` asks for `mcp[cli]>=1.2.0`, which now resolves to `mcp` 2.x, where
   `mcp.server.fastmcp` no longer exists: the server exits on import. Left out, not counted as zero. For reference only,
   with `mcp<2` pinned it lists 107 tools costing 24,605 tokens.

## Reading

- The two cheaper servers take opposite routes: `dh1011` uses one command-language tool (`goto`, `click`, `fill`,
  `tab …`, `get text` in one string); `sh6drack` has 20 small tools with short schemas. About 60% of Kitsune's
  net tool tokens (1,816) are `browser_run_python`'s description of the Python API; the other five tools cost
  185–302 each.
- Kitsune's 276-token instructions are 7% of its total; dropping them alone would not reach either cheaper server.

## Limits

- Fixed cost only. A one-tool or small-schema server can cost more calls and larger responses per task; steps 2 (read
  cost on frozen fixture pages) and 3 (task cost) of #158 cover that.
- Claude Code can defer MCP tool definitions behind tool search when many tools are connected; this measures the
  undeferred cost.
- Servers ran at default branch heads on 2026-12-01 (see commits), not necessarily at a release tag.
