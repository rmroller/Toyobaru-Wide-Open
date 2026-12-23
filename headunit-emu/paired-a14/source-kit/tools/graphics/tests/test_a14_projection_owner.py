"""Offline projection lifetime and ReceiverAdapter admission fixtures."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import gc
from io import StringIO
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a14_projection_owner import ProjectionOwner, ReceiverAdmission
from controller_answer import ControllerRecord, OwnerBinding
from controller_handoff import OwnerLease
from owner_adapters import ReceiverAdapter
from selected_ap_controller import SelectedApController


class Alarm:
    def __init__(self, delay, callback):
        self.delay, self.callback = delay, callback
        self.active = False

    def start(self):
        self.active = True

    def cancel(self):
        self.active = False


class OwnerFixture(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.events, self.alarms = [], []
        self.ap_live = self.approved = True
        self.binding = OwnerBinding(123456, 41, 17, 8, "198.51.100.1", 4,
                                    "192.0.2.1", "192.0.2.2", "02:00:00:00:00:11")
        self.lease = OwnerLease(self.binding, 90.0, 190.0)
        record = ControllerRecord(
            "Fixture._carplay-ctrl._tcp.local", "fixture.local", 49152, 0, 0,
            (), self.binding.selected_bluetooth, "198.51.100.36", 17, 8, 180.0)
        self.selected = SelectedApController(record, self.binding.token, 8, 17, 95.0)
        self.local = self.binding.ap_ipv4, 42000
        self.peer = record.ipv4, 42001
        self.wrong = "198.51.100.37", 42002
        self.target = "127.0.0.1", 17081

    def read(self):
        if not self.approved:
            raise RuntimeError("private fixture error")
        return self.lease

    def require_binding(self, binding):
        if binding != self.binding or not self.ap_live:
            raise RuntimeError("private fixture error")

    def timer(self, delay, callback):
        self.alarms.append(Alarm(delay, callback))
        return self.alarms[-1]

    def owner(self, **options):
        owner = ProjectionOwner(self, self.read, on_event=self.events.append,
                                clock=lambda: self.now, timer_factory=self.timer, **options)
        self.addCleanup(owner.close)
        return owner

    def receiver(self, owner, route=lambda _ip: 17):
        observer = ReceiverAdmission(owner, route_index=route)
        adapter = ReceiverAdapter(owner.binding, self, owner.current, observer=observer)
        # Exercise the production admission callbacks without entering or binding.
        adapter.loop = object()
        adapter.bridge = adapter.event_bridge = adapter.screen_bridge = SimpleNamespace(
            server=object())
        return adapter


class ProjectionTests(OwnerFixture):
    def test_preflight_and_selected_peer_only(self):
        owner = self.owner()
        adapter = self.receiver(owner)
        admit = adapter.observer.receiver_traffic
        sides = adapter._event_traffic, adapter._screen_traffic
        self.assertIsNone(admit(self.local, self.target))
        for invalid in (None, self.peer, self.wrong, (), ("127.0.0.1", 12),
                        (self.local[0], 0), (self.local[0], True)):
            with self.assertRaises(RuntimeError):
                admit(invalid, self.target)
        with self.assertRaises(RuntimeError):
            admit(self.local, ("127.0.0.1", 17082))
        for side in sides:
            with self.assertRaises(RuntimeError):
                side(self.peer, None)
        adapter.bind_selected(self.selected)
        with self.assertRaises(RuntimeError):
            adapter.bind_selected(self.selected)
        self.assertIsNone(admit(self.peer, self.target))
        for callback in (admit, *sides):
            for denied in (self.wrong, self.local):
                with self.assertRaises(RuntimeError):
                    callback(denied, self.target)
        for side in sides:
            self.assertIsNone(side(self.peer, None))
        self.assertEqual((adapter.event_accepts, adapter.screen_accepts), (1, 1))
        self.assertFalse(owner.stopped.is_set())

    def test_controller_finishes_but_media_lives_until_idle_expiry(self):
        owner = self.owner()
        adapter = self.receiver(owner)
        closed = []
        owner.add_cleanup(lambda: closed.append("receiver"))
        owner.add_cleanup(lambda: closed.append("publisher"))
        adapter.bind_selected(self.selected)
        owner.controller_closed()
        owner.controller_closed()
        adapter._screen_traffic(self.peer, None)
        self.assertEqual(owner.current().expires_at, 180.0)
        self.assertEqual(closed, [])
        self.assertEqual([a.delay for a in self.alarms], [90, 80])
        self.assertFalse(self.alarms[0].active)
        self.now = 180.0
        self.alarms[-1].callback()
        self.assertTrue(owner.stopped.is_set())
        self.assertTrue(owner.close())
        owner.revoke()
        self.assertCountEqual(closed, ["publisher", "receiver"])
        self.assertEqual(self.events, ["owner_ready", "controller_closed", "owner_expired"])
        with self.assertRaises(RuntimeError):
            adapter._event_traffic(self.peer, None)

    def test_loss_while_selecting_or_while_admitting_is_terminal(self):
        for when in ("bind", "screen"):
            owner = self.owner()
            def route(_ip):
                self.approved = False
                return 17
            adapter = self.receiver(owner, route)
            if when == "screen":
                adapter = self.receiver(owner)
                adapter.bind_selected(self.selected)
                self.ap_live = False
            with self.assertRaises(RuntimeError):
                if when == "bind":
                    adapter.bind_selected(self.selected)
                else:
                    adapter._screen_traffic(self.peer, None)
            self.assertTrue(owner.stopped.is_set())
            self.ap_live = self.approved = True
            with self.assertRaises(RuntimeError):
                owner.require_current()
            self.assertEqual(adapter.screen_accepts, 0)

    def test_reject_wrong_generation_and_route_without_private_output(self):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            for candidate, route in ((replace(self.selected, ap_generation=9), 17),
                                     (self.selected, 18)):
                owner = self.owner()
                with self.assertRaises(RuntimeError):
                    self.receiver(owner, lambda _: route).bind_selected(candidate)
                self.assertTrue(owner.stopped.is_set())
            owner = self.owner()
            self.approved = False
            with self.assertRaises(RuntimeError) as failure:
                owner.require_current()
        public = output.getvalue() + str(failure.exception) + repr(self.events)
        for value in ("private fixture error", str(self.binding.token), self.peer[0],
                      self.local[0], self.binding.selected_bluetooth):
            self.assertNotIn(value, public)

    def test_changed_binding_and_bad_guest_or_expired_lease(self):
        good = self.lease
        owner = self.owner()
        self.lease = replace(good, binding=replace(self.binding, peer=42))
        with self.assertRaises(RuntimeError):
            owner.current()
        self.assertTrue(owner.stopped.is_set())
        for bad in (replace(good, expires_at=100), replace(good, expires_at=300),
                    replace(good, binding=replace(self.binding, guest_ipv4="192.0.2.5"))):
            self.lease = bad
            with self.assertRaises(RuntimeError):
                self.owner()

    def test_shortened_deadline_cannot_be_extended_or_missed(self):
        owner = self.owner()
        original = self.lease
        self.lease = replace(original, expires_at=110)
        self.assertEqual(owner.current().expires_at, 110)
        self.lease = original
        self.assertEqual(owner.current().expires_at, 110)
        self.now = 110.0
        with self.assertRaises(RuntimeError):
            owner.require_current()
        self.assertTrue(owner.stopped.is_set())

    def test_selection_expiring_during_route_check_blocks_media(self):
        owner = self.owner()
        expire = False

        def route(_ip):
            if expire:
                self.now = self.selected.record.expires_at
            return 17

        adapter = self.receiver(owner, route)
        adapter.bind_selected(self.selected)
        expire = True
        with self.assertRaises(RuntimeError):
            adapter._event_traffic(self.peer, None)
        self.assertEqual(adapter.event_accepts, 0)
        self.assertTrue(owner.stopped.is_set())

    def test_blocked_publisher_does_not_delay_receiver_stop(self):
        owner = self.owner(cleanup_timeout=5)
        entered, release = threading.Event(), threading.Event()
        receiver, exited = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def stop_publisher():
            entered.set()
            release.wait(5)
            exited.set()

        owner.add_cleanup(receiver.set)
        owner.add_cleanup(stop_publisher)
        owner.revoke()
        self.assertTrue(entered.wait(1))
        self.assertTrue(receiver.wait(1))
        self.assertFalse(exited.is_set())
        release.set()
        self.assertTrue(owner.close())
        self.assertTrue(exited.is_set())
        self.assertEqual(self.events, ["owner_ready", "owner_revoked"])

    def test_async_cleanup_is_flagged_without_unawaited_coroutine_warning(self):
        owner = self.owner()
        ran = []

        async def stop_async():
            ran.append("async")

        owner.add_cleanup(stop_async)
        owner.add_cleanup(lambda: stop_async())
        owner.add_cleanup(lambda: ran.append("sync"))
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always", RuntimeWarning)
            self.assertFalse(owner.close())
            gc.collect()
        self.assertFalse([w for w in captured if issubclass(w.category, RuntimeWarning)])
        self.assertEqual(ran, ["sync"])
        self.assertEqual(self.events.count("cleanup_error"), 2)

    def test_revoke_does_not_wait_for_child_and_close_has_a_budget(self):
        owner = self.owner(cleanup_timeout=0.05)
        release, attempted = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        owner.add_cleanup(attempted.set)
        owner.add_cleanup(lambda: release.wait(2))
        owner.revoke()
        self.assertTrue(owner.stopped.is_set())
        self.assertFalse(owner.close())
        self.assertTrue(attempted.wait(1))
        self.assertFalse(owner.close())
        self.assertEqual(self.events.count("cleanup_timeout"), 1)
        with self.assertRaises(RuntimeError):
            owner.add_cleanup(attempted.set)

    def test_cleanup_error_does_not_skip_other_callbacks(self):
        owner = self.owner()
        closed = []
        def fail():
            raise RuntimeError("private fixture error")
        owner.add_cleanup(lambda: closed.append(1))
        owner.add_cleanup(fail)
        self.assertFalse(owner.close())
        self.assertEqual(closed, [1])
        self.assertEqual(self.events, ["owner_ready", "owner_closed", "cleanup_error"])


if __name__ == "__main__":
    unittest.main()
