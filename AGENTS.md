# AGENTS.md

## The operator's Kitsune bridge is not a benchmark leftover

The operator uses Kitsune in their own browser while benchmarks run. Its bridge listens on the default ports
**47651 (HTTP) and 47652 (WebSocket)** with `~/.kitsune` as its home. It may run from any checkout or venv,
including `/tmp/mcp158/...` or another path a benchmark also uses, so the command line says nothing about who owns it.

- Never stop a `kitsune.bridge` process (or any process) because its name or path looks like a benchmark leftover.
- Before killing a Kitsune bridge, check its ports with `lsof -nP -a -p <pid> -iTCP -sTCP:LISTEN`. If it listens on
  47651 or 47652, leave it running. Do not run `kitsune-bridge stop` or `POST /api/shutdown` against the default ports.
- Clean up only the processes you started: stop runtimes through their own teardown, or by the PID or private
  `KITSUNE_HOME/bridge.pid` that your run recorded.
- Every Kitsune MCP server or Python client a benchmark starts must use a private `KITSUNE_HOME`, ports other than
  47651/47652 and its own token (see `four-way/scripts/kitsune_runtime.py`, `scripts/mcp_tools_cost.py`). A Kitsune
  server started with default settings replaces the operator's bridge when its build differs.
