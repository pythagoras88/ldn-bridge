"""Run ON WINDOWS as Administrator: give Ryujinx a network adapter on the bridge's LDN network.

Creates a Wintun adapter called "LDN Bridge", sets it to the address the bridge gives it, and passes its IPv4 packets
to and from the bridge. The bridge runs in WSL on this PC (the default, over 127.0.0.1, which WSL forwards:
docs/WSL.md), or on another Linux computer on the home network, such as a Steam Deck next to the Switch (--bridge:
docs/WINDOWS.md). When Ryujinx hosts, the bridge also reaches Ryujinx's ldn_mitm control plane through this helper. The
adapter is removed again when this stops (Ctrl+C).

Needs wintun.dll (amd64) from wintun.net next to this file, and Python 3 for Windows. Also, once:
- adds a Windows Firewall rule allowing inbound traffic on that adapter only, so the Switch can reach Ryujinx;
- sets Ryujinx's multiplayer Mode to ldn_mitm, its Network Interface to the adapter, and Guest Internet Access off,
  in %APPDATA%\\Ryujinx\\Config.json (close Ryujinx first).

    python windows\\ldn_tunnel.py [--bridge HOST] [--dll PATH] [--ryujinx-config PATH] [--port 11453]
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import select
import socket
import struct
import subprocess
import sys
import _thread
import threading
import time
import uuid
from pathlib import Path

ADAPTER = "LDN Bridge"
ADAPTER_GUID = uuid.UUID("6b2c8f2e-4d1a-4c3e-9b1d-1d2b3c4d5e6f")
RING_CAPACITY = 0x400000
ERROR_NO_MORE_ITEMS = 259
LDN_MITM = 2  # Ryujinx's MultiplayerMode: Disabled, LdnRyu, LdnMitm
INFINITE = 0xFFFFFFFF

# Same framing as src/ldn_bridge/tunnel_proto.py: 1-byte type, 2-byte big-endian length, payload.
CONFIG, PACKET, SCAN, SCAN_RESULT, STATION_OPEN, STATION_CLOSED = 1, 2, 3, 4, 5, 6
HEADER = struct.Struct("!BH")
MITM_PORT = 11452  # Ryujinx's ldn_mitm port
SCAN_SECONDS = 0.25  # as SCAN_SECONDS in src/ldn_bridge/bridge.py
# An ldn_mitm Scan packet, as src/ldn_bridge/mitm_proto.py makes it: magic, type 0, not compressed, no payload.
SCAN_PACKET = struct.pack("<IBBHH2x", 0x11451400, 0, 0, 0, 0)

# Windows' own chatter that shouldn't go onto the Switch's network.
NOISY_UDP_PORTS = {137, 138, 1900, 3702, 5353, 5355}


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def from_uuid(cls, u: uuid.UUID) -> "GUID":
        g = cls()
        ctypes.memmove(ctypes.byref(g), u.bytes_le, 16)
        return g


class Wintun:
    def __init__(self, path: Path):
        self.dll = ctypes.WinDLL(str(path), use_last_error=True)
        d = self.dll
        d.WintunCreateAdapter.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.POINTER(GUID)]
        d.WintunCreateAdapter.restype = ctypes.c_void_p
        d.WintunOpenAdapter.argtypes = [wt.LPCWSTR]
        d.WintunOpenAdapter.restype = ctypes.c_void_p
        d.WintunCloseAdapter.argtypes = [ctypes.c_void_p]
        d.WintunStartSession.argtypes = [ctypes.c_void_p, wt.DWORD]
        d.WintunStartSession.restype = ctypes.c_void_p
        d.WintunEndSession.argtypes = [ctypes.c_void_p]
        d.WintunGetReadWaitEvent.argtypes = [ctypes.c_void_p]
        d.WintunGetReadWaitEvent.restype = wt.HANDLE
        d.WintunReceivePacket.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
        d.WintunReceivePacket.restype = ctypes.c_void_p
        d.WintunReleaseReceivePacket.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        d.WintunAllocateSendPacket.argtypes = [ctypes.c_void_p, wt.DWORD]
        d.WintunAllocateSendPacket.restype = ctypes.c_void_p
        d.WintunSendPacket.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
        self.adapter = None
        self.session = None

    def open(self) -> None:
        guid = GUID.from_uuid(ADAPTER_GUID)
        self.adapter = self.dll.WintunCreateAdapter(ADAPTER, "LDN", ctypes.byref(guid))
        if not self.adapter:
            raise OSError(ctypes.get_last_error(), "couldn't create the Wintun adapter (run as Administrator?)")
        self.session = self.dll.WintunStartSession(self.adapter, RING_CAPACITY)
        if not self.session:
            raise OSError(ctypes.get_last_error(), "couldn't start the Wintun session")
        self.read_event = self.dll.WintunGetReadWaitEvent(self.session)

    def close(self) -> None:
        if self.session:
            self.dll.WintunEndSession(self.session)
            self.session = None
        if self.adapter:
            self.dll.WintunCloseAdapter(self.adapter)
            self.adapter = None

    def receive(self) -> bytes:
        """Wait for the next packet Windows sends out of the adapter."""
        size = wt.DWORD()
        while True:
            ptr = self.dll.WintunReceivePacket(self.session, ctypes.byref(size))
            if ptr:
                data = ctypes.string_at(ptr, size.value)
                self.dll.WintunReleaseReceivePacket(self.session, ptr)
                return data
            err = ctypes.get_last_error()
            if err != ERROR_NO_MORE_ITEMS:
                raise OSError(err, "Wintun receive failed")
            self.kernel32.WaitForSingleObject(self.read_event, INFINITE)

    def send(self, packet: bytes) -> None:
        """Hand Windows a packet as if it arrived on the adapter. Dropped if the ring is full."""
        ptr = self.dll.WintunAllocateSendPacket(self.session, len(packet))
        if ptr:
            ctypes.memmove(ptr, packet, len(packet))
            self.dll.WintunSendPacket(self.session, ptr)


def powershell(command: str) -> str:
    out = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True)
    return out.stdout.strip()


def netsh(*args: str) -> None:
    subprocess.run(["netsh", *args], capture_output=True, text=True)


def adapter_id() -> str:
    """The adapter's Id as .NET reports it, which is what Ryujinx stores."""
    for _ in range(20):
        guid = powershell(f"(Get-NetAdapter -Name '{ADAPTER}' -ErrorAction SilentlyContinue).InterfaceGuid")
        if guid:
            return guid
        time.sleep(0.5)
    return "{" + str(ADAPTER_GUID).upper() + "}"


