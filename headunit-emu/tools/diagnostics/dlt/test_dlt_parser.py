"""DLT v1 storage fixtures from the wire layout."""
import struct
import unittest

from dlt_parser import iter_records

STORAGE = b"DLT\x01" + struct.pack("<II", 123, 456) + b"ECU0"


def record(flags, counter, body):
    return STORAGE + struct.pack(">BBH", flags, counter, 4 + len(body)) + body


class DltTests(unittest.TestCase):
    def test_full_header_and_verbose_arguments(self):
        args = bytes.fromhex("00020000 0400 61626300 23000000 feffffff")
        body = b"ECU1" + struct.pack(">II", 1234, 4321) + b"\x41\x02DIPD2IPD" + args
        message, = iter_records(record(0x3d, 255, body), resync=False)
        self.assertEqual((message.ecu, message.session, message.timestamp), (b"ECU1", 1234, 4321))
        self.assertEqual((message.appid, message.ctid, message.seq), (b"DIPD", b"2IPD", 255))
        self.assertEqual(list(message.entries()), [(0x200, b"abc\0"), (0x23, b"\xfe\xff\xff\xff")])

    def test_big_endian_raw_argument_and_embedded_magic(self):
        payload = b"preDLT\x01post"
        body = b"\x01\x01TESTCTX0" + struct.pack(">IH", 0x400, len(payload)) + payload
        first = record(0x23, 8, body)
        second = record(0x20, 9, b"plain")
        decoded = list(iter_records(first + second, resync=False))
        self.assertEqual([r.off for r in decoded], [0, len(first)])
        self.assertEqual(decoded[0].raw, first)
        self.assertEqual(list(decoded[0].entries()), [(0x400, payload)])
        self.assertIsNone(decoded[1].fmt)
        self.assertEqual(decoded[1].payload, b"plain")

    def test_recovery_only_after_a_damaged_header(self):
        damaged = STORAGE + bytes.fromhex("3d 01 0004") + b"garbage"
        valid = record(0x20, 10, b"next")
        self.assertEqual([r.off for r in iter_records(damaged + valid)], [len(damaged)])
        with self.assertRaises(ValueError):
            list(iter_records(damaged + valid, resync=False))
        with self.assertRaises(ValueError):
            list(iter_records(valid[:-1], resync=False))


if __name__ == "__main__":
    unittest.main()
