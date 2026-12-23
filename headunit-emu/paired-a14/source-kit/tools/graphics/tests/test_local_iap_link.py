"""Synthetic link frames only. No controller, guest, or transport is needed."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "radio_peer"))
try:
    from local_iap_link import LocalLink, make_syn_ack
finally:
    sys.path.pop(0)


DETECT = bytes.fromhex("ff 55 02 00 ee 10")
PARAMS = bytes.fromhex("01 01 08 00 05 dc 02 ee 1e 01 0a 00 01 0c 02 01 ec")
SYN = bytes.fromhex("ff 5a 00 1a 80 fe 00 00 0f") + PARAMS
SYN_ACK = bytes.fromhex("ff 5a 00 1a c0 31 fe 00 9e") + PARAMS
ACK = bytes.fromhex("ff 5a 00 09 40 ff 31 00 2e")
STEPS = (("detect", DETECT, DETECT, "syn"),
         ("syn", SYN, SYN_ACK, "ack"),
         ("ack", ACK, b"", "done"))


def change(frame, index, value):
    """Isolate a field check from header and payload checksum checks."""
    data = bytearray(frame)
    data[index] = value
    data[8] = -sum(data[:8]) % 256
    if len(data) > 9:
        data[-1] = -sum(data[9:-1]) % 256
    return bytes(data)


class LocalLinkTests(unittest.TestCase):
    def at(self, step):
        link = LocalLink()
        for before, frame, expected, after in STEPS[:step]:
            self.assertEqual(link.state, before)
            self.assertEqual(link.feed(frame), expected)
            self.assertEqual(link.state, after)
        return link

    def rejected(self, link, data):
        before = link.state
        with self.assertRaises(ValueError) as caught:
            link.feed(data)
        self.assertEqual(caught.exception.args, ())
        self.assertEqual(link.state, before)

    def test_every_split_and_byte_at_a_time(self):
        for step, (before, frame, expected, after) in enumerate(STEPS):
            for split in range(1, len(frame)):
                link = self.at(step)
                self.assertEqual(link.feed(frame[:split]), b"")
                self.assertEqual(link.state, before)
                self.assertEqual(link.feed(frame[split:]), expected)
                self.assertEqual(link.state, after)
        link = LocalLink()
        for before, frame, expected, after in STEPS:
            for byte in frame[:-1]:
                self.assertEqual(link.feed(bytes([byte])), b"")
                self.assertEqual(link.state, before)
            self.assertEqual(link.feed(frame[-1:]), expected)
            self.assertEqual(link.state, after)

    def test_sequence_echo_and_preserved_parameters(self):
        self.assertEqual(make_syn_ack(SYN), SYN_ACK)
        for seq in (0, 1, 255):
            syn = change(change(SYN, 5, seq), 22, 13)
            expected = change(change(SYN_ACK, 6, seq), 22, 13)
            link = self.at(1)
            self.assertEqual(link.feed(syn), expected)
            self.assertEqual(link.feed(change(ACK, 5, seq)), b"")
            self.assertEqual(link.state, "done")

    def test_bad_checksums_and_detection(self):
        for step, (_, frame, _, _) in enumerate(STEPS):
            for i in range(len(frame)):
                damaged = frame[:i] + bytes([frame[i] ^ 1]) + frame[i+1:]
                self.rejected(self.at(step), damaged)

    def test_wrong_header_profile_or_ack_even_with_valid_checksums(self):
        for step, frame, offsets in ((1, SYN, (0, 1, 2, 3, 4, 7, 9, 19, 20, 21, 23, 24)),
                                     (2, ACK, (0, 1, 2, 3, 4, 6, 7))):
            for offset in offsets:
                bad = change(frame, offset, frame[offset] ^ 1)
                self.rejected(self.at(step), bad)
                self.rejected(self.at(step), bad[:offset + 1])
        for bad in (SYN[:-1], SYN + b"\0", change(SYN, 3, 23), change(SYN, 24, 2)):
            with self.assertRaises(ValueError) as caught:
                make_syn_ack(bad)
            self.assertEqual(caught.exception.args, ())

    def test_no_cross_stage_input_recovery_or_post_ack_traffic(self):
        for step, (_, frame, _, _) in enumerate(STEPS):
            for bad in (b"", None, bytearray(frame), frame + b"\0", bytes(65536)):
                link = self.at(step)
                self.rejected(link, bad)
                self.rejected(link, frame)
            link = self.at(step)
            self.assertEqual(link.feed(frame[:-1]), b"")
            self.rejected(link, frame[-1:] + DETECT)
        link = self.at(3)
        for data in (ACK, DETECT, b"extra"):
            self.rejected(link, data)

    def test_no_output_or_exception_payload(self):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output), self.assertNoLogs(level="DEBUG"):
            self.rejected(self.at(3), b"synthetic marker")
            self.rejected(self.at(1), b"synthetic marker")
        self.assertEqual(output.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
