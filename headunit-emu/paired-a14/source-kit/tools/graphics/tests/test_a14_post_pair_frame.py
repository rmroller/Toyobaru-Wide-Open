"""Synthetic status files and generated RGB fixtures only. No live run paths."""

import binascii
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/graphics"))
try:
    import a14_post_pair_frame as frame
finally:
    sys.path.pop(0)


def events(*labels):
    return b"".join(b"GR86_BENCH " + name.encode("ascii") + b"=1\n" for name in labels)


FIRST = events("hfp_registered", "controller_ready", "host_ready", "guest_discoverable",
               "guest_found", "connected", "comparison_requested")
ACCEPTED = FIRST + events("comparison_accepted", "authenticated", "encrypted")
SDP = ("sdp_open", "sdp_close", "sdp_browse", "sdp_handsfree", "sdp_gateway",
       "sdp_audio", "sdp_pnp", "sdp_serial", "sdp_iap_phone", "sdp_other", "sdp_attributes",
       "sdp_continue", "sdp_records", "sdp_empty", "sdp_attributes_sent",
       "sdp_error", "sdp_unclassified", "sdp_data", "sdp_search", "sdp_search_attributes",
       "sdp_config_sent", "sdp_config_ok", "sdp_config_match", "sdp_peer_match", "sdp_peer_ok",
       "hf_sdp_query", "hf_sdp_found", "hf_mux_open", "hf_dlc_attached", "hf_closed")
LINES = [b"\n \r" + bytes([y % 256, 32, 255]) * 799 for y in range(480)]
PIXELS = b"".join(LINES)
SCANLINES = b"".join(b"\0" + row for row in LINES)
P6 = b"P6\n800 480\n255\n" + PIXELS


def png(width=800, data=SCANLINES):
    def chunk(tag, body):
        return len(body).to_bytes(4, "big") + tag + body + binascii.crc32(tag + body).to_bytes(4, "big")
    compressed = zlib.compress(data)
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", width, 480, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", compressed[:10]) + chunk(b"IDAT", compressed[10:]) +
            chunk(b"IEND", b""))


PNG = png()


