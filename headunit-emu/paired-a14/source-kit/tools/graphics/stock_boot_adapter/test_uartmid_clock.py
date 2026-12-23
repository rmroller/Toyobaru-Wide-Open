"""Offline clock fixtures. No guest, sockets, hardware or clock changes."""

from datetime import datetime, timezone
import unittest
from unittest.mock import call, patch

if __package__:
    from . import uartmid_clock
    from .uartmid_peer import UartMidTxDecoder
else:
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from stock_boot_adapter import uartmid_clock
    from stock_boot_adapter.uartmid_peer import UartMidTxDecoder


class RtcFrameTests(unittest.TestCase):
    # Expected FCS octets calculated separately with bit-reflected crc_hqx.
    def test_calendar_layout_and_escaping(self):
        for stamp, expected in (
            ("2000-01-01T00:00:00", "7e ff 03 30 01 00 00 00 00 01 01 00 36 61 7e"),
            ("2024-02-29T23:59:58", "7e ff 03 30 01 58 59 23 00 29 02 24 ed 5d 7e"),
            ("2099-12-31T23:59:59", "7e ff 03 30 01 59 59 23 00 31 12 99 90 7a 7e"),
            ("2025-02-14T12:00:28", "7e ff 03 30 01 28 00 12 00 14 02 25 7d 5e 9e 7e"),
            ("2025-02-14T12:00:55", "7e ff 03 30 01 55 00 12 00 14 02 25 7d 5d a1 7e"),
        ):
            with self.subTest(stamp=stamp), patch.object(uartmid_clock, "datetime") as clock:
                clock.now.return_value = datetime.fromisoformat(stamp + "+00:00")
                wire = uartmid_clock.rtc_frame()
                clock.now.assert_called_once_with(timezone.utc)
                self.assertEqual(wire, bytes.fromhex(expected))
                decoder = UartMidTxDecoder()
                for octet in wire:
                    decoder.feed(bytes([octet]))
                counts = decoder.snapshot()
                self.assertEqual(counts["valid_frames"], 1)
                self.assertEqual(counts["length_other"], 1)
                self.assertEqual(counts["exfm_tx"], 0)

    def test_takes_one_fresh_utc_sample_per_frame(self):
        with patch.object(uartmid_clock, "datetime") as clock:
            clock.now.side_effect = (
                datetime(2029, 12, 31, 23, 59, 59, 999999, tzinfo=timezone.utc),
                datetime(2030, 1, 1, tzinfo=timezone.utc),
            )
            self.assertEqual(uartmid_clock.rtc_frame(),
                             bytes.fromhex("7e ff 03 30 01 59 59 23 00 31 12 29 1b cf 7e"))
            self.assertEqual(uartmid_clock.rtc_frame(),
                             bytes.fromhex("7e ff 03 30 01 00 00 00 00 01 01 30 b5 50 7e"))
            self.assertEqual(clock.now.call_args_list, [call(timezone.utc)] * 2)

    def test_out_of_century_fails_without_wrapping(self):
        for year in (1999, 2100):
            with self.subTest(year=year), patch.object(uartmid_clock, "datetime") as clock:
                clock.now.return_value = datetime(year, 1, 1, tzinfo=timezone.utc)
                with self.assertRaises(ValueError):
                    uartmid_clock.rtc_frame()


if __name__ == "__main__":
    unittest.main()
