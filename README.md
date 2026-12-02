<div align="center">

# LDN Bridge

**Local wireless play between an unmodified Nintendo Switch and Ryujinx, on a Linux PC or streamed to one from Windows.**

![Testing only](https://img.shields.io/badge/status-testing%20only-red)
![Provided as is](https://img.shields.io/badge/provided-as%20is-lightgrey)
![Platform: Linux](https://img.shields.io/badge/platform-Linux%20%7C%20Steam%20Deck-555555)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)
![License: GPLv3](https://img.shields.io/badge/license-GPLv3-blue)

[Highlights](#highlights) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Playing](#playing) ·
[Streaming from a Windows PC](#streaming-from-a-windows-pc) · [Compatibility](#compatibility) · [Roadmap](#roadmap) ·
[Troubleshooting](#troubleshooting)

</div>

> [!CAUTION]
> **This project is for testing only and is provided as is, with no support.**
>
> **You must dump your own game and keys from your own Switch running custom firmware.** This project includes no game
> files, firmware, keys, passphrases or emulator builds.
>
> **Don't ask how to dump games or keys, or where to get them or an emulator.** That is out of scope for this project,
> and those questions won't be answered.

## Highlights

- **Real local wireless, no console mods.** The Switch talks to the PC exactly as it would to another Switch nearby.
- **Either side can host.** The emulator hosts by default, and the Switch joins. Join mode handles sessions the Switch
  hosts.
- **Turn-based searches work.** Searches where both consoles look for each other, like a Link Trade with a code,
  connected in 2 to 14 seconds in testing, depending on the game.
- **One shortcut.** **Play with LDN Bridge** asks who hosts, starts the bridge and the emulator, and stops the bridge when
  you close the game. It works from Steam Deck Game Mode.
- **Self-healing adapter.** The bridge resets the USB adapter before hosting, finds it again whatever its number, and
  restarts after a disconnect.
- **Not tied to one game.** Each game supplies its own passphrase and ID in `config.toml`.
- **Or play on a stronger PC.** Ryujinx can run on a Windows PC and stream to a Steam Deck with Moonlight, while the
  bridge and adapter stay on the Deck next to the Switch.

## How it works

Nintendo's local wireless (LDN) and the `ldn_mitm` multiplayer mode in Ryujinx use different protocols, so an emulator
can't normally see a nearby Switch. LDN Bridge connects the two.

A USB Wi-Fi adapter speaks Nintendo's over-the-air protocol through kinnay's [`ldn`](https://github.com/kinnay/LDN)
library. In **host mode** the game on the emulator hosts a session, and the adapter offers it to the Switch over the air.
In **join mode** the adapter joins a session the Switch hosts, and the emulator sees it as a LAN session. Only discovery
and membership are translated. Game traffic passes through unchanged.

```
                             Linux PC
           ┌──────────────────────────────────────────┐
 Switch ~~~│~~> USB adapter <-> LDN Bridge <-> Ryujinx│
           │                                  ldn_mitm│
           └──────────────────────────────────────────┘
```

[Design notes](docs/DESIGN.md) and [protocol notes](docs/LDN_MITM_PROTOCOL.md) go into detail.

## Requirements

| | |
| --- | --- |
| **Computer** | A Linux PC with Python 3.11 or later. A Steam Deck works. |
| **Adapter** | A USB Wi-Fi adapter with monitor mode and injection, and a Linux driver. See [Tested with](#tested-with). |
| **Emulator** | Ryujinx with `ldn_mitm` mode. Ryubing 1.3.3 is the tested build; 1.4.0 has worked for Link Trades. |
| **Optional** | A Windows PC to run Ryujinx on instead, streamed to the Linux PC. See [Streaming from a Windows PC](#streaming-from-a-windows-pc). |
| **Game and keys** | Your own, dumped from your own Switch running custom firmware, with compatible updates on both sides |
| **Once per game** | The .NET 9 SDK (Ryujinx 1.3.3) or .NET 10 SDK (1.4.0), to build the capture that records the game's local wireless passphrase |

## Quick start

1. Put the project at `~/ldn-bridge` or in Downloads, plug in the adapter, and close Ryujinx.
2. Run `bash install.sh` from the project folder, or double-click it in Desktop Mode. It sets up the Python environment,
   the adapter, `config.toml`, Ryujinx's network settings and the shortcuts, asks for your password once, and lists
   anything left to do.
3. Capture the game's passphrase ([setup guide, section 4](docs/SETUP.md#4-capture-the-passphrase)). Put it in
   `config.toml` as `password_hex`, and the game's ID (`lcid=` in the capture) under `[game]` as
   `local_communication_id`.
4. Run **Play with LDN Bridge**.

To bring your passphrase across from another install, put your saved `config.toml` in the project folder before running
the installer. The installer has been tested on a freshly reset Steam Deck (SteamOS 3.9).

<details>
<summary><strong>Manual setup</strong></summary>

<br>

The [setup guide](docs/SETUP.md) has every command, including how to work from Windows over SSH. With
[Claude Code](https://claude.com/claude-code), `CLAUDE.md` provides the project context.

```bash
git clone https://github.com/pythagoras88/ldn-bridge.git ~/ldn-bridge
cd ~/ldn-bridge
bash deck/find_adapter.sh            # note the adapter's MAC
sudo bash deck/nm_unmanage.sh <MAC>  # NetworkManager leaves only the adapter alone
bash deck/setup.sh                   # Python environment and the ldn library
sudo bash deck/grant_caps.sh         # lets the bridge control the adapter without sudo
sudo bash deck/usb_access.sh <MAC>   # lets the bridge reset the adapter before hosting
cp config.example.toml config.toml   # set adapter_mac, keys_path, [game] and [launch]
. .venv/bin/activate && python -m ldn_bridge keys-check   # key names only, never values
bash deck/install_shortcuts.sh       # Play with LDN Bridge and the other shortcuts
```

In Ryujinx, under **Settings > Network**, set Mode to `ldn_mitm` and turn Guest Internet Access off. The `deck/` folder
is named after the first test machine; its scripts also work on other Linux computers, apart from the notes in the setup
guide.

</details>

## Playing

1. Plug in the adapter.
2. Run **Play with LDN Bridge** and choose who hosts. If you don't choose within 15 s, the emulator hosts.
3. **This computer hosts:** host a local session in the game on the emulator, then join it from the Switch. If the game
   shows a code, search with it.
4. **Switch hosts:** host on the Switch, then join from the game on the emulator.
5. Close the game when you're done. The bridge stops by itself.

> [!TIP]
> Host mode covers everything tested, including searches where both consoles take turns hosting. Choose **Switch hosts**
> only to join a session that has to be hosted on the Switch.

> [!IMPORTANT]
> Leave local play in the game before stopping or restarting the bridge. Ryujinx 1.3.3 can crash when the bridge's
> network interface goes away mid-session.

<details>
<summary><strong>Steam Deck Game Mode</strong></summary>

<br>

The installer adds **Play with LDN Bridge** to Steam. Otherwise, in Desktop Mode, right-click it in the application menu
and choose **Add to Steam**. In Game Mode, tap the host choice on the touchscreen or use the trackpad, and exit with
**Steam button > Exit Game**. Use the charger for long sessions, and keep the adapter still while you play.

</details>

<details>
<summary><strong>Configuration</strong></summary>

<br>

Everything lives in `config.toml`, which never leaves your computer:

```toml
[ldn]
adapter_mac = "aa:bb:cc:dd:ee:ff"   # from deck/find_adapter.sh
password_hex = ""                    # the game's passphrase, captured once per game

[game]
local_communication_id = ""          # the game's ID, needed by host mode

[launch]
mode = "ask"                         # "ask", "host" or "join"
emulator = "~/Applications/ryujinx-1.4.0-x64.AppImage"
game = "~/Games/your-game.nsp"       # empty opens the emulator's game list
```

`LDN_MODE=host` or `LDN_MODE=join` overrides `mode` for one launch. `config.toml` holds one game's passphrase at a time.

</details>

## Streaming from a Windows PC

An alternative for games that run slowly on a Steam Deck: Ryujinx runs on a Windows PC elsewhere on the home network,
and Moonlight streams it to the Deck. The bridge and its USB adapter stay on the Deck next to the Switch, and only
Ryujinx's network traffic crosses the home network.

```
 Switch ~~~> USB adapter <-> LDN Bridge (Steam Deck) <==home network==> helper <-> Ryujinx (Windows PC)
                                  Steam Deck screen  <==== Moonlight stream ====  Ryujinx (Windows PC)
```

1. Set up the bridge on the Deck as above. Ryujinx doesn't need to be installed there.
2. On the PC: Python 3, `wintun.dll` next to `windows\ldn_tunnel.py`, SSH to the Deck with a key, and a streaming host
   for Moonlight (Sunshine, Apollo or a fork) with an app that runs a small launcher as administrator.
3. On the Deck: Moonlight paired with the PC, and the PC's address under `[stream]` in `config.toml`.
4. Run **Stream with LDN Bridge** on the Deck. It asks who hosts, starts the bridge, and opens the stream. Ryujinx
   starts fullscreen on the PC. Closing it ends the stream and stops the bridge.

Tested with the emulator hosting: a Union Circle the Switch joined, and a Link Trade with a code that connected in
about 2 seconds. [Windows setup](docs/WINDOWS.md) has every step, including running it without a stream.

## Compatibility

| | Host mode (default) | Join mode |
| --- | :---: | :---: |
| The emulator hosts a lobby, the Switch joins | ✅ | — |
| The Switch hosts a lobby, the emulator joins | — | ✅ |
| Both consoles search and take turns hosting | ✅ | ❌ |
| Adapter reset before each session | ✅ | not needed |

The bridge isn't tied to one game. Switch 1 games that use local wireless share the same system, so others may work, but
only the setup under [Tested with](#tested-with) has been confirmed. Each game needs its own passphrase, its ID for host
mode, compatible updates on both sides, and the right session ID. [Testing notes](docs/TESTING.md) has the details.

| Limit | What it means |
| --- | --- |
| One direction at a time | Host mode can't see sessions the Switch hosts, and join mode can't offer the emulator's |
| Timing | Fast games may lag or disconnect from the extra hop and emulator slowdown |
| Emulator support | The game has to run well in Ryujinx, including its local play |
| One player per bridge | Each Linux PC bridges one emulator, which takes one player slot |

**Not covered:** LAN mode, which is a separate wired system, native Switch 2 games, and online play.

## Tested with

| | |
| --- | --- |
| **Games** | Pokémon Scarlet on a Steam Deck, with Pokémon Violet on a Switch 2. Pokémon Legends: Z-A on both. |
| **Works** | Union Circle hosted by either console, with trades, Tera Raids, Link Battles, encounters from the other version, picnics and Blueberry Quests. The Poké Portal's Tera Raid search, hosted by either console. The Poké Portal's Link Trade with a code, in host mode. Z-A: Link Trade with a code, in host mode. |
| **Doesn't work** | In host mode, joining a raid the Switch hosts outside Union Circle: host it on the emulator, or choose **Switch hosts**. |
| **Computer** | Steam Deck on SteamOS 3.9.5 |
| **Adapter** | Alfa AWUS036ACM Long-Range Dual-Band AC1200 USB 3.0 (MT7612U chip) |
| **Emulator** | Ryujinx 1.3.3, and 1.4.0 for Link Trades in both games. Ryujinx 1.4.0 for Windows, streamed to the Deck, for a Union Circle and a Z-A Link Trade. |

Everything else is untested, including Link Trade without a code, other games, the original Switch, and other Linux
computers. [Testing notes](docs/TESTING.md#tested-so-far) has the full list.

## Roadmap

- **Longer sessions.** A full Link Battle and a 30-minute session in host mode.
- **One mode for everything.** Let the bridge switch between hosting and joining by itself, which needs a network
  interface that stays in place while the adapter changes role.
- **Steam Deck polish.** Keep the Deck's built-in Wi-Fi connected in Game Mode with the adapter plugged in at boot, and
  stop Ryujinx crashing when it hosts during join mode.
- **Ryujinx on a Windows PC.** Hosting from the PC works (see [Streaming from a Windows PC](#streaming-from-a-windows-pc)).
  Left: joining a session the Switch hosts, raids, and longer sessions.
- **Later.** Other Linux computers, Ryujinx on Windows through WSL 2 (working, but paused), other emulators and other
  games.

[Plan](docs/PLAN.md) has the order and details, and [milestones](docs/MILESTONES.md) has what each step proved.

## Troubleshooting

| Problem | Likely fix |
| --- | --- |
| The Switch doesn't find the emulator's session | Host mode needs `local_communication_id` under `[game]`. Check that the game shows a code and the Switch searches with it. |
| The Switch stays on "searching" and the bridge says its game traffic can't be read | The adapter kept a key from an earlier session. Unplug it and plug it back in. If the bridge also said it couldn't reset the adapter, run `sudo bash deck/usb_access.sh` once. |
| The emulator doesn't see the Switch's session (join mode) | Ryujinx's Network Interface must be `ldn`. If local play opened before the bridge joined, close it and reopen it. Its log should show a `169.254.x.x` address. |
| Still hidden after that | Check the game's session ID. See [what each game needs](docs/TESTING.md#what-each-game-needs). |
| A search where both consoles look for each other finds nobody | Use host mode: the Switch joins one of the emulator's hosting turns. |
| `join` times out at authentication | `password_hex` is wrong or missing, or a game update changed the passphrase. Capture it again. |
| The emulator logs `Failed to connect` | Join again. This looks like a timing bug in Ryujinx, and the next attempt worked. |
| The emulator crashed when the bridge restarted | Leave local play before stopping or restarting the bridge. |
| `Operation not permitted` | Run `sudo bash deck/grant_caps.sh`. Run it again after recreating `.venv`. |
| The session drops | Keep the adapter still, and check that it and any hub are firmly connected and the computer has stable power. |

> [!NOTE]
> Ryujinx's Network Interface must be `ldn`, which only exists while the bridge runs. **Play with LDN Bridge** sets it
> before each launch. Saving Ryujinx's settings while the bridge is stopped resets it to Default.

## Commands

<details>
<summary><strong>Command reference</strong></summary>

<br>

Run these in `~/ldn-bridge` with `.venv` active:

```bash
python -m ldn_bridge keys-check            # are the required keys present?
python -m ldn_bridge scan                  # list nearby Switch sessions
python -m ldn_bridge join                  # join a session and print events
python -m ldn_bridge host-test             # host a copy of a scanned session, to see if the adapter can host
python -m ldn_bridge bridge                # run the bridge in the foreground, in [launch] mode
python -m ldn_bridge bridge emulator-hosts # host mode: offer the emulator's sessions to the Switch
python -m ldn_bridge bridge switch-hosts   # join mode: join a session the Switch hosts
python -m ldn_bridge mitm-scan --bind 127.0.0.1 --broadcast <emulator IP>   # decode the emulator's session
python -m ldn_bridge traffic               # count the kinds of game traffic crossing the adapter

bash deck/bridge.sh start|stop|watch       # run the bridge as a background service
bash deck/play.sh                          # bridge plus emulator; stops when the emulator closes
LDN_MODE=join bash deck/play.sh            # the same, joining a session the Switch hosts
bash deck/stream.sh                        # bridge for a Windows PC, plus a Moonlight stream of it ([stream])
LDN_WINDOWS=1 bash deck/bridge.sh start    # bridge for a Windows PC only (docs/WINDOWS.md)
```

Unit tests run on Windows or Linux. The ones that need the `ldn` library or Linux networking skip elsewhere:

```bash
python -m unittest discover -s tests -v
```

</details>

<details>
<summary><strong>Project layout</strong></summary>

<br>

```
src/ldn_bridge/   the bridge
install.sh        one-step setup on the Linux computer
deck/             setup and launch scripts for the Linux computer
scripts/          deploy and run helpers for working from Windows (Git Bash)
docs/             setup, testing notes, plan, design, protocol notes and milestones
docs/patches/     Ryujinx 1.3.3 and 1.4.0 patches for capturing a game's passphrase
tests/            unit tests
windows/, wsl/    Ryujinx on Windows, with the bridge in WSL 2 (docs/WSL.md) or on a Linux computer (docs/WINDOWS.md)
CLAUDE.md         project rules and context for Claude Code
```

</details>

## Safety

- Never share `prod.keys`, `title.keys`, `config.toml` or a captured passphrase.
- Raw logs and captures can contain player names and MAC addresses.
- `scripts/deploy.sh` never copies `config.toml`, and `.gitignore` excludes it.
- Don't stop NetworkManager if you're connected over Wi-Fi. `deck/nm_unmanage.sh` only excludes the adapter.

## Related projects

- **[Ryujinx-NxLdn](https://starforgejo.dev/archive/ryujinx-nx-ldn)** by TSR Berry: an older, unfinished experiment, now archived, with the same goal and a different
  approach. It builds local wireless into a Ryujinx fork that drives the Wi-Fi adapter itself. LDN Bridge is a
  standalone bridge for an unmodified Ryujinx in `ldn_mitm` mode, and isn't based on it.

## Credits

- [kinnay/LDN](https://github.com/kinnay/LDN), the local wireless library this project is built on
- [ldn_mitm](https://github.com/spacemeowx2/ldn_mitm), for the LAN protocol
- Ryubing, for Ryujinx and its `ldn_mitm` mode ([multiplayer wiki](https://git.ryujinx.app/projects/Ryubing/wiki/Multiplayer-%28LDN-Local-Wireless%29-Guide))
- [Nintendo wiki by Pretendo](https://nintendo-wiki.pretendo.network/), for protocol documentation

## License and legal

Copyright (C) 2026 pythagoras88. Licensed under the [GNU General Public License v3.0](LICENSE).

This project depends on `ldn` and `python-netlink`, which are GPLv3. `src/ldn_bridge/mitm_proto.py` implements a protocol
described in the `ldn_mitm` (GPLv2) and Ryujinx (MIT) sources. The patches in `docs/patches/` modify MIT-licensed
Ryujinx code.

This is an unofficial project and isn't affiliated with or endorsed by Nintendo, The Pokémon Company or any game
publisher. All trademarks belong to their owners. It's provided as is, for testing only, and only with a game and keys you
dumped yourself from your own Switch.

---

<div align="center">

made with love, by claude

</div>
