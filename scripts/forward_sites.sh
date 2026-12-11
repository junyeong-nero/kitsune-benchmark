#!/usr/bin/env bash
# Connect this agent host to the sites in Codespace $CS (docs/running.md, Setup step 4): copy wap_core.py to the
# Codespace's /tmp and forward the 18 site ports over SSH (-L) in the background, recording the forward's PID.
# Stop the forward with: kill -- -"$(cat /tmp/forward_sites.$CS.pid)"
set -euo pipefail

CS="${CS:?export CS=your-codespace-name}"
PORTS=(9401 6001 9201 4801 6101 9001 5101 7301 3101 9301 3001 4601 7001 3201 9101 5201 4701 7101)
PID_FILE="/tmp/forward_sites.$CS.pid"
LOG_FILE="/tmp/forward_sites.$CS.log"
REPO="$(cd "$(dirname "$0")/.." && pwd)"

# `gh codespace cp` fails on a remote /tmp path, hence the ssh ... cat copy.
gh codespace ssh -c "$CS" -- 'cat > /tmp/wap_core.py' < "$REPO/four-way/framework/wap_core.py"

if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "forward already running: PID $(cat "$PID_FILE") ($PID_FILE)"
  exit 0
fi
forwards=()
for p in "${PORTS[@]}"; do forwards+=(-L "$p:localhost:$p"); done
set -m  # own process group, so `kill -- -PID` also stops the ssh child of gh
nohup gh codespace ssh -c "$CS" -- -N "${forwards[@]}" < /dev/null > "$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"
echo "forward started: PID $! ($PID_FILE, log $LOG_FILE)"
