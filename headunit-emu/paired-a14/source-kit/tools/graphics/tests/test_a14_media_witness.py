"""Synthetic Ethernet headers and counts only."""
from pathlib import Path
import struct
import sys
import unittest
import weakref

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a14_media_witness import MediaWitness


def frame(port=6030, *, outgoing=False, peer=42000, flags=0x18, size=0,
          ip_words=5, tcp_words=5, fragment=0, padding=0):
    guest = bytes((192, 0, 2, 1))
    host = bytes((192, 0, 2, 2))
    addresses = guest + host if outgoing else host + guest
    ports = (port, peer) if outgoing else (peer, port)
    result = bytearray(14 + (ip_words + tcp_words) * 4 + size + padding)
    result[12:14] = b"\x08\x00"
    result[14] = 0x40 | ip_words
    struct.pack_into("!HHH", result, 16, len(result) - padding - 14, 0, fragment)
    result[22:24] = bytes((64, 6))
    result[26:34] = addresses
    tcp = 14 + ip_words * 4
    struct.pack_into("!HH", result, tcp, *ports)
    result[tcp + 12:tcp + 14] = bytes((tcp_words << 4, flags))
    return result


class MediaWitnessTests(unittest.TestCase):
    def setUp(self):
        self.w = MediaWitness()

    def test_fixed_fields_for_both_directions_and_all_services(self):
        expected = {}
        for port, role in ((7000, "rtsp"), (5001, "event"), (6030, "screen")):
            for outgoing, direction in ((False, "in"), (True, "out")):
                prefix = f"media_{role}_{direction}_"
                for flags in (2, 0x12, 0x14, 0x10):
                    self.w.observe(bytes(frame(port, outgoing=outgoing, flags=flags)))
                size = port % 100 + 1 + int(outgoing)
                self.w.observe(frame(port, outgoing=outgoing, size=size))
                expected.update({prefix + field: 1 for field in
                                 ("syn", "synack", "rst", "payload_frames")})
                expected[prefix + "payload_bytes"] = size
        self.assertEqual(self.w.snapshot(), expected)
        self.assertTrue(all(type(value) is int for value in self.w.snapshot().values()))
        self.w.snapshot().clear()
        self.assertEqual(self.w.snapshot(), expected)
        self.assertTrue(all(n == 0 for n in MediaWitness().snapshot().values()))

    def test_counts_mirrored_lengths_without_deduplication_or_padding(self):
        data = frame(size=121, ip_words=7, tcp_words=9, fragment=0x4000, padding=9)
        self.w.observe(data)
        self.w.observe(data)
        self.w.observe(frame(flags=0x11, size=2))
        self.w.observe(frame(flags=0x10, padding=6))
        self.w.observe(frame(flags=0x12, outgoing=True, ip_words=15, tcp_words=15))
        self.w.observe(frame(5001, outgoing=True, flags=4))
        self.w.observe(frame(7000, flags=0xc2))
        self.assertEqual({k: n for k, n in self.w.snapshot().items() if n}, {
            "media_screen_in_payload_frames": 3, "media_screen_in_payload_bytes": 244,
            "media_screen_out_synack": 1, "media_event_out_rst": 1, "media_rtsp_in_syn": 1})

    def test_maximum_mirror_frame_is_released_after_counting(self):
        class Packet(bytearray):
            pass

        packet = Packet(frame(size=65536 - 54))
        ref = weakref.ref(packet)
        self.w.observe(packet)
        del packet
        self.assertIsNone(ref())
        self.assertEqual(self.w.snapshot()["media_screen_in_payload_bytes"], 65536 - 54)

    def test_only_virtual_host_pair_untagged_ipv4_and_guest_ports(self):
        for outgoing in (False, True):
            self.w.observe(frame(42000, outgoing=outgoing, peer=6030, size=8))
            self.w.observe(frame(19701, outgoing=outgoing, size=8))
            self.w.observe(frame(outgoing=outgoing, peer=0, size=8))
            for offset, value in ((12, 0x81), (13, 6), (14, 0x65), (23, 17), (29, 11), (33, 11)):
                bad = frame(outgoing=outgoing, size=8)
                bad[offset] = value
                self.w.observe(bad)
        self.assertFalse(any(self.w.snapshot().values()))

    def test_rejects_incomplete_fragmented_or_malformed_frames(self):
        good = frame(flags=2, size=23, ip_words=6, tcp_words=7)
        for end in range(len(good)):
            self.w.observe(good[:end])
        for invalid in (None, "text", good + bytes(65537 - len(good))):
            self.w.observe(invalid)
        for fragment in (1, 0x2000, 0x4001, 0x8000):
            self.w.observe(frame(flags=2, fragment=fragment))
        for flags in (3, 5, 6, 0x16):
            self.w.observe(frame(flags=flags, size=3))
        for offset, value in ((14, 0x44), (14, 0x4f), (46, 0x40), (46, 0xf0)):
            bad = frame(flags=2)
            bad[offset] = value
            self.w.observe(bad)
        for length in (0, 39, 41, 65535):
            bad = frame(flags=2)
            struct.pack_into("!H", bad, 16, length)
            self.w.observe(bad)
        self.assertFalse(any(self.w.snapshot().values()))


if __name__ == "__main__":
    unittest.main()
