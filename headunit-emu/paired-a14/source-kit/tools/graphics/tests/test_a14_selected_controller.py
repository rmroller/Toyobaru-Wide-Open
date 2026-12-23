"""Synthetic ownership and stream tests. No guest, listener or network."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import BytesIO, StringIO
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_controller_exchange as wire
from a14_selected_controller import SelectedController
from controller_answer import ControllerRecord, OwnerBinding
from controller_handoff import OwnerLease
from inspect_mdns import records
from selected_ap_controller import SelectedApController


GET = b"GET /ctrl-int/1/connect HTTP/1.1\r\nHost: fixture.local\r\n\r\n"
REPLY = b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\n\r\n"


class Stream:
    def __init__(self, incoming):
        self.data = BytesIO(incoming)
        self.sent = bytearray()
        self.after_read = lambda: None
        self.timeouts = []

    def getsockname(self):
        return self.local

    def getpeername(self):
        return self.remote

    def recv(self, n):
        part = self.data.read(n)
        self.after_read()
        return part

    def sendall(self, part):
        self.sent.extend(part)

    def settimeout(self, seconds):
        self.timeouts.append(seconds)


class SelectedControllerTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.clock = lambda: self.now
        patcher = patch.object(wire, "time", SimpleNamespace(monotonic=self.clock))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.owner = OwnerBinding(600013, 41, 17, 8, "198.51.100.1", 4,
                                  "192.0.2.1", "192.0.2.2", "02:00:00:00:00:11")
        self.lease = OwnerLease(self.owner, 90.0, 190.0)
        self.record = ControllerRecord(
            "Fixture._carplay-ctrl._tcp.local", "fixture.local", 49152, 0, 0,
            (b"id=02:00:00:00:00:11",), self.owner.selected_bluetooth,
            "198.51.100.36", 17, 8, 180.0)
        self.selected = SelectedApController(self.record, self.owner.token, 8, 17, 95.0)
        self.controller = Stream(REPLY)
        self.controller.local = self.owner.ap_ipv4, 42000
        self.controller.remote = self.record.ipv4, self.record.port
        self.guest = Stream(GET)
        self.ap_active = True
        self.interface = self.owner.ap_interface_index
        self.frames = []
        self.checks = 0

    def require_binding(self, binding):
        if binding != self.owner or not self.ap_active:
            raise RuntimeError("AP unavailable")

    def check_ap(self, index, address):
        self.assertEqual((index, address), (self.interface, self.owner.ap_ipv4))
        self.checks += 1

    def adapter(self, **changes):
        kwargs = dict(ap=self, read_lease=lambda: self.lease, selected=self.selected,
                      controller=self.controller, connected_at=99.0, check_ap=self.check_ap,
                      route_index=lambda _address: self.interface, clock=self.clock)
        return SelectedController(**(kwargs | changes))

    def test_one_fixed_guest_answer_then_one_unmodified_transaction(self):
        route = self.adapter()
        with self.assertRaises(RuntimeError):
            route.exchange(self.guest, deadline=101)
        size = route.handoff(self.frames.append)
        self.assertEqual(len(self.frames), 1)
        self.assertEqual(size, len(self.frames[0]))
        self.assertGreaterEqual(self.checks, 2)
        data = {kind: value for _, kind, _, _, value in records(self.frames[0][42:])}
        self.assertEqual(data[1], "192.0.2.11")
        self.assertEqual(data[33]["port"], 19701)
        self.assertEqual(data[33]["target"], self.record.target)
        with self.assertRaises(RuntimeError):
            route.handoff(self.frames.append)
        self.now += 35  # The 30 s measurement limit applies to initial handoff.
        route.require_current()
        events = []
        status = route.exchange(self.guest, deadline=self.now + 1,
                                observed=lambda stage, code: events.append((stage, code)))
        self.assertEqual((status, events), (503, [("request", None), ("header", 503)]))
        self.assertEqual((self.controller.sent, self.guest.sent), (GET, REPLY))
        with self.assertRaises(RuntimeError):
            route.exchange(self.guest, deadline=self.now + 1)
        self.assertEqual(len(self.frames), 1)

    def test_selected_ap_and_source_must_match_without_logging_values(self):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            for change in (dict(owner_token=123456), dict(ap_generation=2),
                           dict(interface_index=18), dict(selected_at=100.5)):
                with self.assertRaises((ValueError, RuntimeError)):
                    self.adapter(selected=replace(self.selected, **change))
            with self.assertRaises(RuntimeError):
                self.adapter(route_index=lambda _address: 99)
            for name, bad in (("local", ("198.51.100.2", 42000)),
                              ("local", (self.owner.ap_ipv4, 0)),
                              ("remote", (self.record.ipv4, 1234)),
                              ("remote", (self.owner.ap_ipv4, self.record.port))):
                with patch.object(self.controller, name, bad), \
                        self.assertRaises((ValueError, RuntimeError)):
                    self.adapter()
        for value in (str(self.owner.token), self.owner.ap_ipv4, self.record.ipv4,
                      self.owner.selected_bluetooth):
            self.assertNotIn(value, output.getvalue())

    def test_fixed_guest_lease_timing_and_connection_order(self):
        for changed in (replace(self.lease, binding=replace(self.owner, guest_ipv4="192.0.2.9")),
                        replace(self.lease, binding=replace(self.owner, gateway_ipv4="192.0.2.5")),
                        replace(self.lease, issued_at=101), replace(self.lease, expires_at=100),
                        replace(self.lease, expires_at=300)):
            with self.assertRaises((ValueError, RuntimeError)):
                self.adapter(read_lease=lambda: changed)
        for stamp in (94, 101, float("nan"), float("inf"), False):
            with self.assertRaises((ValueError, RuntimeError)):
                self.adapter(connected_at=stamp)

    def test_route_age_at_final_delivery_not_only_construction(self):
        def slow_check(index, address):
            self.check_ap(index, address)
            if self.checks == 3:
                self.now += 30

        route = self.adapter(check_ap=slow_check)
        with self.assertRaises(RuntimeError):
            route.handoff(self.frames.append)
        self.assertEqual(self.frames, [])
        self.now = 129
        self.adapter().handoff(self.frames.append)  # exactly 30 s
        self.assertEqual(len(self.frames), 1)

    def test_record_with_less_than_one_second_cannot_supply_dns_ttl(self):
        selected = replace(self.selected, record=replace(self.record, expires_at=100.5))
        with self.assertRaises(RuntimeError):
            self.adapter(selected=selected).handoff(self.frames.append)
        self.assertEqual(self.frames, [])

    def test_owner_change_during_final_ap_check_blocks_delivery(self):
        def changed(index, address):
            self.check_ap(index, address)
            if self.checks == 3:
                self.lease = replace(self.lease, binding=replace(self.owner, peer=42))

        route = self.adapter(check_ap=changed)
        with self.assertRaises(RuntimeError):
            route.handoff(self.frames.append)
        self.assertEqual(self.frames, [])
        with self.assertRaises(RuntimeError):
            route.handoff(self.frames.append)

    def test_owner_loss_inside_route_lookup_revokes_immediately(self):
        def changed(_address):
            if self.frames:
                self.lease = replace(self.lease, binding=replace(self.owner, peer=42))
            return self.interface

        route = self.adapter(route_index=changed)
        with self.assertRaises(RuntimeError):
            route.handoff(self.frames.append)
        self.assertEqual(len(self.frames), 1)
        with self.assertRaises(RuntimeError):
            route.require_current()
        self.lease = replace(self.lease, binding=self.owner)
        with self.assertRaises(RuntimeError):
            route.exchange(self.guest, deadline=105)
        self.assertFalse(self.controller.sent or self.guest.sent)

    def test_slow_write_cannot_promote_expired_alias_to_ready(self):
        route = self.adapter()

        def delayed(frame):
            self.frames.append(frame)
            self.now = 130

        with self.assertRaises(RuntimeError):
            route.handoff(delayed)
        self.assertEqual(len(self.frames), 1)
        with self.assertRaises(RuntimeError):
            route.exchange(self.guest, deadline=135)
        self.assertEqual(self.guest.data.tell(), 0)
        self.assertFalse(self.controller.sent or self.guest.sent)

    def test_ttl_expiry_after_handoff_stops_guest_read(self):
        route = self.adapter()
        route.handoff(self.frames.append)
        self.now = self.record.expires_at
        with redirect_stdout(StringIO()), self.assertRaises(RuntimeError):
            route.exchange(self.guest, deadline=self.now + 1)
        self.assertEqual(self.guest.data.tell(), 0)
        self.assertFalse(self.controller.sent or self.guest.sent)

    def test_connection_change_after_guest_read_stops_request(self):
        route = self.adapter()
        route.handoff(self.frames.append)
        self.guest.after_read = lambda: setattr(self.controller, "local", (self.owner.ap_ipv4, 42001))
        with self.assertRaises(RuntimeError):
            route.exchange(self.guest, deadline=105)
        self.assertFalse(self.controller.sent or self.guest.sent)

    def test_ap_loss_during_reply_stops_delivery(self):
        route = self.adapter()
        route.handoff(self.frames.append)
        self.controller.after_read = lambda: setattr(self, "ap_active", False)
        with self.assertRaises(RuntimeError):
            route.exchange(self.guest, deadline=105)
        self.assertEqual(self.controller.sent, GET)
        self.assertFalse(self.guest.sent)

    def test_deadline_capped_by_lease_and_closed_route_is_unusable(self):
        route = self.adapter()
        route.handoff(self.frames.append)
        self.lease = replace(self.lease, expires_at=101)
        route.exchange(self.guest, deadline=170)
        self.assertEqual(max(self.guest.timeouts + self.controller.timeouts), 1)
        route.close()
        with self.assertRaises(RuntimeError):
            route.require_current()


if __name__ == "__main__":
    unittest.main()
