"""One A14 controller transaction over finite, in-memory byte streams."""

from collections import deque
import socket
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_controller_exchange as controller


GET = (b"GET /ctrl-int/1/connect HTTP/1.1\r\nHost: controller.test\r\n"
       b"X-Example:  first  \r\nx-example:\tsecond\r\nContent-Length: 0\r\n\r\n")
OK = b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\n"
CLOSE = b"HTTP/1.0 503 Busy\r\nConnection: close\r\n\r\n"
CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"


class Stream:
    """Every read must be scripted, including EOF. No blocking or workers."""

    def __init__(self, *reads):
        self.reads = deque(reads)
        self.sent = bytearray()
        self.timeouts = []
        self.ended = False

    def settimeout(self, seconds):
        if not 0 < seconds <= 3:
            raise AssertionError("unbounded stream operation")
        self.timeouts.append(seconds)

    def recv(self, size):
        if not self.reads:
            raise AssertionError("unexpected read after the transaction")
        part = self.reads.popleft()
        if isinstance(part, Exception):
            raise part
        if len(part) > size:
            self.reads.appendleft(part[size:])
        return part[:size]

    def sendall(self, data):
        self.sent.extend(data)

    def shutdown(self, how):
        if how != socket.SHUT_WR:
            raise AssertionError("unexpected full socket shutdown")
        self.ended = True


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        self.now = 10
        clock = patch.object(controller, "time", SimpleNamespace(monotonic=lambda: self.now))
        clock.start()
        self.addCleanup(clock.stop)
        self.events = []

    def exchange(self, guest, peer, guard=lambda: None):
        def observe(stage, code):
            self.events.append((stage, code))

        return controller.exchange(guest, peer, guard, deadline=13, observed=observe)

    def test_split_get_and_response_preserve_all_wire_bytes(self):
        for status, fragments in (
            (200, (OK[:12], OK[12:-1], OK[-1:] + b"ab", b"c\x00d")),
            (403, (b"HTTP/1.1 403 Denied\r\nContent-Length: 0\r\n\r\n",)),
            (200, (CHUNKED, b"3\r", b"\nabc\r\n2\r\nde\r\n0\r\n", b"X-End: yes\r\n\r\n")),
            (503, (CLOSE, b"not ", b"ready", b"")),
        ):
            with self.subTest(status=status, parts=len(fragments)):
                self.events.clear()
                guest = Stream(GET[:8], GET[8:-2], GET[-2:])
                peer = Stream(*fragments)
                self.assertEqual(self.exchange(guest, peer), status)
                self.assertEqual(peer.sent, GET)
                self.assertEqual(guest.sent, b"".join(fragments))
                self.assertEqual(guest.ended, fragments[0] == CLOSE)
                self.assertFalse(peer.reads)
                self.assertEqual(self.events, [("request", None), ("header", status)])

    def test_header_alone_cannot_establish_completion(self):
        for head, prefix, last, error in (
            (OK, b"ab", b"", controller.ControllerProtocolError),
            (CHUNKED, b"2\r\nab\r\n", b"", controller.ControllerProtocolError),
            (OK, b"ab", TimeoutError(), TimeoutError),
            (CLOSE, b"pending", TimeoutError(), TimeoutError),
        ):
            with self.subTest(header=head, error=error):
                self.events.clear()
                guest, peer = Stream(GET), Stream(head, prefix, last)
                with self.assertRaises(error):
                    self.exchange(guest, peer)
                self.assertEqual(self.events, [("request", None), ("header", int(head[9:12]))])
                self.assertEqual(guest.sent, head + prefix)

    def test_no_response_never_creates_a_status(self):
        for last, error in ((b"", controller.ControllerProtocolError), (TimeoutError(), TimeoutError)):
            self.events.clear()
            request = GET.replace(b"HTTP/1.1", b"HTTP/1.0")
            guest, peer = Stream(request), Stream(last)
            with self.assertRaises(error):
                self.exchange(guest, peer)
            self.assertEqual(peer.sent, request)
            self.assertFalse(guest.sent)
            self.assertEqual(self.events, [("request", None)])

    def test_unrelated_or_incomplete_request_never_reaches_controller(self):
        for request in (GET.replace(b"/connect", b"/other"), GET.replace(b"GET", b"POST"),
                        GET.replace(b"Length: 0", b"Length: 1"), GET + GET, GET[:-1],
                        GET[:-2] + b"Transfer-Encoding: chunked\r\n\r\n"):
            with self.subTest(length=len(request)):
                guest, peer = Stream(request, b""), Stream()
                with self.assertRaises(controller.ControllerProtocolError):
                    self.exchange(guest, peer)
                self.assertFalse(peer.sent or guest.sent or self.events)

    def test_owner_lost_during_read_stops_forwarding(self):
        for on_reply in (False, True):
            self.events.clear()
            guest, peer = Stream(GET), Stream(OK + b"hello")

            def guard():
                if not (peer if on_reply else guest).reads:
                    raise RuntimeError("owner changed")

            with self.assertRaisesRegex(RuntimeError, "owner changed"):
                self.exchange(guest, peer, guard)
            self.assertEqual(peer.sent, GET if on_reply else b"")
            self.assertFalse(guest.sent)
            self.assertEqual(self.events, [("request", None)] if on_reply else [])

    def test_deadline_is_shared_across_fragments(self):
        guest, peer = Stream(GET), Stream(OK, b"hello")

        def advance():
            self.now += 0.625

        with self.assertRaises(TimeoutError):
            self.exchange(guest, peer, advance)
        self.assertEqual(guest.sent, OK)
        self.assertEqual(list(peer.reads), [b"hello"])
        self.assertLess(guest.timeouts[-1], guest.timeouts[0])


if __name__ == "__main__":
    unittest.main()