class Stop(threading.Event):
    def __init__(self, steps):
        super().__init__()
        self.steps = iter(steps)

    def wait(self, timeout=None):
        step = next(self.steps, None)
        if step is None:
            self.set()
        else:
            step()
        return self.is_set()


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "tmp"))).resolve()
        self.enterContext(patch.object(frame, "RUNS", root))
        self.run = root / "qnx-linux-vmvga.testing1"
        self.run.mkdir()
        self.log = self.run / "bench-host.log"
        self.log.write_bytes(ACCEPTED)
        self.ready = self.run / "post-pair.ready"
        self.pending = self.run / "post-pair.pending"
        self.output = self.run / "post-pair-a.png"
        self.calls = 0
        self.result = True
        self.formats = []
        self.outputs = {"png": PNG, "ppm": P6}
        self.during = lambda: None

    def command(self, op, **kwargs):
        self.assertEqual(op, "screendump")
        fmt = kwargs["format"]
        self.assertEqual(kwargs, {"filename": str(self.pending), "format": fmt})
        self.formats.append(fmt)
        self.calls += 1
        self.pending.write_bytes(self.outputs[fmt])
        self.during()
        return False if not self.outputs[fmt] else self.result

    def request(self, slot="a", stale=False):
        path = self.run / f"post-pair-{slot}.request"
        path.touch()
        stamp = self.ready.stat().st_mtime_ns + (-1 if stale else 1) * 10**9
        os.utime(path, ns=(stamp, stamp))

    def serve(self, *steps):
        self.stopping = Stop(steps)
        frame.serve(self, self.run)
        self.assertFalse(self.ready.exists())
        self.assertFalse(self.pending.exists())

    def test_only_fresh_requests_after_success_and_normal_disconnect(self):
        self.log.write_bytes(FIRST)
        def confirm():
            self.assertFalse(self.ready.exists())
            self.log.write_bytes(ACCEPTED + events(
                "guest_disconnect_request", "disconnected", "listening", "guest_page",
                "followup_connected", "followup_authenticated", "followup_encrypted",
                "guest_sdp", "guest_rfcomm", *SDP, "followup_disconnected"))
        self.serve(confirm, self.request, lambda: None, lambda: self.request("b"))
        self.assertEqual(self.formats, ["png", "png"])
        self.assertTrue(self.output.read_bytes() == PNG)
        self.assertTrue((self.run / "post-pair-b.png").read_bytes() == PNG)

    def test_p6_retry_is_lossless_including_leading_whitespace_pixels(self):
        self.outputs["png"] = b""
        self.serve(self.request)
        self.assertEqual(self.formats, ["png", "ppm"])
        result = self.output.read_bytes()
        self.assertEqual(result[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">IIBB", result, 16), (800, 480, 8, 2))
        self.assertEqual(result[37:41], b"IDAT")
        count = int.from_bytes(result[33:37], "big")
        self.assertTrue(zlib.decompress(result[41:41 + count]) == SCANLINES)
        self.assertFalse(list(self.run.glob("*.ppm")))

    def test_p6_from_successful_command_needs_no_second_snapshot(self):
        self.outputs["png"] = P6
        self.serve(self.request)
        self.assertEqual(self.formats, ["png"])
        self.assertTrue(self.output.read_bytes().startswith(PNG[:8]))

    def test_malformed_images_never_publish_or_trigger_retry(self):
        for invalid in (PNG[:-1], PNG[:-1] + b"X", png(width=801), png(data=b"short"),
                        P6[:-1], P6.replace(b"800 480", b"400 960", 1), P6 + b"X"):
            self.outputs["png"] = invalid
            self.serve(self.request)
            self.assertFalse(self.output.exists())
            (self.run / "post-pair-a.request").unlink()
        self.assertNotIn("ppm", self.formats)

    def test_no_retry_during_reconfirmation(self):
        self.outputs["png"] = b""
        self.during = lambda: self.log.write_bytes(ACCEPTED + events("comparison_requested"))
        self.serve(self.request)
        self.assertEqual(self.formats, ["png"])
        self.assertFalse(self.output.exists())

    def test_exact_sdp_events_are_post_approval_only(self):
        for label in SDP:
            self.log.write_bytes(events(label) + ACCEPTED)
            self.serve(lambda: self.fail("premature discovery event accepted"))
        self.log.write_bytes(ACCEPTED + events("sdp_unknown"))
        self.serve(lambda: self.fail("unlisted discovery event accepted"))
        self.assertEqual(self.calls, 0)

    def test_no_periodic_capture(self):
        self.serve(lambda: None, lambda: None)
        self.assertEqual(self.calls, 0)

    def test_local_iap_stages_only_after_manual_approval(self):
        self.log.write_bytes(events("iap_registered", "iap_rfcomm") + ACCEPTED)
        self.serve()
        self.assertEqual(self.calls, 0)
        self.log.write_bytes(events("iap_registered") + ACCEPTED + events(
            "iap_rfcomm", "iap_detect", "iap_syn", "iap_link_ack", "iap_detached"))
        self.serve(self.request)
        self.assertTrue(self.output.exists())

    def test_repeated_service_discovery_still_checks_the_complete_event_history(self):
        pages = events("sdp_data", "sdp_search_attributes", "sdp_records",
                       "sdp_continue", "sdp_attributes_sent") * 40
        self.assertGreater(len(pages), 4096)
        self.log.write_bytes(ACCEPTED + pages + events("comparison_requested"))
        self.serve()
        self.assertEqual(self.calls, 0)
        self.log.write_bytes(ACCEPTED + pages)
        self.serve(self.request)
        self.assertTrue(self.output.exists())

    def test_pending_malformed_duplicate_error_and_wrong_order(self):
        for data in (FIRST, ACCEPTED[:-1], ACCEPTED.replace(b"=1", b"=2"),
                     ACCEPTED + events("comparison_requested"), ACCEPTED + events("callback_error"),
                     FIRST + events("comparison_accepted", "encrypted", "authenticated"),
                     FIRST + events("disconnected", "comparison_accepted", "authenticated", "encrypted"),
                     ACCEPTED.replace(b"comparison_accepted", b"comparison_declined"),
                     ACCEPTED + events("authenticated"), ACCEPTED + b"X" * 4096):
            self.log.write_bytes(data)
            self.serve(lambda: self.fail("unexpected readiness") if self.ready.exists() else None)
            self.assertEqual(self.calls, 0)

    def test_stale_and_nonempty_markers(self):
        request = self.run / "post-pair-a.request"
        request.touch()
        self.serve()
        request.unlink()
        self.serve(lambda: self.request(stale=True))
        request.unlink()
        self.serve(lambda: request.write_bytes(b"invalid"))
        self.assertEqual(self.calls, 0)

    def test_no_capture_on_replaced_log_or_repeat_request_during_wait(self):
        def replace():
            self.request()
            self.log.rename(self.run / "old")
            self.log.write_bytes(ACCEPTED)
        self.serve(replace)
        self.assertEqual(self.calls, 0)

    def test_reject_redirected_inputs_and_protect_existing_output(self):
        alias = self.run / "other"
        os.link(self.log, alias)
        self.serve(lambda: self.fail("hard link accepted"))
        alias.unlink()
        def redirected():
            self.request()
            os.link(self.run / "post-pair-a.request", alias)
        self.serve(redirected)
        (self.run / "post-pair-a.request").unlink()
        self.output.write_bytes(b"unchanged")
        self.serve()
        self.assertEqual(self.output.read_bytes(), b"unchanged")
        self.assertEqual(self.calls, 0)

    def test_no_publication_after_reconfirmation_or_command_failure(self):
        self.during = lambda: self.log.write_bytes(ACCEPTED + events("comparison_requested"))
        self.serve(self.request)
        self.assertFalse(self.output.exists())
        (self.run / "post-pair-a.request").unlink()
        self.log.write_bytes(ACCEPTED)
        self.during = lambda: None
        self.result = False
        self.serve(self.request)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.calls, 2)


if __name__ == "__main__":
    unittest.main()
