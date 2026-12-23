"""Offline tests for UARTMID framing. All framed test data is inert text."""

import contextlib
import hashlib
import io
import struct
import unittest

if __package__:
    from .uartmid_peer import UartMidTxDecoder, _FCS_TABLE
else:
    from uartmid_peer import UartMidTxDecoder, _FCS_TABLE


# Independent FCS values from bit-reflected binascii.crc_hqx on plain text.
# These are parser fixtures only. No vehicle command or boot record is built.
_TEXT = b"\x7e\xff\x03abc\x09\x47\x7e"
_ESCAPED = b"\x7e\xff\x03text\x7d\x5e\x7d\x5d\xec\x15\x7e"
_ESCAPED_FCS = b"\x7e\xff\x03text113\x60\x7d\x5d\x7e"
_TEN = b"\x7e\xff\x031234567890\xba\xf9\x7e"
_TWELVE = b"\x7e\xff\x03abcdefghijkl\x6c\xb2\x7e"


def decode(*chunks):
    decoder = UartMidTxDecoder()
    for chunk in chunks:
        decoder.feed(chunk)
    return decoder.finish()


class UartMidTxTests(unittest.TestCase):
    def test_lookup_table_matches_extracted_driver(self):
        # SHA-256 of 16418-devc-uartmid-fa90c7d312.elf offsets [0x48a0, 0x4aa0).
        self.assertEqual(
            hashlib.sha256(struct.pack("<256H", *_FCS_TABLE)).hexdigest(),
            "638dbc5f735cced09b3d0d767a72a8800baeb1b3bb399a514af61b3ea7be8a01",
        )

    def test_split_at_every_boundary_and_single_octets(self):
        stream = b"noise\x7e" + _TEXT + _ESCAPED[1:] + _ESCAPED_FCS + _TEN + _TWELVE
        expected = decode(stream)
        self.assertEqual(
            {name: count for name, count in expected.items() if count},
            dict(bytes_seen=len(stream), noise_bytes=5, valid_frames=5,
                 length_other=3, length_10=1, length_12=1),
        )
        for split in range(len(stream) + 1):
            with self.subTest(split=split):
                self.assertEqual(decode(stream[:split], b"", stream[split:]), expected)
        self.assertEqual(decode(*(bytes([v]) for v in stream)), expected)

    def test_recovery_after_rejection(self):
        cases = (
            ("bad_address", b"\x7e\x00\x03abc\x09\x47\x7e"),
            ("bad_control", b"\x7e\xff\x00abc\x09\x47\x7e"),
            ("bad_escape", b"\x7e\xff\x03t\x7d\x7e"),
            ("bad_escape", b"\x7e\xff\x03t\x7d\x00s\x7e"),
            ("bad_checksum", b"\x7e\xff\x03abc\x09\x46\x7e"),
            ("too_short", b"\x7e\xff\x7e"),
            ("too_short", b"\x7e\xff\x03\x1c\xc2\x7e"),
            ("too_long", b"\x7e\xff\x03" + b"X" * 297 + b"\xe8\x80\x7e"),
        )
        for key, rejected in cases:
            with self.subTest(error=key, length=len(rejected)):
                result = decode(rejected, _TEXT[1:])
                self.assertEqual(result[key], 1)
                self.assertEqual(result["valid_frames"], 1)
                self.assertEqual(result["length_other"], 1)
                self.assertEqual(sum(v for k, v in result.items() if k not in
                                     {"bytes_seen", "noise_bytes", "valid_frames",
                                      "length_other", key}), 0)

    def test_checksum_precedes_classification(self):
        # Disturb one bit in each ASCII position or either check byte.
        for i in range(3, len(_TWELVE) - 1):
            damaged = bytearray(_TWELVE)
            damaged[i] ^= 1
            result = decode(bytes(damaged))
            self.assertEqual(result["bad_checksum"], 1)
            self.assertEqual(result["length_12"], 0)
            self.assertEqual(result["valid_frames"], 0)

    def test_size_limits_and_unterminated_stream(self):
        smallest = b"\x7e\xff\x03a\xd8\x58\x7e"
        largest = b"\x7e\xff\x03" + b"X" * 296 + b"\x1b\x0f\x7e"
        self.assertEqual(decode(smallest, largest)["valid_frames"], 2)
        decoder = UartMidTxDecoder()
        decoder.feed(b"\x7e\xff\x03" + b"X" * 100_000)
        self.assertEqual(decoder.snapshot()["too_long"], 1)
        decoder.feed(_TEXT)
        self.assertEqual(decoder.finish()["valid_frames"], 1)

    def test_snapshot_and_eof_do_not_join_connections(self):
        decoder = UartMidTxDecoder()
        decoder.feed(_ESCAPED[:8])  # Just after an escape.
        before = decoder.snapshot()
        self.assertEqual(before["truncated"], 0)
        before["valid_frames"] = 999
        decoder.feed(_ESCAPED[8:])
        self.assertEqual(decoder.snapshot()["valid_frames"], 1)
        decoder.feed(_TEXT[:-1])
        end = decoder.finish()
        self.assertEqual(end["truncated"], 1)
        self.assertEqual(decoder.finish(), end)
        decoder.feed(_TEXT[-1:])
        self.assertEqual(decoder.finish()["valid_frames"], 1)
        self.assertEqual(decode(b"\x7e\x7e\x7e")["truncated"], 0)
        self.assertEqual(decode(b"\x7e\xff\x03\x7d")["truncated"], 1)
        self.assertEqual(decode(b"")["bytes_seen"], 0)

    def test_valid_exfm_event_id_histogram(self):
        decoder = UartMidTxDecoder()
        decoder._record_valid(length=12, exfm=False, event=4)
        decoder._record_valid(length=10, exfm=True, event=4)
        self.assertEqual(decoder.event_counts(), {})
        for event in (0x00, 0x03, 0x03, 0xff):
            decoder._record_valid(length=12, exfm=True, event=event)
        decoder.event_counts().clear()
        self.assertEqual(decoder.event_counts(), {"00": 1, "03": 2, "ff": 1})

    def test_unclassified_event_survives_wire_parser(self):
        header = b"\xff\x03\x90\x41abcdefghij"
        reg = 0xffff
        for byte in header:
            reg ^= byte
            for _ in range(8):
                reg = (reg >> 1) ^ (0x8408 if reg & 1 else 0)
        framed = header + (reg ^ 0xffff).to_bytes(2, "little")
        wire = b"\x7e" + framed.replace(b"\x7d", b"\x7d\x5d").replace(b"\x7e", b"\x7d\x5e") + b"\x7e"
        decoder = UartMidTxDecoder()
        decoder.feed(wire[:5])
        decoder.feed(wire[5:] + wire.replace(b"abc", b"xyz"))
        self.assertEqual(decoder.event_counts(), {"41": 1})
        self.assertEqual(decoder.finish()["bad_checksum"], 1)

    def test_event_buckets_from_metadata_only(self):
        # Exercise semantic classification without synthesizing any EXFM bytes.
        decoder = UartMidTxDecoder()
        decoder._record_valid(length=12, exfm=False, event=0)
        decoder._record_valid(length=12, exfm=True, event=0x20)
        decoder._record_valid(length=10, exfm=True, event=0)
        decoder._record_valid(length=1, exfm=True, event=0)
        decoder._record_valid(length=12, exfm=True, event=None)
        self.assertEqual(decoder.snapshot()["boot_conf_candidate"], 0)
        decoder._record_valid(length=12, exfm=True, event=0)
        result = decoder.finish()
        self.assertEqual(result["boot_conf_candidate"], 1)
        self.assertEqual(result["exfm_tx"], 5)
        self.assertEqual(result["exfm_event_00"], 2)
        self.assertEqual(result["exfm_event_20"], 1)
        self.assertEqual(result["exfm_event_other"], 1)
        self.assertEqual(result["exfm_event_missing"], 1)

    def test_counters_only_no_output_or_payload_history(self):
        decoder = UartMidTxDecoder()
        initial = decoder.snapshot()
        self.assertTrue(all(count == 0 for count in initial.values()))
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
            self.assertIsNone(decoder.feed(_TWELVE + _ESCAPED[:-1]))
            self.assertFalse(any(isinstance(x, (bytes, bytearray, memoryview))
                                 for x in vars(decoder).values()))
            result = decoder.finish()
        self.assertEqual(captured.getvalue(), "")
        self.assertEqual(result.keys(), initial.keys())
        self.assertTrue(all(type(count) is int for count in result.values()))


if __name__ == "__main__":
    unittest.main()
