# Ryujinx on Windows, bridge on a Linux computer (experimental)

Ryujinx runs on a Windows PC, and the bridge and its USB adapter run on a Linux computer on the same home network, such
as a Steam Deck. The Linux computer can sit next to the Switch while the PC is in another room. Only Ryujinx's network
traffic crosses the home network. The Wi-Fi adapter stays on Linux, where it works natively, so this needs no WSL,
driver build or `usbipd`.

```
Switch ⇄ (air) ⇄ USB adapter on the Linux computer: bridge --windows
                        │  TCP 11453 (relay) and 11452 (joining the Switch's session), over the home network
                        ▼
Windows PC: windows\ldn_tunnel.py ("LDN Bridge" adapter) ⇄ Ryujinx
```

Either side can host:
- **This PC hosts** (`host`): host in the game on Ryujinx, and join from the Switch. The bridge reaches Ryujinx's
  ldn_mitm control plane through the helper, because Ryujinx only listens on its LDN Bridge address.
- **Switch hosts** (`join`): host on the Switch, and join from the game on Ryujinx. The helper forwards
  `127.0.0.1:11452` on the PC to the bridge, where Ryujinx's Connect has to land.

The same relay works with the bridge in WSL on the PC itself (`docs/WSL.md`). With the bridge on a Steam Deck and
Ryujinx streamed to it with Moonlight, this PC hosting has worked. Joining a session the Switch hosts hasn't been tried
this way. See `docs/TESTING.md`.

## One-time setup
1. Set up the Linux computer as in `docs/SETUP.md`, so the bridge works there on its own. Ryujinx doesn't need to be
   installed on it. Host mode needs the game's `local_communication_id` under `[game]` in `config.toml`, as on Linux.
2. On the PC, set up SSH to the Linux computer with a key, and an alias named `deck` in `~\.ssh\config`, as in
   `docs/SETUP.md`. `ssh deck` must log in without asking for a password. Give the Linux computer a fixed address in
   the router, because the alias points at it.
3. On the PC, install Python 3 for Windows, and put `wintun.dll` from the `bin\amd64` folder of the Wintun zip from
   wintun.net next to `windows\ldn_tunnel.py`. Check it's signed by WireGuard LLC.
4. Ryujinx 1.4.0 and 1.3.3 for Windows both use `%APPDATA%\Ryujinx\Config.json`. The helper sets Mode to `ldn_mitm`,
   Network Interface to **LDN Bridge** and Guest Internet Access off there each time. Close Ryujinx before starting.
5. Make a launcher: save this as a `.bat` file in the Ryujinx folder, with the path to your copy of this project:
   ```bat
   @echo off
   powershell -NoProfile -ExecutionPolicy Bypass -File "<project>\windows\play.ps1" -Ryujinx "%~dp0Ryujinx.exe" -Bridge deck
   ```
   Add `-Mode host` or `-Mode join` to skip the question, `-DeckHost <alias>` if the SSH alias isn't `deck`, and
   `-Game "<path to game file>"` to open a game straight away.

## Each time
1. Turn on the Linux computer and keep it awake, with the adapter plugged in and close to the Switch.
2. Run the launcher on the PC and allow Administrator rights. It asks who hosts, starts the bridge on the Linux
   computer over SSH (`LDN_WINDOWS=1 bash deck/bridge.sh start`), starts the helper, then Ryujinx.
3. Wait until the helper window says `Adapter 'LDN Bridge' set to 169.254.x.x`. In join mode that happens once the
   bridge has joined the Switch's session, so host on the Switch first.
4. Play. Closing Ryujinx stops the bridge on the Linux computer and removes the adapter.

By hand, the same steps are: on the Linux computer, `LDN_MODE=host LDN_WINDOWS=1 bash deck/bridge.sh start` (or
`LDN_MODE=join`). On the PC, in Terminal (Admin), from the project folder:
`python windows\ldn_tunnel.py --bridge <Linux computer's address>`. Stop the bridge with `bash deck/bridge.sh stop`.

## Streaming the PC to the Linux computer with Moonlight
You can play on the Linux computer's screen too: Ryujinx runs on the PC, Moonlight streams it, and the bridge runs in
the background on the Linux computer. Here the Linux computer picks who hosts and starts everything.

One-time setup:
1. On the PC, install a streaming host for Moonlight (Sunshine, Apollo or a fork). On the Linux computer, install
   Moonlight from Discover (Flathub) and pair it with the PC.
2. On the PC, make a `.bat` file in the Ryujinx folder, with the path to your copy of this project:
   ```bat
   @echo off
   powershell -NoProfile -ExecutionPolicy Bypass -File "<project>\windows\play.ps1" -Ryujinx "%~dp0Ryujinx.exe" -Bridge running -Fullscreen
   ```
   `-Bridge running` starts only the helper and Ryujinx, because the Linux computer starts the bridge. The helper
   finds the bridge where the `deck` SSH alias points, so the alias still has to exist on the PC. Pass
   `-DeckHost <address>` instead if the streaming host runs apps as another user.
3. In the streaming host's web settings, add an application named `Ryujinx (LDN Bridge)`. Set its command to the
   `.bat` file (as a command that's waited on, not a detached one), and turn on **Run as administrator**. Without
   that, Windows shows a UAC prompt each time, and the stream may end when the first window closes.
4. On the Linux computer, set `host` under `[stream]` in `config.toml` to the PC's name or address as Moonlight shows
   it. If the app has another name, set `app` too.
5. Run `bash deck/install_shortcuts.sh`. In Desktop Mode, find **Stream with LDN Bridge** in the application menu,
   right-click it and choose Add to Steam, so it shows in Game Mode.

Each time: plug in the adapter, and run **Stream with LDN Bridge** in Game Mode. It asks who hosts, starts the bridge
for the PC (`LDN_WINDOWS=1`), then opens the stream. Ryujinx starts on the PC, fullscreen. Wait a few seconds after
the game loads before opening local multiplayer, so the helper has set the adapter's address. Closing Ryujinx ends
the stream, and ending the stream stops the bridge.

## Things to know
- Windows only delivers traffic to the LDN Bridge adapter's address from an address on that same adapter, and Ryujinx
  ignores control traffic from its own address. So the helper gives the adapter a second address, the last one in the
  LDN network (`.254`), marked so nothing else sends from it, and talks to Ryujinx from there. Before this, scans from
  the PC's LAN address got no answer, and the bridge never saw Ryujinx host.
- Ryujinx for Windows refuses to run as administrator ("Ryujinx is not intended to be run as administrator") and
  exits. The launcher runs as administrator for the network adapter, so it starts Ryujinx through a one-off scheduled
  task with normal rights, and removes the task straight away.
- The Linux computer's Wi-Fi carries the game traffic, and the Moonlight stream if you use one. Keep it on 5 GHz, so
  its own Wi-Fi stays off the Switch's 2.4 GHz channel.
- The bridge listens on TCP 11452 and 11453 on every interface of the Linux computer. SteamOS has no firewall by
  default. On another distribution, allow those two ports from the PC.
- A VPN on the PC can block both SSH and the relay.
- Each packet passes through the helper on Windows and the bridge on Linux, plus the home network. The emulator's
  hosting turns for Link Trade last about 3 s, and the bridge checks every 0.2 s, so a slow network may miss turns.
  In testing, with the PC wired to the router and the Deck on Wi-Fi, the Switch joined within about 2 s.
- Ryujinx picks its address when the game starts local wireless. If the bridge restarts during a session, close local
  play in the game and open it again.
