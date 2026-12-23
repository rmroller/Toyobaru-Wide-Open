"""Offline boot, admission and rollback tests. All streams stay in memory."""
from dataclasses import replace
from io import BytesIO
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from test_a14_projection_owner import OwnerFixture
from test_a14_receiver_feed import announcement
import a14_controller_route
import a14_owner_clock
import a14_paired_receiver as paired
from a14_projection_link import isolated_args
from a14_projection_owner import ReceiverAdmission
import owner_adapters


NETWORK = b"GR86_RECEIVER_NETWORK scope=virtual mode=paired\r\n"


def services(control=1, listener=1):
    return (f"GR86_PHONE_SERVICES t=82 hydra=0 ptap=1 aaam_listen=unknown "
            f"control_listen=1 control_accepted={control} tcp7000_v4={listener} "
            "tcp7000_v6=1 owner=unknown client=unknown\r\n").encode("ascii")


def snapshot(t=82, index=4, control=1):
    return (services(control).replace(b"t=82", f"t={t}".encode()) +
            (f"GR86_PROJECTION t={t} factory=1 projection=1 distinct=1 uart=1\r\n"
             f"GR86_ROUTE t={t} mdns=1 local=1 default=0\r\n"
             f"GR86_RECEIVER_IFACE t={t} ifindex={index}\r\n").encode())


class GuestReadyTests(unittest.TestCase):
    def test_same_round_observer_required_for_numeric_interface(self):
        good = NETWORK + snapshot()
        for cut in range(len(good) + 1):
            ready = paired.GuestReady()
            ready.update(good[:cut])
            ready.update(good[cut:])
            self.assertEqual(ready.interface[:2], (4, 82))
        for bad in (snapshot(index=0), snapshot(index=2**32), snapshot(index="unknown"),
                    snapshot().replace(b"distinct=1", b"distinct=0"),
                    snapshot().replace(b"local=1", b"local=0"),
                    snapshot().replace(b"default=0", b"default=1"),
                    snapshot().replace(b"ROUTE t=82", b"ROUTE t=81")):
            ready = paired.GuestReady()
            ready.update(NETWORK + bad)
            self.assertIsNone(ready.interface)

    def test_changing_or_regressing_sample_cannot_renew(self):
        for later in (snapshot(81), snapshot(82), snapshot(113, 5), snapshot(113, "unknown")):
            ready = paired.GuestReady()
            ready.update(NETWORK + snapshot() + later + snapshot(144))
            self.assertTrue(ready.lost)
            self.assertEqual(ready.interface[:2], (4, 82))

    def test_complete_lines_in_arbitrary_chunks(self):
        data = NETWORK + services()
        for cut in range(len(data) + 1):
            ready = paired.GuestReady()
            ready.update(data[:cut])
            self.assertEqual(ready.available, cut == len(data))
            ready.update(data[cut:])
            self.assertTrue(ready.available)

    def test_both_counts_must_be_current_and_positive(self):
        ready = paired.GuestReady()
        ready.update(services())
        self.assertFalse(ready.available)
        ready.update(NETWORK)
        for control, listener in ((0, 1), (1, 0), ("unknown", 2), (3, "unknown")):
            self.assertTrue(ready.available)
            ready.update(services(control, listener))
            self.assertFalse(ready.available)
            ready.update(services(2, 3))
        self.assertTrue(ready.available)

    def test_never_accept_partial_prefixed_or_oversized_lines(self):
        ready = paired.GuestReady()
        ready.update(b"prefix" + NETWORK + services())
        self.assertFalse(ready.available)
        ready.update(b"x" * 513)
        ready.update(NETWORK)
        self.assertFalse(ready.available)
        ready.update(services(0) + NETWORK + services()[:-2] + b" extra\n")
        self.assertFalse(ready.available)
        ready.update(services()[:-1])
        self.assertFalse(ready.available)
        ready.update(b"\n")
        self.assertTrue(ready.available)


def stream(port):
    sock = Mock(spec=["getsockname", "getpeername", "settimeout", "shutdown", "close"])
    sock.getsockname.return_value = ("127.0.0.1", port)
    sock.getpeername.return_value = ("127.0.0.1", port + 100)
    return sock


