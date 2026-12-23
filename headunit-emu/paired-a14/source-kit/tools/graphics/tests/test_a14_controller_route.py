"""End-to-end controller exchanges on the approved owner fixture."""
from contextlib import redirect_stdout
from dataclasses import replace
from io import BytesIO, StringIO
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_a14_projection_owner import OwnerFixture
import a14_controller_route
import a14_controller_exchange


class ControlSocket:
    def __init__(self, incoming):
        self.data = BytesIO(incoming)
        self.sent = bytearray()
        self.local = ("127.0.0.1", 45501)
        self.remote = ("127.0.0.1", 45502)
        self.closed = 0
        self.dialed = []

    def bind(self, source):
        self.local = source[0], 45503

    def connect(self, dest):
        self.remote = dest
        self.dialed.append(dest)

    def getsockname(self):
        return self.local

    def getpeername(self):
        return self.remote

    def recv(self, size):
        return self.data.read(size)

    def sendall(self, data):
        self.sent.extend(data)

    def settimeout(self, value):
        if not 0 < value <= 90:
            raise AssertionError("invalid timeout")

    def shutdown(self, _):
        pass

    def close(self):
        self.closed += 1


class RouteTests(OwnerFixture):
    def test_discovery_reuses_one_selection_only_for_the_same_lease(self):
        owner = self.owner()
        calls = []
        def browse(binding, ap, end, *, check_current):
            calls.append((binding, ap, end))
            check_current()
            return self.selected
        use, until = a14_controller_route.discover(
            owner, 185, select=browse, route_index=lambda _: 17, clock=lambda: self.now)
        self.assertEqual(until, self.selected.record.expires_at)
        self.assertIs(use(self.binding, self, until), self.selected)
        with self.assertRaises(RuntimeError):
            use(self.binding, self, until + 1)
        with self.assertRaises(RuntimeError):
            use(replace(self.binding, token=99), self, until)
        with self.assertRaises(RuntimeError):
            use(self.binding, object(), until)
        self.approved = False
        with self.assertRaises(RuntimeError):
            use(self.binding, self, until)
        self.assertEqual(calls, [(self.binding, self, 185)])

    def test_expiry_during_host_route_check_prevents_transfer(self):
        def route(_ip):
            self.now = self.selected.record.expires_at
            return 17
        with self.assertRaises(TimeoutError):
            a14_controller_route.discover(self.owner(), 185,
                select=lambda *a, **kw: self.selected, route_index=route, clock=lambda: self.now)

    def test_invalid_destination_is_rejected_before_dial(self):
        owner = self.owner()
        for change in (dict(ipv4=a14_controller_route.HOST), dict(port=0), dict(port=True),
                       dict(expires_at=float("nan"))):
            entry = replace(self.selected, record=replace(self.selected.record, **change))
            with self.assertRaises(ValueError):
                a14_controller_route.discover(owner, 180,
                    select=lambda *a, **kw: entry, route_index=lambda _: 17, clock=lambda: self.now)

    def exchange(self, *, status=200, on_timing=None, on_send=None, after_timing_route=17,
                 on_browse=None, clock_start=None, writer=None):
        self.control_owner = self.owner()
        self.control_receiver = self.receiver(self.control_owner)
        self.query = b"GET /ctrl-int/1/connect HTTP/1.1\r\nHost: fixture.local\r\n\r\n"
        self.reply = f"HTTP/1.1 {status} Reply\r\nContent-Length: 2\r\n\r\nOK".encode()
        self.guest, self.phone = ControlSocket(self.query), ControlSocket(self.reply)
        self.frames, self.flow = [], []
        rec = replace(self.selected.record, txt_items=(b"id=02:00:00:00:00:11",))
        self.selected = replace(self.selected, record=rec)

        def select(*_):
            if on_browse:
                on_browse()
            return self.selected

        def ready(selected):
            self.assertIs(selected, self.control_receiver.observer.selected)
            self.flow.append("clock")
            if on_timing:
                on_timing()
            return (self.binding.ap_ipv4, 6020)

        def emit(frame, *, deadline, check):
            self.assertEqual(deadline, 130.0)
            check()
            self.flow.append("frame")
            self.frames.append(frame)
            if on_send:
                on_send()

        def check_ap(interface, address):
            self.assertEqual((interface, address), (17, self.binding.ap_ipv4))

        publication = SimpleNamespace(ap=self, binding=self.binding, current=lambda: None)
        clock = lambda: self.now
        with patch.object(a14_controller_exchange, "time", SimpleNamespace(monotonic=clock)):
            return a14_controller_route.run(
                self.control_owner, self.control_receiver, publication, self.guest,
                writer or emit, clock_start or ready, deadline=190, select=select,
                stream_factory=lambda *_: self.phone,
                check_ap=check_ap, route_index=lambda _: after_timing_route, clock=clock,
                observed=lambda event, status: self.flow.append(event))

    def test_actual_controller_route_preserves_payload_and_retires_only_control(self):
        self.assertEqual(self.exchange(), 200)
        self.assertEqual(self.flow, ["clock", "frame", "request", "header"])
        self.assertEqual(len(self.frames), 1)
        self.assertEqual(self.phone.local[0], self.binding.ap_ipv4)
        self.assertEqual(self.phone.dialed, [(self.peer[0], self.selected.record.port)])
        self.assertEqual((self.guest.sent, self.phone.sent), (self.reply, self.query))
        self.assertEqual((self.guest.closed, self.phone.closed), (1, 1))
        self.assertIn("controller_closed", self.events)
        self.control_owner.require_current()
        self.control_receiver._screen_traffic(self.peer, None)
        self.assertTrue(self.control_owner.close())
        self.assertEqual((self.guest.closed, self.phone.closed), (1, 1))

    def test_no_dial_after_revocation_or_route_change(self):
        with self.assertRaises(RuntimeError):
            self.exchange(on_timing=lambda: setattr(self, "approved", False))
        self.assertFalse(self.phone.dialed or self.frames)
        self.approved = True
        with redirect_stdout(StringIO()), self.assertRaises(RuntimeError):
            self.exchange(after_timing_route=18)
        self.assertFalse(self.phone.dialed or self.frames)

    def test_expiry_during_inlet_write_produces_no_control_get(self):
        with self.assertRaises(TimeoutError):
            self.exchange(on_send=lambda: setattr(self, "now", 180))
        self.assertEqual(len(self.frames), 1)
        self.assertFalse(self.phone.sent)
        self.assertTrue(self.control_owner.stopped.is_set())

    def test_slow_handoff_expires_before_lease_or_ttl(self):
        with self.assertRaises(TimeoutError):
            self.exchange(on_send=lambda: setattr(self, "now", 131.0))
        self.assertEqual(self.flow, ["clock", "frame"])
        self.assertFalse(self.phone.sent)
        self.assertTrue(self.control_owner.stopped.is_set())

    def test_no_selection_or_clock_for_bad_endpoint(self):
        original = self.selected
        for fields in (dict(port=0), dict(port=True), dict(port=65536),
                       dict(ipv4="192.0.2.1"), dict(ipv4="192.0.2.2"),
                       dict(expires_at=float("nan"))):
            self.selected = replace(original, record=replace(original.record, **fields))
            with self.subTest(fields=fields), self.assertRaises(RuntimeError):
                self.exchange()
            self.assertFalse(self.flow or self.phone.dialed)
            self.assertIsNone(self.control_receiver.observer._selected)

    def test_late_browse_does_not_bind_receiver(self):
        def expire():
            self.now = self.selected.record.expires_at
        with redirect_stdout(StringIO()), self.assertRaises(RuntimeError):
            self.exchange(on_browse=expire)
        self.assertFalse(self.flow or self.phone.dialed)
        self.assertIsNone(self.control_receiver.observer._selected)

    def test_close_failure_after_success_retires_both_streams_and_media(self):
        def fail_close():
            self.phone.closed += 1
            raise OSError("sensitive test details")

        with self.assertRaisesRegex(RuntimeError, "^controller cleanup incomplete$"):
            self.exchange(on_send=lambda: setattr(self.phone, "close", fail_close))
        self.assertEqual(self.guest.sent, self.reply)
        self.assertTrue(self.control_owner.stopped.is_set())
        self.assertTrue(self.control_owner.close())
        self.assertEqual((self.phone.closed, self.guest.closed), (1, 1))
        self.assertNotIn("controller_closed", self.events)

    def test_unscheduled_clock_or_writer_never_sends_get(self):
        async def unused(*args, **kwargs):
            self.fail("async callback should never run")
        for starter in (unused, lambda s: None, lambda s: ("127.0.0.1", 6020),
                        lambda s: (self.binding.ap_ipv4, 6030)):
            with self.assertRaises(RuntimeError):
                self.exchange(clock_start=starter)
            self.assertFalse(self.phone.dialed or self.frames)
        with self.assertRaises(RuntimeError):
            self.exchange(writer=unused)
        self.assertFalse(self.phone.sent)
        self.assertTrue(self.control_owner.stopped.is_set())

    def test_controller_failure_reaches_guest_and_stops_media(self):
        self.assertEqual(self.exchange(status=503), 503)
        self.assertEqual(self.guest.sent, self.reply)
        self.assertTrue(self.control_owner.stopped.is_set())
        with self.assertRaises(RuntimeError):
            self.control_receiver._screen_traffic(self.peer, None)


if __name__ == "__main__":
    unittest.main()
