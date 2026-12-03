# Benchmark documentation

[Project README](../README.md)

| Page | Contents |
| --- | --- |
| [running.md](running.md) | Setup (agent host on macOS or Windows, site host), billing order and guards, output handling, measurement rules, analysis and tests |
| [results/](results/README.md) | Reports from the current suite, and from the local fixture track retired on 2026-12-02 |
| [archive/](archive/README.md) | Reports from retired harnesses, kept as records |

Source layout:

| Path | Role |
| --- | --- |
| `benchmark.py` | Plans or executes the matrix |
| `four-way/framework/` | One attempt: site reset and login, browser arm, Claude Code invocation, transcript parsing, grading. `family.py` and `gecko.mjs` set up the `mozilla` and `dh1011` arms |
| `scripts/` | `mcp_tools_cost.py`: `tools/list` token cost of an MCP server. `wap_manifest.py`: writes the task manifest from a WebArena-Pro checkout |
| `four-way/scripts/figure.py`, `four-way/figure-icons/` | A report's summary figure (SVG) from its metrics CSV |
| `four-way/testset/webarena-pro.json` | 33-task manifest (a different 26 until 2026-12-02) |
| `summary.py` | Summaries and shareable CSV from `results.jsonl` |
| `tests/` | Offline tests |
