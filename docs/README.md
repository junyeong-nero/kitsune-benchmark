# Benchmark documentation

[Project README](../README.md)

| Page | Contents |
| --- | --- |
| [running.md](running.md) | Setup (agent host on macOS or Windows, site host), billing order and guards, output handling, measurement rules, analysis and tests |
| [wap-099-diagnostic.md](wap-099-diagnostic.md) | Opt-in offline secondary diagnostic for `wap-099` answer-format ambiguity (#203); non-official, synthetic examples only |
| [results/](results/README.md) | Reports from the current suite, and from the local fixture track retired on 2026-12-02 |
| [archive/](archive/README.md) | Reports from retired harnesses, kept as records |

Source layout:

| Path | Role |
| --- | --- |
| `benchmark.py` | Plans or executes the matrix |
| `framework/` | One attempt: site reset and login, browser arm, Pi invocation, transcript parsing, grading. `family.py` and `gecko.mjs` set up the `mozilla` and `dh1011` arms |
| `scripts/` | `kitsune_runtime.py`: private Kitsune bridge + headless Firefox per attempt. `figure.py` (with `figure-icons/`): summary figures (SVG) from reports' metrics CSVs. `mcp_tools_cost.py`: `tools/list` token cost of an MCP server. `wap_manifest.py`: writes the task manifest from the pool of gradable tasks. `wap099_diagnostic.py`: opt-in offline secondary diagnostic for `wap-099` answers (#203). `site_host.sh`, `forward_sites.sh`: site-host bring-up and the agent host's SSH forward ([running](running.md#2-site-host)) |
| `testset/webarena-pro.json` | 36-task manifest, extending the 2026-12-03 20-task set from `webarena-pro-pool.json` (26 tasks on eight sites until 2026-12-02) |
| `summary.py` | Summaries and shareable CSV from `results.jsonl` |
| `tests/` | Offline tests |
