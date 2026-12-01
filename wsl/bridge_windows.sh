#!/usr/bin/env bash
# Run IN WSL, no sudo, after wsl/load_mt76.sh: run the bridge for an emulator on Windows, until Ctrl+C.
#   bash wsl/bridge_windows.sh [join|host]
# join (default): the Switch hosts. The bridge keeps looking for its session and rejoins after a disconnect.
# host: the emulator hosts and the Switch joins.
# Run windows/ldn_tunnel.py on Windows too.
set -uo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
case "${1:-join}" in
  join) COMMAND="switch-hosts --no-wait" ;;
  host) COMMAND=emulator-hosts ;;
  *) echo "usage: wsl/bridge_windows.sh [join|host]" >&2; exit 2 ;;
esac
trap 'exit 0' INT TERM
while :; do
  .venv/bin/python -u -m ldn_bridge bridge $COMMAND --windows
  sleep 3
done
