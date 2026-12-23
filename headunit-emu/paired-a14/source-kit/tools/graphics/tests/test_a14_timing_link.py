"""In-memory Ethernet and Windows loopback only. No guest or phone."""
from pathlib import Path
import asyncio
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_projection_link as projection
import a14_timing_link as timing
import a14_controller_check as check


MAC = bytes.fromhex("5255c0000202")
STAMP = bytes.fromhex("c123456712345678")


def request(local=6020, port=51133, stamp=STAMP):
    ip = struct.pack("!BBHHHBBH", 0x45, 0, 60, 1, 0x4000, 64, 17, 0)
    ip += projection.GUEST_IP + projection.HOST_IP
    udp = struct.pack("!4H", local, port, 40, 0)
    return (MAC + projection.SOURCE_MAC + b"\x08\x00" + ip + udp +
            timing.REQUEST + bytes(20) + stamp)


def answer(stamp=STAMP):
    return timing.RESPONSE + bytes(4) + stamp + bytes(range(16))


class TimingTests(unittest.TestCase):
    def test_wire_format(self):
        link = timing.TimingLink()
        frame = request()
        port, data = link.request(frame)
        self.assertEqual(port, 51133)
        self.assertEqual(data, frame[42:])
        reply = link.reply(port, answer())
        self.assertEqual(reply[:14], projection.SOURCE_MAC + MAC + b"\x08\x00")
        self.assertEqual(reply[26:34], projection.HOST_IP + projection.GUEST_IP)
        self.assertEqual(struct.unpack_from("!HHH", reply, 34), (port, 6020, 40))
        self.assertEqual(reply[42:], answer())
        self.assertEqual(check.controller.checksum(reply[14:34]), 0)
        pseudo = reply[26:34] + struct.pack("!BBH", 0, 17, 40)
        self.assertEqual(check.controller.checksum(pseudo + reply[34:]), 0)
        self.assertIsNone(link.reply(port, answer()))

    def test_rejects_unrelated_traffic_and_stale_clock_responses(self):
        link = timing.TimingLink()
        frame = request()
        for offset in (0, 6, 12, 14, 17, 20, 23, 26, 30, 34, 39, 42, 43, 45):
            invalid = bytearray(frame)
            invalid[offset] ^= 1
            self.assertIsNone(link.request(bytes(invalid)))
        for other in (request(53), request(6020, 0), frame[:-1], frame + b"\0", b""):
            self.assertIsNone(link.request(other))
        self.assertIsNone(link.reply(51133, answer()))
        link.request(frame)
        self.assertIsNone(link.request(request(port=51134)))
        stamp = bytes(range(8))
        link.request(request(stamp=stamp))
        self.assertIsNone(link.reply(51133, answer()))
        self.assertIsNone(link.reply(51134, answer(stamp)))
        self.assertIsNone(link.reply(51133, answer(stamp)[:-1]))
        self.assertIsNotNone(link.reply(51133, answer(stamp)))

    def test_diagnostic_cannot_use_real_application_port(self):
        link = timing.TimingLink(check_port=51133)
        self.assertIsNone(link.request(request()))
        self.assertIsNone(link.request(request(local=54000, port=51134)))
        self.assertIsNone(link.request(request(local=23)))
        self.assertIsNotNone(link.request(request(local=54000)))
        for invalid in (True, -1, 53, 65536):
            with self.assertRaises(ValueError):
                timing.TimingLink(check_port=invalid)


class LoopbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_separate_clock_lifetimes(self):
        first = timing.LocalClock()
        self.addCleanup(first.close)
        second = timing.LocalClock()
        self.addCleanup(second.close)
        self.assertNotEqual(first.port, second.port)
        for clock in (first, second):
            calls = []
            replies = asyncio.Queue()
            await clock.start(replies.put_nowait, lambda: calls.append(True))
            try:
                bridge = clock.session.bridge
                endpoint = bridge.udp.get_extra_info("sockname")
                for stamp in (STAMP, bytes(range(8)), STAMP[::-1]):
                    frame = request(local=51235, port=clock.port, stamp=stamp)
                    self.assertTrue(await asyncio.to_thread(clock.session.submit, frame))
                    reply = await asyncio.wait_for(replies.get(), 2)
                    self.assertEqual(reply[42:46], timing.RESPONSE)
                    self.assertEqual(reply[50:58], stamp)
                    self.assertNotEqual(reply[58:66], bytes(8))
                    self.assertNotEqual(reply[66:], bytes(8))
                    self.assertEqual(struct.unpack_from("!HH", reply, 34), (clock.port, 51235))
                    self.assertEqual(bridge.udp.get_extra_info("sockname"), endpoint)
                    self.assertTrue(calls)
                    self.assertIsNone(clock.session.link.outstanding)
                self.assertEqual((bridge.count_guest, bridge.count_phone), (3, 3))
            finally:
                await clock.shutdown()
            self.assertFalse(clock.session.submit(frame))

    async def test_retired_owner_cannot_send_again(self):
        clock = timing.LocalClock()
        alive = True
        def guard():
            if not alive:
                raise RuntimeError("revoked")
        try:
            await clock.start(self.fail, guard)
            alive = False
            self.assertTrue(clock.session.submit(request(local=51235, port=clock.port)))
            await asyncio.sleep(0)  # let the enqueue callback run
            bridge = clock.session.bridge
            self.assertTrue(bridge.closed)
            self.assertEqual(bridge.count_guest, 0)
            self.assertFalse(clock.session.submit(request(local=51235, port=clock.port)))
        finally:
            await clock.shutdown()

    async def test_clock_rejects_stale_reply_without_spending_credit(self):
        responses = []
        bridge = timing.PhoneOutboundTimingBridge((timing.LOOPBACK, 0), None,
                   peer_ip=timing.LOOPBACK, accept_guard=lambda: None, max_datagrams=1)
        session = timing.TimingSession(bridge, responses.append)
        # Bind a private loopback peer. Do not send to an unowned port.
        peer, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            asyncio.DatagramProtocol, local_addr=(timing.LOOPBACK, 0))
        remote = peer.get_extra_info("sockname")
        try:
            await session.start()
            self.assertTrue(session.submit(request(port=remote[1])))
            await asyncio.sleep(0)
            bridge._from_phone(answer(STAMP[::-1]), remote)
            self.assertEqual((bridge.count_phone_reply, len(responses)), (0, 0))
            bridge._from_phone(answer(), remote)
            self.assertEqual((bridge.count_phone_reply, len(responses)), (1, 1))
        finally:
            peer.close()
            await session.shutdown()


if __name__ == "__main__":
    unittest.main()