class PairedFixture(OwnerFixture):
    def setUp(self):
        super().setUp()
        self.selector = Mock(return_value=self.selected)
        self.discovery = self.enterContext(patch.object(a14_controller_route, "discover",
            side_effect=lambda _owner, deadline: (self.selector, deadline)))
        self.notice = self.enterContext(patch.object(paired, "print", create=True))
        self.poll_streams = self.enterContext(patch.object(paired, "select", return_value=([], [], [])))
        self.enterContext(patch.object(paired.socket, "socket",
                                      side_effect=AssertionError("unexpected real socket")))
        self.enterContext(patch.object(paired, "time", SimpleNamespace(monotonic=lambda: self.now)))
        self.inlet, self.control = stream(41000), stream(41001)
        self.listeners = [Mock(), Mock()]
        for listener, sock in zip(self.listeners, (self.inlet, self.control)):
            listener.getsockname.return_value = sock.getsockname()
            listener.accept.return_value = (sock, sock.getpeername())
        with patch.object(paired, "_listener", side_effect=self.listeners):
            self.pair = paired.PairedReceiver(MagicMock())
        self.addCleanup(self.pair.close)
        self.serial = NETWORK + snapshot()
        self.pair.serial.open.side_effect = lambda mode: BytesIO(self.serial)
        self.feed = self.pair.receiver_feed = Mock()
        self.feed.refresh_delay.return_value = 0.2
        self.feed.refresh_due.return_value = False
        self.feed.status.return_value = "ready"
        self.linux, self.docker = Mock(), Mock()
        self.linux.poll.return_value = self.docker.poll.return_value = None

    def attach(self, factory_port=41004):
        args = isolated_args(41002, uart_port=41003)
        self.pair.attach(args, feed_port=41002, uart_port=41003, factory_port=factory_port)
        return args

    def connect(self):
        self.pair.connect(self.linux, self.docker, 220.0)

    def boot(self):
        self.attach()
        self.connect()
        self.pair.observed({"controller_questions": 1})
        self.assertTrue(self.pair.ready.wait(2))
        self.notice.assert_called_once_with("GR86_PAIRED_RECEIVER ready=1", flush=True)


