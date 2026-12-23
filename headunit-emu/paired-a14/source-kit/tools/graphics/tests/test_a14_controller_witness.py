"""Synthetic isolated Ethernet frames. No socket or capture inputs."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a14_controller_witness import ControllerWitness


GET = b"GET /ctrl-int/1/connect HTTP/1.1\r\n"
OK = b"HTTP/1.1 200 OK\r\n"


def frame(payload=b"", *, back=False, port=41001, seq=100, ack=None, flags=0x18,
          ctrl=19701, options=0, frag=0, alias=11):
    eth = bytes(12) + b"\x08\x00"
    guest, peer = bytes((192, 0, 2, 1)), bytes((192, 0, 2, alias))
    src, dst = (peer, guest) if back else (guest, peer)
    ports = (ctrl, port) if back else (port, ctrl)
    words = 5 + options
    pad = bytes(options * 4)
    if ack is None:
        ack = (100 + len(GET) if back else 100) if flags & 0x10 else 0
    tcp = struct.pack("!HHIIBBHHH", *ports, seq & 0xffffffff, ack & 0xffffffff,
                      words << 4, flags, 0, 0, 0) + pad
    length = 20 + len(pad) + len(tcp) + len(payload)
    ip = struct.pack("!BBHHHBBH4s4s", 0x40 | words, 0, length, 1, frag, 64, 6, 0, src, dst) + pad
    return eth + ip + tcp + payload


class ControllerWitnessTests(unittest.TestCase):
    def setUp(self):
        self.w = ControllerWitness()
        self.w.arm()

    def check(self, get, status, ambiguous=0, armed=1):
        self.assertEqual(self.w.snapshot(), dict(witness_armed=armed, witness_get=get,
                                                 witness_status=status, witness_ambiguous=ambiguous))

    def test_pre_arm_and_single_boot(self):
        self.w = ControllerWitness()
        self.w.observe(frame(GET))
        self.w.observe(frame(OK, back=True))
        self.check(0, None, armed=0)
        self.w.arm()
        self.w.observe(frame(OK, back=True))
        self.check(0, None)
        self.w.observe(frame(GET, options=1, frag=0x4000))
        self.w.arm()
        self.check(1, None)
        self.w.observe(frame(OK, back=True, options=2))
        self.w.observe(frame(b"HTTP/1.1 500 Other\r\n", back=True))
        self.w.snapshot().clear()
        self.check(1, 200)

    def test_handshake_segments_retransmits_overlap_and_wrap(self):
        self.w.observe(frame(seq=0xfffffffc, flags=2))
        self.w.observe(frame(seq=0xfffffffc, flags=2))
        self.w.observe(frame(back=True, seq=19, ack=0xfffffffd, flags=0x12))
        self.w.observe(frame(seq=0xfffffffd, ack=20, flags=0x10))
        for start, end in ((0, 7), (0, 7), (4, 24), (24, len(GET) - 1)):
            self.w.observe(frame(GET[start:end], seq=0xfffffffd + start, ack=20))
        self.check(0, None)
        extra = b"ignored\r\n"
        self.w.observe(frame(GET[-1:] + extra, seq=0xfffffffd + len(GET) - 1, ack=20))
        self.w.observe(frame(GET, seq=0xfffffffd, ack=20))
        self.check(1, None)
        ack = 0xfffffffd + len(GET) + len(extra)
        for start, end in ((0, 5), (0, 5), (4, 14), (9, len(OK) - 1)):
            self.w.observe(frame(OK[start:end], back=True, seq=20 + start, ack=ack))
        self.check(1, None)
        self.w.observe(frame(OK[-1:], back=True, seq=20 + len(OK) - 1, ack=ack, flags=0x11))
        self.check(1, 200)

    def test_mid_flow_get_supplies_response_sequence(self):
        for ack in (0, 451, 0xfffffffe):
            with self.subTest(ack=ack):
                self.setUp()
                self.w.observe(frame(GET, ack=ack))
                self.w.observe(frame(OK[:7], back=True, seq=ack))
                self.check(1, None)
                self.w.observe(frame(OK[7:], back=True, seq=ack + 7))
                self.check(1, 200)

    def test_prior_boot_reply_on_reused_port_is_not_current_evidence(self):
        old = frame(OK, back=True)
        self.w.observe(frame(GET))
        self.w.observe(old)
        self.check(1, 200)
        for guest, peer in ((100, 101), (100, 99), (100, 0), (500, 100), (99, 100)):
            with self.subTest(guest=guest, peer=peer):
                self.setUp()
                self.w.observe(frame(GET, seq=guest, ack=peer))
                self.w.observe(old)
                self.check(1, None, 1)

    def test_syn_ack_or_partial_get_disagrees_with_get_ack(self):
        self.w.observe(frame(seq=99, flags=2))
        self.w.observe(frame(seq=99, ack=100, flags=0x12, back=True))
        self.w.observe(frame(GET, ack=101))
        self.check(0, None, 1)
        self.setUp()
        self.w.observe(frame(GET[:3]))
        self.w.observe(frame(GET[3:], seq=103, ack=101))
        self.check(0, None, 1)

    def test_rejected_handshake_is_terminal(self):
        for reverse in (frame(back=True, seq=99, ack=101, flags=0x12),
                        frame(back=True, seq=99, flags=0x02)):
            self.setUp()
            self.w.observe(frame(seq=99, flags=2))
            self.w.observe(reverse)
            self.w.observe(frame(GET))
            self.w.observe(frame(OK, back=True))
            self.check(0, None, 1)

    def test_segmented_headers_and_fin_count_without_storage(self):
        self.w.observe(frame(seq=99, flags=2))
        # Missing SYN-ACK. The request and reply remain independently anchored.
        self.w.observe(frame(GET))
        header = b"X-Test: unused\r\n\r\n"
        end = 100 + len(GET)
        self.w.observe(frame(header, seq=end))
        self.w.observe(frame(seq=end + len(header), flags=0x11))
        self.assertEqual(self.w._request.prefix, GET)
        self.w.observe(frame(b"HTTP/1.1 204 \r\n", back=True, ack=end + len(header) + 1))
        self.check(1, 204)

    def test_reply_ack_checked_on_every_segment(self):
        self.w.observe(frame(GET))
        self.w.observe(frame(OK[:7], back=True))
        self.w.observe(frame(OK[7:], back=True, seq=107, ack=101 + len(GET)))
        self.check(1, None, 1)

    def test_mid_flow_unanchored_reply_or_missing_ack(self):
        self.w.observe(frame(OK, back=True))
        self.check(0, None)
        self.w.observe(frame(GET, flags=0x08))
        self.check(0, None, 1)
        for answer in (frame(OK, back=True, flags=0x08),
                       frame(OK, back=True, flags=0x12, seq=99),
                       frame(b"HTTP/1.1 200\r\n", back=True)):
            self.setUp()
            self.w.observe(frame(GET))
            self.w.observe(answer)
            self.check(1, None, 1)

    def test_flow_isolation(self):
        for other in (frame(GET, alias=2), frame(GET, ctrl=19703), frame(GET, port=0)):
            self.w.observe(other)
        self.check(0, None)
        self.w.observe(frame(GET.replace(b"1.1", b"1.0")))
        for other in (frame(OK, back=True, alias=2), frame(OK, back=True, port=41002),
                      frame(OK, back=True, ctrl=19703)):
            self.w.observe(other)
        self.check(1, None)
        self.w.observe(frame(b"HTTP/1.0 403 Declined\r\n\r\n", back=True))
        self.check(1, 403)

    def test_uncertain_streams_are_terminal(self):
        for prefix, tail, get in (
            (frame(GET[:5]), frame(GET[6:], seq=106), 0),
            (frame(GET[:5]), frame(b"X" + GET[5:], seq=104), 0),
            (frame(GET[:5]), frame(OK, back=True), 0),
            (frame(GET[:5]), frame(seq=111, flags=2), 0),
            (frame(GET), frame(flags=4), 1),
            (frame(GET), frame(OK[:-1], back=True, flags=0x11), 1),
            (frame(GET), frame(b"HTTP/1.1 200" + b"x" * 120, back=True), 1),
            (frame(GET), frame(b"HTTP/1.1 20X OK\r\n", back=True), 1),
            (frame(GET), frame(b"RTSP/1.0 200 OK\r\n", back=True), 1),
            (frame(GET), frame(b"HTTP/1.1 200 OK\n", back=True), 1),
        ):
            with self.subTest(case=(len(prefix), len(tail))):
                self.setUp()
                for item in (prefix, tail, frame(GET), frame(OK, back=True)):
                    self.w.observe(item)
                self.check(get, None, 1)

    def test_response_gap_or_conflict(self):
        for tail in (frame(OK[9:], seq=109, back=True), frame(b"X" + OK[8:], seq=107, back=True)):
            self.setUp()
            self.w.observe(frame(GET))
            self.w.observe(frame(OK[:8], back=True))
            self.w.observe(tail)
            self.check(1, None, 1)

    def test_request_requires_exact_first_line_and_pair(self):
        for wrong in (GET.replace(b"GET", b"PUT"), GET.replace(b"connect", b"other"),
                      GET.replace(b"1.1", b"1.2"), b"X\r\n" + GET):
            self.setUp()
            self.w.observe(frame(wrong))
            self.w.observe(frame(OK, back=True))
            self.check(0, None, 1)

    def test_reject_incomplete_malformed_and_fragmented_frames(self):
        full = frame(GET)
        for n in range(len(full)):
            self.w.observe(full[:n])
        for pos, value in ((12, 0), (14, 0x65), (14, 0x41), (23, 17), (46, 0x10), (46, 0xf0)):
            bad = bytearray(full)
            bad[pos] = value
            self.w.observe(bad)
        for frag in (1, 0x2000, 0x8000):
            self.w.observe(frame(GET, frag=frag))
        self.w.observe(frame() + GET)  # ethernet padding
        self.check(0, None)

    def test_no_headers_or_body_retained(self):
        extra = b"X-Synthetic: unused\r\n\r\n" + b"x" * 4096
        self.w.observe(frame(GET + extra))
        self.assertEqual(self.w._request.prefix, GET)
        self.w.observe(frame(OK + extra, back=True, ack=100 + len(GET) + len(extra)))
        self.check(1, 200)
        self.assertIsNone(self.w._request)
        self.assertIsNone(self.w._response)
        self.assertIsNone(self.w._port)


if __name__ == "__main__":
    unittest.main()