def allow_inbound() -> None:
    if not powershell(f"Get-NetFirewallRule -DisplayName '{ADAPTER}' -ErrorAction SilentlyContinue"):
        powershell(f"New-NetFirewallRule -DisplayName '{ADAPTER}' -Direction Inbound -Action Allow "
                   f"-InterfaceAlias '{ADAPTER}' -Profile Any | Out-Null")
        print(f"Added a Windows Firewall rule allowing inbound traffic on the '{ADAPTER}' adapter.")


def point_ryujinx(config_path: Path, interface_id: str) -> None:
    if not config_path.exists():
        print(f"No Ryujinx config at {config_path}. In Ryujinx, set Network Interface to '{ADAPTER}' yourself.")
        return
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    wanted_settings = {
        "multiplayer_mode": LDN_MITM,
        "multiplayer_lan_interface_id": interface_id,
        "enable_internet_access": False,  # Guest Internet Access off, as in docs/SETUP.md
    }
    changed = {k: v for k, v in wanted_settings.items() if config.get(k) != v}
    if changed:
        config.update(changed)
        config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Set Ryujinx to Mode ldn_mitm and Network Interface '{ADAPTER}'. Restart Ryujinx if it's open.")


def control_address(ip: str, prefix: int) -> str:
    """This helper's own address on the adapter: the last host address of the LDN network (.254 in a /24). The LDN
    network gives out addresses from .1 up, one per player, so this one stays free."""
    network = struct.unpack("!I", socket.inet_aton(ip))[0] & ((0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF)
    return socket.inet_ntoa(struct.pack("!I", network + (1 << (32 - prefix)) - 2))


def set_address(ip: str, prefix: int, mtu: int = 1500) -> str:
    """Give the adapter the emulator's address, and a second one for this helper. Windows only delivers to the
    adapter's address from an address on the same adapter, and Ryujinx ignores control traffic from its own address.
    The second address is never used as a source by anything else (SkipAsSource), so game traffic keeps the first."""
    mask = socket.inet_ntoa(struct.pack("!I", (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF))
    netsh("interface", "ipv4", "set", "address", f"name={ADAPTER}", "source=static", f"address={ip}",
          f"mask={mask}", "gateway=none", "store=active")
    netsh("interface", "ipv4", "set", "subinterface", ADAPTER, f"mtu={mtu}", "store=active")
    control = control_address(ip, prefix)
    powershell(f"Set-NetIPInterface -InterfaceAlias '{ADAPTER}' -AddressFamily IPv4 -DadTransmits 0 "
               f"-ErrorAction SilentlyContinue; "
               f"New-NetIPAddress -InterfaceAlias '{ADAPTER}' -IPAddress {control} -PrefixLength {prefix} "
               f"-SkipAsSource $true -PolicyStore ActiveStore -ErrorAction SilentlyContinue | Out-Null")
    print(f"Adapter '{ADAPTER}' set to {ip}/{prefix}, MTU {mtu}. Open local multiplayer in the game now.")
    return control


def wanted(packet: bytes) -> bool:
    """Only IPv4, and none of Windows' own discovery traffic."""
    if len(packet) < 20 or packet[0] >> 4 != 4 or packet[9] == 2:  # IGMP
        return False
    if packet[9] == 17:
        ihl = (packet[0] & 0x0F) * 4
        if len(packet) >= ihl + 4 and struct.unpack("!H", packet[ihl + 2:ihl + 4])[0] in NOISY_UDP_PORTS:
            return False
    return True


class Link:
    """One connection to the bridge."""

    def __init__(self, tun: Wintun, sock: socket.socket):
        self.tun = tun
        self.sock = sock
        self.lock = threading.Lock()
        self.stop = threading.Event()
        # Where to talk to Ryujinx from: the helper's own address on the adapter, once CONFIG has set it
        # (set_address). Until then, this end's address, which only works when Ryujinx is on another adapter.
        self.source = sock.getsockname()[0]
        self.emulator_ip: str | None = None
        self.stations: dict[int, socket.socket] = {}

    def send(self, kind: int, payload: bytes) -> None:
        with self.lock:
            self.sock.sendall(HEADER.pack(kind, len(payload)) + payload)

    def adapter_to_bridge(self) -> None:
        while not self.stop.is_set():
            packet = self.tun.receive()
            if self.stop.is_set():
                break
            if wanted(packet):
                try:
                    self.send(PACKET, packet)
                except OSError:
                    break

    def bridge_to_adapter(self) -> None:
        buf = bytearray()
        while True:
            ready, _, _ = select.select([self.sock], [], [], 1.0)  # wake up now and then, so Ctrl+C works on Windows
            if not ready:
                continue
            data = self.sock.recv(65536)
            if not data:
                return
            buf += data
            while len(buf) >= HEADER.size:
                kind, length = HEADER.unpack_from(buf)
                if len(buf) < HEADER.size + length:
                    break
                payload = bytes(buf[HEADER.size:HEADER.size + length])
                del buf[:HEADER.size + length]
                self.handle(kind, payload)

    def handle(self, kind: int, payload: bytes) -> None:
        if kind == CONFIG:
            self.emulator_ip = socket.inet_ntoa(payload[:4])
            # The bridge's LDN interface takes smaller packets than Ethernet (1400 with the ldn library).
            mtu = struct.unpack("!H", payload[5:7])[0] if len(payload) >= 7 else 1500
            self.source = set_address(self.emulator_ip, payload[4], mtu)
        elif kind == PACKET:
            self.tun.send(payload)
        elif kind == SCAN and payload:
            threading.Thread(target=self.scan, args=(payload[0],), daemon=True).start()
        elif kind == STATION_OPEN and len(payload) > 1:
            threading.Thread(target=self.hold_station, args=(payload[0], payload[1:]), daemon=True).start()
        elif kind == STATION_CLOSED and payload:
            station = self.stations.pop(payload[0], None)
            if station:
                close_quietly(station)

    def scan(self, seq: int) -> None:
        """Send Scan to Ryujinx and pass on its answer, if any. The bridge decodes it."""
        answer = b""
        if self.emulator_ip:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.bind((self.source, 0))
                    s.settimeout(SCAN_SECONDS)
                    s.sendto(SCAN_PACKET, (self.emulator_ip, MITM_PORT))
                    answer, _ = s.recvfrom(65535)
            except OSError:
                pass  # no answer: Ryujinx isn't hosting
        try:
            self.send(SCAN_RESULT, bytes([seq]) + answer)
        except OSError:
            pass

    def hold_station(self, index: int, connect_packet: bytes) -> None:
        """Connect a Switch to Ryujinx as station `index` and stay connected until either side hangs up."""
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        old = self.stations.pop(index, None)
        if old:
            close_quietly(old)
        self.stations[index] = s
        try:
            s.bind((self.source, 0))
            s.settimeout(5)
            s.connect((self.emulator_ip or "0.0.0.0", MITM_PORT))
            s.settimeout(None)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.sendall(connect_packet)
            print(f"Connected the Switch to Ryujinx as node {index}.")
            while s.recv(8192):  # Ryujinx's SyncNetwork updates: nothing here needs them
                pass
        except OSError as e:
            if self.stations.get(index) is s:
                print(f"Ryujinx's connection for node {index} ended: {e}")
        finally:
            close_quietly(s)
            if self.stations.get(index) is s:  # Ryujinx hung up, not the bridge
                del self.stations[index]
                try:
                    self.send(STATION_CLOSED, bytes([index]))
                except OSError:
                    pass

    def close(self) -> None:
        self.stop.set()
        stations = list(self.stations.values())
        self.stations.clear()
        for station in stations:
            close_quietly(station)
        close_quietly(self.sock)


def close_quietly(s: socket.socket) -> None:
    try:
        s.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    s.close()


def forward_join_port(bridge: str) -> None:
    """When the Switch hosts, the bridge tells Ryujinx to connect to 127.0.0.1:11452. WSL forwards that port to the
    bridge by itself. For a bridge on another computer, forward it from here."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        server.bind(("127.0.0.1", MITM_PORT))
    except OSError as e:
        print(f"Couldn't listen on 127.0.0.1:{MITM_PORT} ({e}). Joining a session the Switch hosts won't work.")
        return
    server.listen(4)
    while True:
        client, _ = server.accept()
        try:
            upstream = socket.create_connection((bridge, MITM_PORT), timeout=5)
            upstream.settimeout(None)
        except OSError as e:
            print(f"Couldn't reach the bridge on port {MITM_PORT}: {e}")
            client.close()
            continue
        for a, b in ((client, upstream), (upstream, client)):
            a.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=pump, args=(a, b), daemon=True).start()


def pump(src: socket.socket, dst: socket.socket) -> None:
    try:
        while data := src.recv(65536):
            dst.sendall(data)
    except OSError:
        pass
    close_quietly(src)
    close_quietly(dst)


def exit_with(pid: int) -> None:
    """Stop, removing the adapter, once process `pid` exits (windows/play.ps1 passes its own)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wt.HANDLE
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if handle:
        kernel32.WaitForSingleObject(handle, INFINITE)
    _thread.interrupt_main()


def main() -> None:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Give Ryujinx on Windows a link to the LDN bridge.")
    ap.add_argument("--bridge", default="127.0.0.1",
                    help="the computer running the bridge (default: 127.0.0.1, the bridge in WSL on this PC)")
    ap.add_argument("--dll", type=Path, default=here / "wintun.dll", help="path to wintun.dll (amd64)")
    ap.add_argument("--ryujinx-config", type=Path,
                    default=Path(os.environ.get("APPDATA", "")) / "Ryujinx" / "Config.json")
    ap.add_argument("--port", type=int, default=11453, help="the bridge's relay port")
    ap.add_argument("--exit-with", type=int, metavar="PID", help="stop when this process exits")
    args = ap.parse_args()

    if not ctypes.windll.shell32.IsUserAnAdmin():
        sys.exit("Run this from Terminal (Admin): creating a network adapter needs Administrator rights.")
    if not args.dll.exists():
        sys.exit(f"wintun.dll not found at {args.dll}. Get it from wintun.net (bin\\amd64\\wintun.dll).")

    if args.exit_with:
        threading.Thread(target=exit_with, args=(args.exit_with,), daemon=True).start()
    tun = Wintun(args.dll)
    tun.open()
    try:
        allow_inbound()
        point_ryujinx(args.ryujinx_config, adapter_id())
        if args.bridge not in ("127.0.0.1", "localhost"):
            threading.Thread(target=forward_join_port, args=(args.bridge,), daemon=True).start()
        print(f"Adapter '{ADAPTER}' is up. Waiting for the bridge at {args.bridge}:{args.port}... (Ctrl+C stops)")
        while True:
            try:
                sock = socket.create_connection((args.bridge, args.port), timeout=5)
            except OSError:
                time.sleep(2)
                continue
            sock.settimeout(None)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            print("Connected to the bridge.")
            link = Link(tun, sock)
            threading.Thread(target=link.adapter_to_bridge, daemon=True).start()
            try:
                link.bridge_to_adapter()
            except OSError:
                pass
            link.close()
            print("The bridge disconnected. Waiting for it to come back...")
    except KeyboardInterrupt:
        pass
    finally:
        tun.close()
        print(f"Removed adapter '{ADAPTER}'.")


if __name__ == "__main__":
    main()