class BootTests(PairedFixture):
    def test_refresh_does_not_claim_the_guest_inlet(self):
        self.boot()
        with patch.object(paired, "refresh_idle") as send:
            self.pair._refresh()
            send.assert_called_once_with(self.inlet)
            self.assertTrue(self.pair.available())
            self.control.close.assert_not_called()
            self.assertFalse(self.pair._claimed)
            self.poll_streams.return_value = ([self.control], [], [])
            self.pair._refresh()
            send.assert_called_once()

    def test_refresh_moves_to_the_writer_after_the_stream_transfer(self):
        self.boot()
        owner = self.owner()
        with patch.object(paired, "refresh_idle") as idle, patch.object(paired, "ProjectionInlet") as build:
            writer, control = self.pair.claim(owner, deadline=150)
            self.assertIs(writer, build.return_value)
            self.pair._refresh()
            writer.refresh.assert_called_once_with()
            idle.assert_not_called()
            owner.revoke()
            self.pair._refresh()
            writer.refresh.assert_called_once_with()
            idle.assert_not_called()
            control.close()

    def test_refresh_waits_for_ttl_and_retires_a_broken_inlet(self):
        self.boot()
        sent = threading.Event()
        def fail(sock):
            self.assertIs(sock, self.inlet)
            sent.set()
            raise OSError("fixture")
        with patch.object(paired, "refresh_idle", side_effect=fail):
            self.feed.refresh_due.return_value = True
            self.pair._changed.set()
            self.assertTrue(sent.wait(2))
            self.pair._worker.join(2)
        self.assertFalse(self.pair.ready.is_set())
        self.notice.assert_any_call("GR86_PAIRED_RECEIVER refresh=unconfirmed", flush=True)

    def test_available_requires_a_current_boot_and_two_idle_streams(self):
        self.assertFalse(self.pair.available())
        self.boot()
        self.assertTrue(self.pair.available())
        for stale in (([self.control], [], []), ([], [], [self.inlet])):
            self.poll_streams.return_value = stale
            self.assertFalse(self.pair.available())
        self.poll_streams.side_effect = OSError()
        self.assertFalse(self.pair.available())
        self.poll_streams.side_effect = None
        self.poll_streams.return_value = ([], [], [])
        self.assertTrue(self.pair.available())
        self.docker.poll.return_value = 1
        self.assertFalse(self.pair.available())

    def test_guest_network_requires_current_bounded_measurement(self):
        with self.assertRaises(RuntimeError):
            self.pair.read_guest_network()
        self.boot()
        self.assertEqual(self.pair.read_guest_network(), (4, "192.0.2.1", "192.0.2.2"))
        self.now += 2 * 31
        self.assertFalse(self.pair.available())
        with self.assertRaises(RuntimeError):
            self.pair.read_guest_network()

    def test_no_guess_when_interface_measurement_is_missing(self):
        self.serial = NETWORK + services()
        self.assert_never_signalled()

    def test_sample_expiring_during_feed_check_cannot_renew_readiness(self):
        self.pair._until = self.now + 120
        self.pair._sample = (4, 82, self.now)
        self.pair.ready.set()

        def check():
            self.now += paired._MAX_SAMPLE_AGE
            return "ready"

        self.feed.status.side_effect = check
        with self.assertRaises(RuntimeError):
            self.pair.read_guest_network()

    def test_invalid_boot_deadline_cannot_accept_streams(self):
        self.attach()
        for deadline in (None, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                self.pair.connect(self.linux, self.docker, deadline)
        self.listeners[0].accept.assert_not_called()

    def test_attach_only_once_to_the_restricted_projection_link(self):
        with self.assertRaises(RuntimeError):
            self.connect()
        with self.assertRaises(ValueError):
            self.attach(factory_port=17081)
        args = self.attach()
        self.assertIn("restrict=on", args[1])
        for local, guest in ((17081, 7000), (17082, 5001), (17083, 6030)):
            self.assertIn(f"hostfwd=tcp:127.0.0.1:{local}-192.0.2.1:{guest}", args[1])
        self.assertIn("guestfwd=tcp:192.0.2.11:19701-tcp:127.0.0.1:41001", args[1])
        self.assertIn("socket,id=projection_in,host=127.0.0.1,port=41000,server=off", args)
        self.assertIn("chardev:hydra_uart", args)
        self.assertLess(next(i for i, arg in enumerate(args) if "filter-redirector" in arg),
                        next(i for i, arg in enumerate(args) if "filter-mirror" in arg))
        with self.assertRaises(RuntimeError):
            self.attach()

    def test_listener_setup_failure_retires_first_reservation(self):
        first = Mock()
        with patch.object(paired, "_listener", side_effect=[first, OSError()]):
            with self.assertRaises(OSError):
                paired.PairedReceiver(MagicMock())
        first.close.assert_called_once()

    def test_connect_retries_and_returns_before_discovery(self):
        self.attach()
        first = self.listeners[0]
        first.accept.side_effect = [paired.socket.timeout(), first.accept.return_value]
        self.connect()
        for listener, sock in zip(self.listeners, (self.inlet, self.control)):
            listener.close.assert_called_once()
            sock.settimeout.assert_called_once_with(None)
        self.assertFalse(self.pair.ready.is_set())
        with self.assertRaises(RuntimeError):
            self.connect()
        self.pair.observed({"controller_questions": 1})
        self.assertTrue(self.pair.ready.wait(2))
        self.pair.close()
        self.assertFalse(self.pair.ready.is_set())
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()

    def test_reject_nonlocal_second_stream_and_retire_first(self):
        self.attach()
        self.listeners[1].accept.return_value = self.control, ("192.0.2.9", 43210)
        with self.assertRaises(RuntimeError):
            self.connect()
        self.pair.close()
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()

    def test_setup_error_retires_newly_accepted_stream(self):
        self.attach()
        self.control.settimeout.side_effect = OSError()
        with self.assertRaises(OSError):
            self.connect()
        self.pair.close()
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()

    def test_close_during_second_stream_setup_cannot_publish_it(self):
        self.attach()
        self.control.settimeout.side_effect = lambda _: self.pair.close()
        with self.assertRaises(RuntimeError):
            self.connect()
        self.assertIsNone(self.pair._worker)
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()

    def test_guest_exit_during_accept_stops_launch(self):
        self.attach()
        self.docker.poll.return_value = 0
        with self.assertRaises(RuntimeError):
            self.connect()
        self.listeners[0].accept.assert_not_called()

    def test_closed_pair_cannot_restart(self):
        self.attach()
        self.pair.close()
        with self.assertRaises(RuntimeError):
            self.connect()
        self.listeners[0].accept.assert_not_called()

    def test_listener_close_error_cannot_strand_the_streams(self):
        self.boot()
        with patch.object(self.listeners[0], "close", side_effect=OSError("test listener")):
            with self.assertRaisesRegex(OSError, "test listener"):
                self.pair.close()
        self.assertFalse(self.pair.ready.is_set())
        self.assertFalse(self.pair._worker.is_alive())
        self.control.close.assert_called_once()
        self.inlet.close.assert_called_once()

    def assert_never_signalled(self):
        self.pair._until = 220.0
        self.pair.observed({"controller_questions": 1})
        self.linux.poll.side_effect = [None, None, 0]
        with (patch.object(self.pair.ready, "set", wraps=self.pair.ready.set) as signalled,
              patch.object(self.pair._changed, "wait")):
            self.pair._watch(self.linux, self.docker)
        signalled.assert_not_called()
        self.notice.assert_not_called()

    def test_stop_during_feed_sample_cannot_signal_ready(self):
        def last_sample():
            self.pair._stop.set()
            return "ready"

        self.feed.status.side_effect = last_sample
        self.assert_never_signalled()

    def test_backlog_cannot_signal_an_already_lost_control_connection(self):
        # The most recent sample is beyond the first 64 KiB read.
        self.serial = self.serial.ljust(65535, b"x") + b"\n" + services(0)
        self.assert_never_signalled()

    def test_service_line_spanning_a_read_boundary_can_signal_once(self):
        self.serial = NETWORK.ljust(65525, b"x") + b"\n" + snapshot()
        self.boot()

    def test_browse_service_and_feed_are_all_required(self):
        # Drive a single watcher synchronously, with one change per sample.
        self.serial = NETWORK + services(0)
        self.feed.status.return_value = "waiting"
        samples = []

        def advance(_timeout):
            samples.append(self.pair.ready.is_set())
            if len(samples) == 1:
                self.pair.observed({"controller_questions": 1})
            elif len(samples) == 2:
                self.serial += snapshot()
            elif len(samples) == 3:
                self.feed.status.return_value = "ready"
            elif len(samples) == 4:
                self.serial += services("unknown")
            else:
                self.fail("watcher did not stop after loss of control")

        self.pair._until = 220.0
        with patch.object(self.pair._changed, "wait", side_effect=advance):
            self.pair._watch(self.linux, self.docker)
        self.assertEqual(samples, [False, False, False, True])
        self.assertFalse(self.pair.ready.is_set())
        with self.assertRaises(RuntimeError):
            self.pair.claim(self.owner(), deadline=120)


class ClaimTests(PairedFixture):
    def test_reject_invalid_or_elapsed_deadlines_before_ready(self):
        owner = self.owner()
        for deadline in (None, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                self.pair.claim(owner, deadline=deadline)
        with self.assertRaises(TimeoutError):
            self.pair.claim(owner, deadline=self.now)
        self.assertFalse(owner.stopped.is_set())

    def test_invalid_approval_cannot_consume_streams(self):
        self.boot()
        owner = self.owner()
        self.approved = False
        with self.assertRaises(RuntimeError):
            self.pair.claim(owner, deadline=120)
        self.assertTrue(owner.stopped.is_set())
        self.approved = True
        _, control = self.pair.claim(self.owner(), deadline=120)
        self.assertIs(control, self.control)
        control.close()

    def test_recheck_live_feed_after_readiness_wakeup(self):
        self.boot()

        def wake(_timeout):
            self.feed.status.return_value = "withdrawn"
            return True

        with patch.object(self.pair.ready, "wait", side_effect=wake):
            with self.assertRaises(RuntimeError):
                self.pair.claim(self.owner(), deadline=120)
        self.pair.close()
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()

    def test_approval_lost_during_readiness_wait_does_not_claim_streams(self):
        self.boot()
        owner = self.owner()

        def wake(_timeout):
            self.approved = False
            return True

        with patch.object(self.pair.ready, "wait", side_effect=wake):
            with self.assertRaises(RuntimeError):
                self.pair.claim(owner, deadline=120)
        self.assertFalse(self.pair._claimed)
        self.assertTrue(owner.stopped.is_set())
        self.inlet.close.assert_not_called()
        self.control.close.assert_not_called()

    def test_claim_once_and_revoke_on_withdrawal(self):
        self.boot()
        owner = self.owner()
        writer, control = self.pair.claim(owner, deadline=120)
        self.assertFalse(self.pair.available())
        self.assertEqual(writer.snapshot()["inlet_errors"], 0)
        self.assertIs(control, self.control)
        with self.assertRaises(RuntimeError):
            self.pair.claim(self.owner(), deadline=120)
        self.feed.status.return_value = "withdrawn"
        self.pair.observed({"controller_questions": 0})
        self.assertTrue(owner.stopped.wait(2))
        self.assertFalse(self.pair.ready.is_set())
        self.assertTrue(owner.close())
        self.inlet.close.assert_called_once()
        self.control.close.assert_not_called()  # The claimant owns this half.
        control.close()

    def test_guest_exit_revokes_idle_owner(self):
        self.boot()
        owner = self.owner()
        _, control = self.pair.claim(owner, deadline=120)
        control.close()
        self.linux.poll.return_value = 0
        self.pair.observed({"controller_questions": 0})
        self.assertTrue(owner.stopped.wait(2))
        self.pair.close()
        self.inlet.close.assert_called_once()

    def test_failed_inlet_validation_retires_both_streams(self):
        self.boot()
        self.inlet.getpeername.return_value = ("192.0.2.7", 41099)
        owner = self.owner()
        with self.assertRaises(RuntimeError):
            self.pair.claim(owner, deadline=120)
        self.assertTrue(owner.stopped.is_set())
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()


class ProjectTests(PairedFixture):
    def setUp(self):
        super().setUp()
        self.session = self.owner()
        self.receive = self.enterContext(patch.object(owner_adapters, "ReceiverAdapter"))
        self.publish = self.enterContext(patch.object(owner_adapters, "AirplayAdapter"))
        self.clock = self.enterContext(patch.object(a14_owner_clock, "OwnerClock"))
        self.route = self.enterContext(patch.object(a14_controller_route, "run"))
        self.rx, self.pub = self.receive.return_value, self.publish.return_value
        self.rx.loop = self.pub.thread = None
        self.rx.current.side_effect = self.pub.current.side_effect = self.session.require_current
        self.enterContext(patch.object(paired, "ReceiverAdmission", side_effect=lambda owner:
                                      ReceiverAdmission(owner, route_index=lambda _: 17)))
        self.boot()

    def project(self, deadline=250, publish_network=lambda *_: None):
        return self.pair.project(self.session, host_name="fixture.local", deadline=deadline,
                                 publish_network=publish_network)

    def assert_retired(self):
        self.assertFalse(self.pair.available())
        self.assertTrue(self.session.stopped.is_set())
        self.assertTrue(self.session.close())
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()

    def assert_reusable(self):
        self.assertTrue(self.session.stopped.is_set())
        self.assertTrue(self.pair.available())
        self.inlet.close.assert_not_called()
        self.control.close.assert_not_called()
        self.notice.assert_called_with("GR86_PAIRED_RECEIVER ended=1 retryable=1", flush=True)

    def test_wrong_owner_type_does_not_claim(self):
        with self.assertRaises(ValueError):
            self.pair.project(object(), host_name="fixture.local", deadline=120,
                              publish_network=lambda *_: None)
        self.receive.assert_not_called()
        self.inlet.close.assert_not_called()
        self.control.close.assert_not_called()

    def test_receiver_start_failure_before_publication(self):
        self.rx.__enter__.side_effect = RuntimeError("bind failed")
        with self.assertRaisesRegex(RuntimeError, "bind failed"):
            self.project()
        self.assert_reusable()
        self.publish.assert_not_called()
        self.route.assert_not_called()

    def test_owner_deadline_is_active_before_receiver_probe(self):
        limits = []

        def probe():
            limits.append(self.session.current().expires_at)
            raise RuntimeError("probe ended")

        self.rx.__enter__.side_effect = probe
        with self.assertRaisesRegex(RuntimeError, "probe ended"):
            self.project(deadline=130)
        self.assertEqual(limits, [130])
        self.assert_reusable()
        self.publish.assert_not_called()

    def test_network_offer_requires_a_ready_publisher_and_precedes_selection(self):
        def offer(binding, end):
            self.assertFalse(self.pair.available())
            self.assertFalse(self.pair._claimed)
            with self.assertRaises(RuntimeError):
                self.pair.claim(self.owner(), deadline=end)
            self.assertEqual(binding, self.binding)
            self.assertEqual(end, 130)
            self.rx.current.assert_called_once()
            self.pub.current.assert_called_once()
            self.route.assert_not_called()
            raise RuntimeError("handoff unavailable")

        with self.assertRaisesRegex(RuntimeError, "handoff unavailable"):
            self.project(deadline=130, publish_network=offer)
        self.assert_reusable()
        self.route.assert_not_called()

    def test_never_browse_if_network_offer_loses_approval(self):
        with self.assertRaises(RuntimeError):
            self.project(publish_network=lambda *_: setattr(self, "approved", False))
        self.assert_reusable()
        self.discovery.assert_not_called()
        self.route.assert_not_called()

    def test_browse_timeout_after_guest_ack_retains_both_idle_streams(self):
        def timeout(owner, end):
            self.assertIs(owner, self.session)
            self.assertFalse(self.pair._claimed)
            self.assertFalse(self.pair.available())
            self.notice.assert_any_call("GR86_PAIRED_RECEIVER guest_wifi_ack=1", flush=True)
            raise TimeoutError("fixture")
        self.discovery.side_effect = timeout
        with self.assertRaises(TimeoutError):
            self.project()
        self.assert_reusable()
        self.rx.__exit__.assert_called_once()
        self.pub.__exit__.assert_called_once()
        self.notice.assert_any_call("GR86_PAIRED_RECEIVER controller_browse=timeout_unknown", flush=True)
        self.route.assert_not_called()
        self.clock.assert_not_called()

    def test_expiry_during_publisher_recheck_cannot_consume_streams(self):
        def expire(*_):
            self.pub.current.side_effect = lambda: setattr(self, "now", 115)
            return self.selector, 115
        self.discovery.side_effect = expire
        with self.assertRaises(TimeoutError):
            self.project()
        self.assert_reusable()
        self.route.assert_not_called()

    def test_route_uses_only_the_confirmed_browse_and_its_lifetime(self):
        self.discovery.side_effect = lambda *_: (self.selector, 112.0)
        def decline(_owner, _rx, _pub, guest, *args, select, deadline):
            self.assertIs(select, self.selector)
            self.assertEqual(deadline, 112.0)
            guest.close()
            return 403
        self.route.side_effect = decline
        self.assertEqual(self.project(), 403)
        self.assert_retired()
        self.discovery.assert_called_once()

    def test_unscheduled_offer_ends_only_this_attempt(self):
        async def unused(*_):
            self.fail("unexpected async invocation")
        with self.assertRaises(RuntimeError):
            self.project(publish_network=unused)
        self.assert_reusable()
        self.route.assert_not_called()

    def test_publication_failure_drains_receiver_without_consuming_control(self):
        self.pub.__enter__.side_effect = RuntimeError("publisher failed")
        with self.assertRaisesRegex(RuntimeError, "publisher failed"):
            self.project()
        self.assert_reusable()
        self.rx.__exit__.assert_called_once()
        self.clock.assert_not_called()
        self.route.assert_not_called()

    def test_revocation_while_entering_unwinds_unregistered_adapter(self):
        self.pub.__enter__.side_effect = self.session.revoke
        with self.assertRaises(RuntimeError):
            self.project()
        self.assert_reusable()
        self.rx.__exit__.assert_called_once()
        self.pub.__exit__.assert_called_once()
        self.route.assert_not_called()

    def test_handoff_failure_then_new_owner_reuses_same_boot_feed_and_streams(self):
        feed = paired.ReceiverFeed(clock=lambda: self.now)
        self.assertTrue(feed.accept(announcement()))
        self.pair.receiver_feed = feed
        snapshots = []

        def publish():
            consumer = self.publish.call_args.kwargs["feed_factory"](None)
            snapshots.append(consumer.poll())

        def handoff(*_):
            raise RuntimeError("failed handoff")

        self.pub.__enter__.side_effect = publish
        with self.assertRaisesRegex(RuntimeError, "failed handoff"):
            self.project(publish_network=handoff)
        self.assert_reusable()
        self.rx.__exit__.assert_called_once()
        self.pub.__exit__.assert_called_once()
        self.route.assert_not_called()
        with self.assertRaises(RuntimeError):
            self.project()  # An expired owner cannot claim this reservation again.

        self.binding = replace(self.binding, token=self.binding.token + 1)
        self.lease = replace(self.lease, binding=self.binding)
        self.session = self.owner()
        self.rx.current.side_effect = self.pub.current.side_effect = self.session.require_current

        def complete(owner, _rx, _pub, guest, *_args, **_kwargs):
            self.assertIs(guest, self.control)
            self.assertIs(owner, self.session)
            self.assertFalse(self.pair.available())
            guest.close()
            owner.revoke()
            return 200

        self.route.side_effect = complete
        self.assertEqual(self.project(), 200)
        self.assert_retired()
        self.assertEqual(snapshots, [announcement(), announcement()])
        self.assertIsNot(snapshots[0], snapshots[1])
        self.assertEqual([c.args[0] for c in self.notice.call_args_list], [
            "GR86_PAIRED_RECEIVER ready=1",
            "GR86_PAIRED_RECEIVER published=1",
            "GR86_PAIRED_RECEIVER ended=1 retryable=1",
            "GR86_PAIRED_RECEIVER published=1",
            "GR86_PAIRED_RECEIVER guest_wifi_ack=1",
            "GR86_PAIRED_RECEIVER controller_browse=started",
            "GR86_PAIRED_RECEIVER controller_browse=selected",
            "GR86_PAIRED_RECEIVER controller_http=200",
            "GR86_PAIRED_RECEIVER ended=1 retryable=0"])

    def test_no_new_owner_until_drained(self):
        draining, release = threading.Event(), threading.Event()
        result = []

        def close(*_):
            draining.set()
            if not release.wait(3):
                raise RuntimeError("test cleanup timed out")

        def project():
            try:
                self.project(publish_network=lambda *_: False)
            except RuntimeError as exc:
                result.append(str(exc))

        self.pub.__exit__.side_effect = close
        worker = threading.Thread(target=project)
        worker.start()
        try:
            self.assertTrue(draining.wait(2))
            self.assertFalse(self.pair.available())
            with self.assertRaises(RuntimeError):
                self.pair.claim(self.owner(), deadline=120)
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, ["expected a synchronous phone handoff"])
        self.assert_reusable()

    def test_failed_cleanup_forbids_retry(self):
        self.pub.__exit__.side_effect = RuntimeError("cleanup failed")
        with self.assertRaisesRegex(RuntimeError, "receiver cleanup incomplete"):
            self.project(publish_network=lambda *_: False)
        self.assertFalse(self.pair.available())
        self.rx.__exit__.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, "receiver cleanup incomplete"):
            self.pair.close()
        self.inlet.close.assert_called_once()
        self.control.close.assert_called_once()

    def test_failed_start_with_unreaped_worker_forbids_retry(self):
        self.pub.thread = object()
        self.pub.__enter__.side_effect = RuntimeError("publisher did not stop")
        with self.assertRaisesRegex(RuntimeError, "publisher did not stop"):
            self.project()
        self.assertFalse(self.pair.available())
        self.route.assert_not_called()

    def test_stop_during_handoff_revokes_reserved_owner(self):
        def stop(*_):
            self.pair.close()
            self.assertTrue(self.session.stopped.is_set())

        with self.assertRaises(RuntimeError):
            self.project(publish_network=stop)
        self.assert_retired()
        self.route.assert_not_called()

    def test_stream_closed_between_publication_and_transfer_forbids_retry(self):
        def stale(*_):
            self.poll_streams.return_value = ([self.control], [], [])

        with self.assertRaisesRegex(RuntimeError, "reservation lost"):
            self.project(publish_network=stale)
        self.assertFalse(self.pair.available())
        self.clock.assert_not_called()
        self.route.assert_not_called()

    def test_withdrawn_publication_cannot_be_reused_after_a_failed_handoff(self):
        feed = paired.ReceiverFeed(clock=lambda: self.now)
        self.assertTrue(feed.accept(announcement()))
        self.pair.receiver_feed = feed

        def withdrawn(*_):
            self.assertIsNotNone(feed.poll())
            self.assertFalse(feed.accept(announcement("Other")))
            raise RuntimeError("withdrawn")

        with self.assertRaisesRegex(RuntimeError, "withdrawn"):
            self.project(publish_network=withdrawn)
        self.assertFalse(feed.accept(announcement()))
        self.assertFalse(self.pair.available())
        self.assertFalse(self.pair._claimed)
        self.notice.assert_called_with("GR86_PAIRED_RECEIVER ended=1 retryable=0", flush=True)

    def test_clock_setup_failure_retires_both_adapters(self):
        self.clock.side_effect = RuntimeError("clock failed")
        with self.assertRaisesRegex(RuntimeError, "clock failed"):
            self.project()
        self.assert_retired()
        self.rx.__exit__.assert_called_once()
        self.pub.__exit__.assert_called_once()
        self.route.assert_not_called()

    def test_route_exception_does_not_double_close_control(self):
        def fail(_owner, _receiver, _publisher, guest, *_args, **_kwargs):
            guest.close()
            raise RuntimeError("handoff failed")

        self.route.side_effect = fail
        with self.assertRaisesRegex(RuntimeError, "handoff failed"):
            self.project()
        self.notice.assert_any_call("GR86_PAIRED_RECEIVER controller_http=unknown", flush=True)
        self.assert_retired()
        self.rx.__exit__.assert_called_once()
        self.pub.__exit__.assert_called_once()

    def test_unclassified_controller_return_is_never_printed(self):
        def invalid(_owner, _receiver, _publisher, guest, *_args, **_kwargs):
            guest.close()
            return "unexpected fixture value"

        self.route.side_effect = invalid
        self.project()
        self.assert_retired()
        self.notice.assert_any_call("GR86_PAIRED_RECEIVER controller_http=unknown", flush=True)
        self.assertNotIn("unexpected fixture value", str(self.notice.call_args_list))

    def test_declined_route_propagates_status_and_caps_deadline_at_lease(self):
        def decline(_owner, _receiver, _publisher, guest, *_args, **_kwargs):
            guest.close()
            return 403

        self.route.side_effect = decline
        self.assertEqual(self.project(), 403)
        self.notice.assert_any_call("GR86_PAIRED_RECEIVER controller_http=403", flush=True)
        self.assert_retired()
        self.assertEqual(self.route.call_args.kwargs["deadline"], self.lease.expires_at)
        self.assertEqual(self.rx.current.call_count, 3)
        self.assertEqual(self.pub.current.call_count, 3)
        self.pair.connected_udp(b"late")
        self.clock.return_value.submit.assert_not_called()

    def test_approval_loss_after_success_stops_media(self):
        def disconnect(_owner, _receiver, _publisher, guest, *_args, **_kwargs):
            guest.close()
            self.ap_live = False
            return 200

        self.route.side_effect = disconnect
        with self.assertRaises(RuntimeError):
            self.project()
        self.assert_retired()
        self.rx.__exit__.assert_called_once()
        self.pub.__exit__.assert_called_once()

    def test_media_lives_beyond_controller_until_requested_end(self):
        def exchange(owner, receiver, publisher, guest, announce, start_clock, *, deadline, select):
            self.assertIs(select, self.selector)
            self.assertIs(owner, self.session)
            self.assertIs(receiver, self.rx)
            self.assertIs(publisher, self.pub)
            self.assertIs(guest, self.control)
            self.assertEqual(deadline, 130)
            observer = self.receive.call_args.kwargs["observer"]
            self.assertTrue(observer.belongs_to(owner))
            self.receive.assert_called_once_with(self.binding, self, owner.current,
                                                 observer=observer, timing_tunnel=False)
            self.publish.assert_called_once_with(self.binding, self, owner.current, None,
                                                 "fixture.local", deadline,
                                                 feed_factory=self.feed.factory)
            self.clock.assert_called_once_with(owner, receiver, announce.__self__.send_clock)
            receiver.observer = observer
            observer.bind_selected(self.selected)
            start_clock(self.selected)
            guest.close()
            owner.controller_closed()
            return 200

        def advance(_delay):
            self.assertFalse(self.session.stopped.is_set())
            self.rx.__exit__.assert_not_called()
            self.pub.__exit__.assert_not_called()
            self.pair.connected_udp(b"fixture")
            self.now = 130

        self.route.side_effect = exchange
        with patch.object(self.session.stopped, "wait", side_effect=advance):
            self.assertEqual(self.project(deadline=130), 200)
        self.assert_retired()
        self.clock.return_value.start.assert_called_once_with(self.selected)
        self.clock.return_value.submit.assert_called_once_with(b"fixture")
        self.rx.__exit__.assert_called_once()
        self.pub.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()
