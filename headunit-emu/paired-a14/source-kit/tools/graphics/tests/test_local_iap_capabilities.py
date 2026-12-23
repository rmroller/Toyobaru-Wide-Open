"""Synthetic A14 link packets only. The check has no transport dependencies."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import FrozenInstanceError, astuple
from io import StringIO
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "radio_peer"))
try:
    from local_iap_capabilities import CapabilityQuery
finally:
    sys.path.pop(0)


def checked(data):
    return data + bytes([(-sum(data)) % 256])


def packet(payload=b"", seq=255, ack=50, session=10, flags=0x40):
    size = 9 if not payload else 10 + len(payload)
    header = struct.pack(">HHBBBB", 0xFF5A, size, flags, seq, ack, session)
    return checked(header) + (checked(payload) if payload else b"")


def syn(seq=254, sessions=b"\x0a\x00\x01\x0c\x02\x01"):
    parameters = bytes.fromhex("01 01 08 00 05 dc 02 ee 1e 01")
    return packet(parameters + sessions, seq, 0, 0, 0x80)


def field(key, content=b""):
    return struct.pack(">HH", 4 + len(content), key) + content


def message(body, kind=0x1D01):
    return struct.pack(">HHH", 0x4040, 6 + len(body), kind) + body


BT = field(17, field(0, b"\0\x03") + field(2))
WLAN = field(24, field(0, b"\0\x04") + field(2) + field(4))
TX = field(6, bytes.fromhex("1234 5703"))
RX = field(7, bytes.fromhex("4e0e 5702 1234 4e0d"))
BODY = BT + field(300, b"\0") + RX + WLAN + TX
RESPONSE = message(BODY)
ACK = packet(seq=50, ack=255, session=0)
EMPTY = packet(session=0)


def query_after_ack():
    return CapabilityQuery(syn(), 49, 254)


class QueryTests(unittest.TestCase):
    def rejected(self, query, data):
        with self.assertRaises(ValueError) as failure:
            query.feed(data)
        self.assertEqual(failure.exception.args, ())
        self.assertIsNone(query.result)
        self.assertFalse(query._wire or query._message)
        with self.assertRaises(ValueError):
            query.feed(packet(RESPONSE))

    def test_request_and_complete_result(self):
        query = query_after_ack()
        self.assertIsNone(query.result)
        self.assertTrue(query.request == packet(bytes.fromhex("4040 0006 1d00"), 50, 254))
        self.assertEqual(query.feed(EMPTY), b"")
        self.assertTrue(query.feed(packet(RESPONSE)) == ACK)
        self.assertEqual(astuple(query.result), (True,) * 5)
        self.assertFalse(query._wire or query._message)
        with self.assertRaises(FrozenInstanceError):
            query.result.wireless = False
        with self.assertRaises(ValueError):
            query.feed(EMPTY)

    def test_bt_only_lists_and_independent_directions(self):
        for body, expected in (
            (BT, (True, False, False, False, False)),
            (BT + TX, (True, False, True, False, False)),
            (WLAN + RX, (False, True, False, True, True)),
            (BT + field(6, bytes.fromhex("5702 4e0d 4e0e")) +
             field(7, bytes.fromhex("5703 4e0e")), (True, False, False, False, False)),
            (BT + field(7, bytes.fromhex("4e0d 5702")), (True, False, False, True, False)),
        ):
            query = query_after_ack()
            self.assertTrue(query.feed(packet(message(body))) == ACK)
            self.assertEqual(astuple(query.result), expected)

    def test_fragmented_and_coalesced_frames_across_sequence_wrap(self):
        ack2 = packet(seq=50, ack=0, session=0)
        for i in range(1, len(RESPONSE)):
            wire = EMPTY + packet(RESPONSE[:i]) + EMPTY + packet(RESPONSE[i:], 0)
            query = query_after_ack()
            self.assertTrue(query.feed(wire) == ACK + ack2)
            self.assertEqual(astuple(query.result), (True,) * 5)
        for i in range(1, len(wire)):
            query = query_after_ack()
            reply = query.feed(wire[:i])
            self.assertIsNone(query.result)
            self.assertTrue(reply + query.feed(wire[i:]) == ACK + ack2)
        query = query_after_ack()
        self.assertTrue(b"".join(query.feed(bytes([b])) for b in wire) == ACK + ack2)

    def test_syn_session_and_both_initial_sequences_wrap(self):
        query = CapabilityQuery(syn(254, b"\x0c\x02\x01\x31\x00\x01"), 255, 255)
        self.assertTrue(query.request == packet(bytes.fromhex("4040 0006 1d00"), 0, 255, 49))
        self.assertTrue(query.feed(packet(RESPONSE, 0, 0, 49)) == packet(seq=0, ack=0, session=0))

    def test_invalid_syn_or_reply_sequence(self):
        bad = [None, bytearray(syn()), syn()[:-1], syn() + b"\0",
               syn()[:8] + b"\0" + syn()[9:], syn()[:-1] + b"\0"]
        bad.extend(syn(sessions=bytes.fromhex(ids)) for ids in (
            "000001 0c0201", "0a0001 0a0201", "0a0001 0c0001",
            "0a0002 0c0201", "0a0201 0c0201"))
        invalid = (True, None, -1, 256, 0.5)
        for frame, reply, accessory in ([(frame, 49, 255) for frame in bad] +
                                        [(syn(), seq, 255) for seq in invalid] +
                                        [(syn(), 49, seq) for seq in invalid]):
            with self.assertRaises(ValueError) as failure:
                CapabilityQuery(frame, reply, accessory)
            self.assertEqual(failure.exception.args, ())

    def test_limits_include_ack_only_frames_and_message_header(self):
        body = BT + field(300, bytes(4096 - len(BT) - 4))
        large = message(body)
        query = query_after_ack()
        frames = b"".join(packet(large[i:i + 1500], (255 + n) % 256)
                          for n, i in enumerate(range(0, len(large), 1500)))
        self.assertEqual(len(query.feed(EMPTY * 9 + frames)), 27)
        self.assertTrue(query.result.bluetooth)
        self.rejected(query_after_ack(), EMPTY * 12)
        self.rejected(query_after_ack(), packet(message(body + b"\0")[:6]))
        self.rejected(query_after_ack(), packet(large + b"\0")[:4])
        self.rejected(query_after_ack(), bytes(5000))

    def test_malformed_link_or_message_retires_query_silently(self):
        valid = packet(RESPONSE)
        broken = []
        for index in (0, 1, 8, -1):
            frame = bytearray(valid)
            frame[index] ^= 1
            broken.append(bytes(frame))
        broken += [None, b"", bytearray(valid), packet(RESPONSE, 0), packet(RESPONSE, ack=51),
                   packet(RESPONSE, session=12), packet(RESPONSE, flags=0xC0), packet(),
                   packet(ack=51, session=0), valid + b"\xff", bytes.fromhex("ff5a 000a"),
                   packet(message(BT, kind=0x1D00)), packet(b"xx"), packet(message(b"")),
                   packet(RESPONSE + b"\0"), packet(RESPONSE[:4]) + packet(RESPONSE[4:])]
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            for data in broken:
                self.rejected(query_after_ack(), data)
            for body in (BT + b"\0", BT + TX + TX, RX + RX, WLAN * 2, field(17), field(24),
                         field(17, b"\0\0\0\0"), field(24, field(2) + b"\0"),
                         field(24, b"\0\x05\0\0"), field(6, b"\0"), field(7, b"\0"),
                         b"\0\x03\0\0", b"\0\x06\0\0"):
                self.rejected(query_after_ack(), packet(message(body)))
        self.assertFalse(out.getvalue())


if __name__ == "__main__":
    unittest.main()
