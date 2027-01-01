#!/usr/bin/env bash
# Bring up the 18 WebArena-Pro sites on the site host (docs/running.md, Setup steps 2-3). Run it ON the site host;
# rerun it after a Codespace restart, but not during a run (it keeps an existing store, clone and egress rules).
# In a Codespace (CODESPACES=true or /workspaces exists) containerd's storage first moves to a loop-mounted
# file in /tmp.
set -euo pipefail

WAP_ROOT="${WAP_ROOT:-$HOME/webarena-pro}"
WAP_COMMIT=42f4a076
STORE_IMG=/tmp/ctrd.img
STORE_DIR=/var/lib/containerd
SITES=(acidwave:9401 mydrive:6001 erp-next:9201 firefly:4801 metabase:6101 penpot:9001 mattermost:5101 notion:7301
       nextcloud:3101 peppermint:9301 flight-search:3001 jobportal:4601 minerva-lite:7001 password-manager:3201
       pipedrive:9101 thunderbird:5201 travelmap:4701 x-lite:7101)

if [ "${CODESPACES:-}" = true ] || [ -d /workspaces ]; then
  echo "Codespace: containerd's storage goes to $STORE_IMG"
  loop=$(sudo losetup -j "$STORE_IMG" 2>/dev/null | cut -d: -f1 | head -n1 || true)
  if [ -z "$loop" ] || [ "$(findmnt -no SOURCE "$STORE_DIR" 2>/dev/null || true)" != "$loop" ]; then
    sudo pkill -x dockerd || true; sudo pkill -x containerd || true; sleep 3; sudo rm -f /var/run/docker.pid
    if [ ! -f "$STORE_IMG" ]; then
      sudo truncate -s 90G "$STORE_IMG.new" && sudo mkfs.ext4 -q -F "$STORE_IMG.new"
      sudo mv "$STORE_IMG.new" "$STORE_IMG"
    fi
    loop=$(sudo losetup -j "$STORE_IMG" | cut -d: -f1 | head -n1)
    if [ -z "$loop" ]; then
      # The free loop device may have no /dev node in a Codespace, and its number changes between restarts.
      free=$(sudo losetup --find); [ -b "$free" ] || sudo mknod -m 660 "$free" b 7 "${free#/dev/loop}"
      loop=$(sudo losetup --find --show "$STORE_IMG")
    fi
    # Mount over the old store. Nothing is deleted: a failed mount leaves the old store intact, with Docker stopped.
    sudo mount "$loop" "$STORE_DIR"
  fi
  if ! pgrep -x containerd >/dev/null; then sudo sh -c 'nohup containerd > /tmp/containerd.log 2>&1 &'; sleep 4; fi
  if ! pgrep -x dockerd >/dev/null; then
    sudo sh -c 'nohup dockerd --containerd /run/containerd/containerd.sock --dns 168.63.129.16 \
      > /tmp/dockerd.log 2>&1 &'
  fi
  for _ in $(seq 60); do sudo docker info >/dev/null 2>&1 && break; sleep 1; done
  sudo docker info >/dev/null
else
  echo "Not a Codespace: the image store is left where it is"
fi

export PATH="$HOME/.local/bin:$PATH"  # uv's install location; absent from PATH in non-login ssh sessions
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh

[ -d "$WAP_ROOT/.git" ] || git clone https://github.com/McGill-NLP/webarena-pro.git "$WAP_ROOT"
git -C "$WAP_ROOT" checkout -q "$WAP_COMMIT"
cd "$WAP_ROOT/webarena-pro-core"
uv sync --python 3.12 --locked
PLAYWRIGHT_SKIP_BROWSER_GC=1 uv run python -m playwright install firefox
WP_URL_MODE=port uv run webarena-pro env start "${SITES[@]%%:*}" --wait-timeout 900

# Block container internet egress once the sites are up (step 3). Inserted in the guide's order, so the two RETURN
# rules end up above the REJECT; if only some are present, all three are replaced to keep that order.
RULES=("-s 172.17.0.0/16 -m conntrack --ctstate NEW ! -d 10.0.0.0/8 -j REJECT"
       "-s 172.17.0.0/16 -d 172.16.0.0/12 -j RETURN"
       "-s 172.17.0.0/16 -d 192.168.0.0/16 -j RETURN")
present=0
for rule in "${RULES[@]}"; do
  # shellcheck disable=SC2086
  sudo iptables -C DOCKER-USER $rule 2>/dev/null && present=$((present + 1))
done
if [ "$present" -ne ${#RULES[@]} ]; then
  for rule in "${RULES[@]}"; do
    # shellcheck disable=SC2086
    while sudo iptables -C DOCKER-USER $rule 2>/dev/null; do sudo iptables -D DOCKER-USER $rule; done
  done
  for rule in "${RULES[@]}"; do
    # shellcheck disable=SC2086
    sudo iptables -I DOCKER-USER $rule
  done
fi

for site in "${SITES[@]}"; do
  code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "http://localhost:${site#*:}/" || true)
  printf '%-17s %s  HTTP %s\n' "${site%%:*}" "${site#*:}" "$code"
done
echo "BENCH_WAP_CORE=$PWD"
