#!/usr/bin/env bash
# Run ON THE LINUX COMPUTER: ask who hosts in a small window, by touch or trackpad in Game Mode. Prints host or join.
#   deck/ask_mode.sh "<what 'This computer' means here>"
# No answer in 15 s means the emulator hosts.
HERE_HOSTS="${1:-Union Circle, raids and Link Trade hosted on the emulator.}"
CHOICE="$(zenity --question --switch --title="LDN Bridge" --width=420 --timeout=15 \
  --text="Who hosts the local session?\n\nEmulator: $HERE_HOSTS\nSwitch: join a session the Switch hosts." \
  --extra-button="Emulator hosts" --extra-button="Switch hosts" 2>/dev/null)"
if [ "$CHOICE" = "Switch hosts" ]; then echo join; else echo host; fi
