#!/usr/bin/env bash
# Run ON THE LINUX COMPUTER, no sudo: play Ryujinx on a Windows PC through Moonlight, with the bridge running here next
# to the Switch (docs/WINDOWS.md). The "Stream with LDN Bridge" Steam shortcut runs this, so it works in Game Mode.
# Asks who hosts, starts the bridge for the PC (LDN_WINDOWS=1), then streams [stream] app from [stream] host.
# Ending the stream stops the bridge. LDN_MODE=host or LDN_MODE=join skips the question.
set -uo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."

setting() {
  .venv/bin/python3 -c 'import sys, tomllib
print(tomllib.load(open("config.toml", "rb")).get("stream", {}).get(sys.argv[1], ""))' "$1"
}

fail() {
  echo "$1" >&2
  zenity --error --title="LDN Bridge" --width=420 --text="$1" 2>/dev/null
  exit 1
}

HOST="$(setting host)"
APP="$(setting app)"
APP="${APP:-Ryujinx (LDN Bridge)}"
[ -n "$HOST" ] || fail "Set host under [stream] in config.toml: the PC's name or address, as Moonlight shows it."

MOONLIGHT="$(setting moonlight)"
if [ -n "$MOONLIGHT" ]; then
  read -ra MOONLIGHT <<< "$MOONLIGHT"
elif flatpak info com.moonlight_stream.Moonlight >/dev/null 2>&1; then
  MOONLIGHT=(flatpak run com.moonlight_stream.Moonlight)
elif command -v moonlight >/dev/null; then
  MOONLIGHT=(moonlight)
else
  fail "Moonlight isn't installed. Install it from Discover, pair it with the PC, then try again."
fi

if [ -z "${LDN_MODE:-}" ]; then
  LDN_MODE="$(bash deck/ask_mode.sh "host in the game on the PC, and join from the Switch.")"
fi
export LDN_MODE LDN_WINDOWS=1
echo "Mode: $LDN_MODE"

bash deck/bridge.sh start
trap 'bash deck/bridge.sh stop' EXIT

# In the background so a close request from Steam runs the trap straight away.
"${MOONLIGHT[@]}" stream "$HOST" "$APP" &
STREAM_PID=$!
trap 'kill "$STREAM_PID" 2>/dev/null; exit 0' HUP INT TERM
wait "$STREAM_PID"
