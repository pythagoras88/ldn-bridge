"""The relay between the bridge and the Windows helper (windows/ldn_tunnel.py) when the emulator hosts.

The helper's tests run anywhere. The bridge side's need trio, so they skip where it isn't installed.
"""
import importlib.util
import os
import socket
import sys
import threading
import unittest
from unittest import mock

try:
    import trio
    import trio.testing
except ModuleNotFoundError:
    trio = None

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from ldn_bridge import mitm_proto as mp  # noqa: E402
from ldn_bridge import tunnel_proto  # noqa: E402

EMULATOR_IP = "127.0.0.1"


def load_helper():
    spec = importlib.util.spec_from_file_location("ldn_tunnel", os.path.join(HERE, "..", "windows", "ldn_tunnel.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    helper = load_helper()
except (ImportError, ValueError, OSError):  # ctypes.wintypes may not load off Windows
    helper = None


def hosted() -> mp.NetworkInfo:
    info = mp.NetworkInfo(scene_id=5, session_id=bytes(range(16)), security_parameter=bytes(16), node_count=1,
                          node_count_max=4, advertise_data=b"code")
    info.nodes[0] = mp.NodeInfo(ip="169.254.7.1", node_id=0, is_connected=True, user_name=b"Host",
                                local_communication_version=21)
    return info


class TestFraming(unittest.TestCase):
    def test_config_with_mtu(self):
        (kind, payload), = tunnel_proto.Decoder().feed(tunnel_proto.config("169.254.26.1", 24, 1400))
        self.assertEqual(tunnel_proto.parse_config(payload), ("169.254.26.1", 24))
        self.assertEqual(tunnel_proto.parse_config_mtu(payload), 1400)
        (kind, payload), = tunnel_proto.Decoder().feed(tunnel_proto.config("169.254.26.1", 24))
        self.assertIsNone(tunnel_proto.parse_config_mtu(payload))

    def test_station_messages(self):
        connect = mp.encode_packet(mp.PacketType.CONNECT, b"node")
        d = tunnel_proto.Decoder()
        msgs = d.feed(tunnel_proto.station_open(3, connect) + tunnel_proto.station_closed(3))
        self.assertEqual(msgs, [(tunnel_proto.STATION_OPEN, b"\x03" + connect), (tunnel_proto.STATION_CLOSED, b"\x03")])


@unittest.skipIf(helper is None, "windows/ldn_tunnel.py can't load here")
class TestHelper(unittest.TestCase):
    def test_same_framing_as_the_bridge(self):
        self.assertEqual(
            (helper.CONFIG, helper.PACKET, helper.SCAN, helper.SCAN_RESULT, helper.STATION_OPEN, helper.STATION_CLOSED),
            (tunnel_proto.CONFIG, tunnel_proto.PACKET, tunnel_proto.SCAN, tunnel_proto.SCAN_RESULT,
             tunnel_proto.STATION_OPEN, tunnel_proto.STATION_CLOSED))
        self.assertEqual(helper.HEADER.format, tunnel_proto.HEADER.format)
        self.assertEqual(helper.SCAN_PACKET, mp.encode_packet(mp.PacketType.SCAN))

    def test_control_address_is_the_last_host_address(self):
        self.assertEqual(helper.control_address("169.254.26.1", 24), "169.254.26.254")
        self.assertEqual(helper.control_address("169.254.26.3", 24), "169.254.26.254")
        self.assertEqual(helper.control_address("10.0.0.1", 16), "10.0.255.254")

    def setUp(self):
        # The bridge's end of the relay, and the helper's.
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.helper_sock = socket.create_connection(listener.getsockname())
        self.bridge_sock, _ = listener.accept()
        listener.close()
        self.bridge_sock.settimeout(3)
        self.link = helper.Link(tun=None, sock=self.helper_sock)
        self.link.emulator_ip = EMULATOR_IP
        self.decoder = tunnel_proto.Decoder()
        self.pending = []

    def tearDown(self):
        self.link.close()
        self.bridge_sock.close()

    def next_message(self):
        while not self.pending:
            data = self.bridge_sock.recv(65536)
            self.assertTrue(data, "the helper hung up")
            self.pending += self.decoder.feed(data)
        return self.pending.pop(0)

    def fake_port(self, kind):
        s = socket.socket(socket.AF_INET, kind)
        s.bind((EMULATOR_IP, 0))
        s.settimeout(3)
        self.addCleanup(s.close)
        return s, s.getsockname()[1]

    def test_scan_passes_on_the_emulators_answer(self):
        emulator, port = self.fake_port(socket.SOCK_DGRAM)
        answer = mp.encode_packet(mp.PacketType.SCAN_RESP, hosted().pack())

        def reply():
            data, addr = emulator.recvfrom(100)
            self.assertEqual(data, mp.encode_packet(mp.PacketType.SCAN))
            emulator.sendto(answer, addr)
        t = threading.Thread(target=reply)
        t.start()
        with mock.patch.object(helper, "MITM_PORT", port):
            self.link.scan(9)
        t.join()
        self.assertEqual(self.next_message(), (tunnel_proto.SCAN_RESULT, b"\x09" + answer))

    def test_scan_with_nobody_hosting(self):
        _, port = self.fake_port(socket.SOCK_DGRAM)
        with mock.patch.object(helper, "MITM_PORT", port):
            self.link.scan(1)
        self.assertEqual(self.next_message(), (tunnel_proto.SCAN_RESULT, b"\x01"))

    def test_station_until_the_emulator_hangs_up(self):
        emulator, port = self.fake_port(socket.SOCK_STREAM)
        emulator.listen(1)
        connect = mp.encode_packet(mp.PacketType.CONNECT, b"node")
        with mock.patch.object(helper, "MITM_PORT", port):
            t = threading.Thread(target=self.link.hold_station, args=(2, connect))
            t.start()
            conn, _ = emulator.accept()
            conn.settimeout(3)
            self.assertEqual(conn.recv(100), connect)
            conn.close()
            t.join(3)
        self.assertEqual(self.next_message(), (tunnel_proto.STATION_CLOSED, b"\x02"))

    def test_station_the_bridge_closes(self):
        emulator, port = self.fake_port(socket.SOCK_STREAM)
        emulator.listen(1)
        with mock.patch.object(helper, "MITM_PORT", port):
            t = threading.Thread(target=self.link.hold_station, args=(4, b"x"))
            t.start()
            conn, _ = emulator.accept()
            conn.settimeout(3)
            conn.recv(100)
            self.link.handle(helper.STATION_CLOSED, b"\x04")
            t.join(3)
            self.assertEqual(conn.recv(100), b"")  # the emulator sees the station leave
            conn.close()
        self.assertFalse(t.is_alive())
        # Nothing comes back: the bridge already knows.
        self.helper_sock.close()
        self.assertEqual(self.bridge_sock.recv(100), b"")


@unittest.skipIf(trio is None, "needs trio")
class TestBridgeSide(unittest.TestCase):
    def make_link(self):
        from ldn_bridge.windows_link import WindowsLink
        with mock.patch("ldn_bridge.windows_link.Path") as path:
            path.return_value.read_text.return_value = "02:00:00:00:00:01\n"
            return WindowsLink("ldn", "169.254.7.1", "169.254.7.255", 11452, host_ip=lambda: "169.254.7.1",
                               node_macs=dict, scan_response=None)

    def run_with_helper(self, fake_helper, test):
        link = self.make_link()

        async def main():
            bridge_end, helper_end = trio.testing.memory_stream_pair()
            async with trio.open_nursery() as n:
                n.start_soon(link._serve_helper, bridge_end)
                await trio.testing.wait_all_tasks_blocked()
                n.start_soon(fake_helper, helper_end)
                await test(link)
                n.cancel_scope.cancel()
        trio.run(main)

    @staticmethod
    async def messages(stream):
        decoder = tunnel_proto.Decoder()
        while True:
            data = await stream.receive_some(65536)
            if not data:
                return
            for msg in decoder.feed(data):
                yield msg

    def test_scan(self):
        answer = mp.encode_packet(mp.PacketType.SCAN_RESP, hosted().pack())

        async def fake_helper(stream):
            async for kind, payload in self.messages(stream):
                if kind == tunnel_proto.SCAN:
                    await stream.send_all(tunnel_proto.encode(tunnel_proto.SCAN_RESULT, payload + answer))

        async def test(link):
            info = await link.scan(0.25)
            self.assertEqual(info.scene_id, 5)
            self.assertEqual(info.advertise_data, b"code")
        self.run_with_helper(fake_helper, test)

    def test_scan_ignores_a_late_answer(self):
        answer = mp.encode_packet(mp.PacketType.SCAN_RESP, hosted().pack())

        async def fake_helper(stream):
            async for kind, payload in self.messages(stream):
                if kind == tunnel_proto.SCAN:
                    await stream.send_all(tunnel_proto.encode(tunnel_proto.SCAN_RESULT, bytes([payload[0] - 1]) + answer))
                    await stream.send_all(tunnel_proto.encode(tunnel_proto.SCAN_RESULT, payload))

        async def test(link):
            self.assertIsNone(await link.scan(0.25))
        self.run_with_helper(fake_helper, test)

    def test_station_ends_when_the_emulator_hangs_up(self):
        node = mp.NodeInfo(ip="169.254.7.2", node_id=1, is_connected=True, user_name=b"Switch")

        async def fake_helper(stream):
            async for kind, payload in self.messages(stream):
                if kind == tunnel_proto.STATION_OPEN:
                    self.assertEqual(payload[0], 1)
                    self.assertEqual(mp.decode_packet(payload[1:])[0], mp.PacketType.CONNECT)
                    await stream.send_all(tunnel_proto.station_closed(1))

        async def test(link):
            with trio.fail_after(3):
                await link.hold_station(1, node)
        self.run_with_helper(fake_helper, test)

    def test_leaving_station_tells_the_helper(self):
        node = mp.NodeInfo(ip="169.254.7.2", node_id=1, is_connected=True, user_name=b"Switch")
        seen = []

        async def fake_helper(stream):
            async for kind, payload in self.messages(stream):
                seen.append((kind, payload[:1]))

        async def test(link):
            with trio.move_on_after(0.2):
                await link.hold_station(1, node)
            await trio.testing.wait_all_tasks_blocked()
        self.run_with_helper(fake_helper, test)
        self.assertEqual([k for k, _ in seen], [tunnel_proto.CONFIG, tunnel_proto.STATION_OPEN,
                                                tunnel_proto.STATION_CLOSED])


if __name__ == "__main__":
    unittest.main()
