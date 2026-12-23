"""Memory-only tests for the local receiver summary. No socket is opened."""

import contextlib
import io
from pathlib import Path
import plistlib
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a14_receiver_info import read_receiver_info


class Peer:
    def __init__(self, *chunks, send_error=None):
        self.chunks = list(chunks)
        self.send_error = send_error
        self.sent = []
        self.received = 0

    def sendall(self, data):
        self.sent.append(data)
        if self.send_error:
            raise self.send_error

    def recv(self, limit):
        assert self.sent and 0 < limit <= 4096
        assert self.chunks, "unexpected receive or retry"
        chunk = self.chunks.pop(0)
        if isinstance(chunk, BaseException):
            raise chunk
        if len(chunk) > limit:
            self.chunks.insert(0, chunk[limit:])
        self.received += len(chunk[:limit])
        return chunk[:limit]


def reply(body, seq=b"CSeq: 0\r\n"):
    return (b"RTSP/1.0 200 OK\r\n" + seq +
            b"Content-Length: %d\r\n\r\n" % len(body) + body)


class ReceiverInfoTest(unittest.TestCase):
    def check(self, peer, state, status=200, cseq="match", **extra):
        console = io.StringIO()
        with contextlib.redirect_stdout(console), contextlib.redirect_stderr(console):
            observed = read_receiver_info(peer)
        self.assertEqual(console.getvalue(), "")
        self.assertEqual(peer.sent, [b"GET /info RTSP/1.0\r\nCSeq: 0\r\n\r\n"])
        self.assertEqual(observed, dict(info=state, info_status=status,
                                        info_cseq=cseq, **extra))

    def test_binary_fragmented_one_byte_and_whitelist(self):
        body = plistlib.dumps({
            "name": "discard this text",
            "displays": [{"widthPixels": 800, "heightPixels": 480,
                          "width": 1, "height": 2, "label": "discard"},
                         {"widthPixels": 1024, "heightPixels": 768}],
            "audioFormats": [{"type": 100}, {"type": 101}],
            "audioLatencies": [{"type": 100, "outputLatencyMicros": 33}],
            "unknown": b"discard this data",
        }, fmt=plistlib.FMT_BINARY)
        packet = reply(body, b"cSeQ:\t0 \r\nX-Extra: discard\r\n")
        self.check(Peer(*(bytes([b]) for b in packet)), "ok",
                   info_displays=2, info_width=800, info_height=480,
                   info_audio_formats=2, info_audio_latencies=1)

    def test_xml_missing_cseq_and_coalesced_body(self):
        body = plistlib.dumps({"displays": [{"width": 800.0, "height": 480}],
                               "audioFormats": []})
        self.check(Peer(reply(body, b"")), "ok", cseq="missing",
                   info_displays=1, info_width=800, info_height=480, info_audio_formats=0)

    def test_non_numeric_and_malformed_entries(self):
        body = plistlib.dumps({"displays": ["ignored", {"width": True, "height": 3},
                                          {"width": "100", "height": -9},
                                          {"width": 1.25, "height": 9}],
                               "audioFormats": [{}, "discard"], "audioLatencies": 3})
        self.check(Peer(reply(body)), "ok", info_displays=3, info_audio_formats=1)

    def test_mismatch_invalid_and_duplicate_cseq(self):
        for header, state in ((b"CSeq: 1\r\n", "mismatch"),
                              (b"CSeq: wrong\r\n", "invalid"),
                              (b"CSeq: 0\r\nCSeq: 0\r\n", "invalid")):
            with self.subTest(state=state):
                self.check(Peer(reply(plistlib.dumps({}), header)), "bad_cseq", cseq=state)

    def test_non_success_stops_without_a_body_read(self):
        for code, state, seq, expected in (
                (401, "denied", b"", "missing"),
                (403, "denied", b"CSeq: 0\r\n", "match"),
                (503, "other_status", b"CSeq: 2\r\n", "mismatch")):
            with self.subTest(code=code):
                header = b"RTSP/1.0 %d ignored\r\n" % code + seq + b"Content-Length: 4\r\n\r\n"
                self.check(Peer(header), state, code, expected)

    def test_bounded_header_and_lengths(self):
        peer = Peer(b"X" * 9000)
        self.check(peer, "header_too_large", None, "unknown")
        self.assertEqual(peer.received, 8192)
        start = b"RTSP/1.0 200 OK\r\nCSeq: 0\r\n"
        for fields, state in (
                (b"", "invalid_length"),
                (b"Content-Length: -1\r\n", "invalid_length"),
                (b"Content-Length: 1\r\ncontent-length: 1\r\n", "invalid_length"),
                (b"Content-Length: 4\r\nTransfer-Encoding: chunked\r\n", "invalid_length"),
                (b"Content-Length: 0\r\n", "no_body"),
                (b"Content-Length: 262145\r\n", "body_too_large"),
                (b"Content-Length: " + b"9" * 5000 + b"\r\n", "body_too_large")):
            with self.subTest(state=state):
                self.check(Peer(start + fields + b"\r\n"), state)

    def test_incomplete_invalid_and_large_body(self):
        self.check(Peer(b"RTSP/1.", b""), "no_header", None, "unknown")
        self.check(Peer(b"HTTP/1.1 200 OK\r\n\r\n"), "invalid_header", None, "unknown")
        self.check(Peer(reply(b"data")[:-1], b""), "truncated")
        for body in (b"bad plist", b"bplist00", plistlib.dumps(["ignore"])):
            self.check(Peer(reply(body)), "invalid_body")
        self.check(Peer(reply(plistlib.dumps({"ignored": b"x" * 20000}))), "ok")

    def test_transport_failures_retain_only_complete_header_metadata(self):
        self.check(Peer(send_error=TimeoutError()), "timeout_unknown", None, "unknown")
        self.check(Peer(b"RTSP/", TimeoutError()), "timeout_unknown", None, "unknown")
        self.check(Peer(reply(b"abc")[:-2], TimeoutError()), "timeout_unknown")
        self.check(Peer(ConnectionResetError("discard")), "transport_error", None, "unknown")


if __name__ == "__main__":
    unittest.main()
