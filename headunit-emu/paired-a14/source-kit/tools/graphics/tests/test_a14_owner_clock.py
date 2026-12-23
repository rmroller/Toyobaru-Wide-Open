"""Offline owner clock tests. The AP, UDP transport and loop wakeup are in memory."""
import asyncio
from dataclasses import replace
import socket
import threading
import unittest
from unittest.mock import Mock, patch

from test_a14_projection_inlet import Stream
from test_a14_projection_owner import OwnerFixture
from test_a14_timing_link import STAMP, answer, request
import a14_owner_clock as timing
from a14_projection_inlet import ProjectionInlet


class MemoryLoop(asyncio.SelectorEventLoop):
    """Exercise AdapterLoop's real thread and cancellation without a socketpair."""
    def _make_self_pipe(self):
        self.wake = threading.Event()
        self._selector.select = self._wait

    def _wait(self, timeout):
        self.wake.wait(timeout)
        self.wake.clear()
        return []

    def _write_to_self(self):
        self.wake.set()

    def _close_self_pipe(self):
        pass


class ClockTests(OwnerFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(socket, "socket", side_effect=AssertionError("live socket")))
        self.enterContext(patch.object(asyncio.get_event_loop_policy(), "new_event_loop", MemoryLoop))
        self.enterContext(patch.object(MemoryLoop, "create_datagram_endpoint", self.bind))
        self.ap_endpoint = self.binding.ap_ipv4, 6020
        self.remote = self.selected.record.ipv4, 51133
        self.frames = []
        self.owner_scope = self.owner()
        self.adapter = self.receiver(self.owner_scope)
        self.adapter.bind_selected(self.selected)
        self.clock = timing.OwnerClock(self.owner_scope, self.adapter, self.frames.append)
        self.udp = Mock(spec=asyncio.DatagramTransport)
        self.udp.get_extra_info.return_value = self.ap_endpoint
        self.udp.is_closing.return_value = False
        self.on_bind = None
        self.worker = None

    async def bind(self, factory, *, local_addr, family):
        self.worker = threading.current_thread()
        self.loop = asyncio.get_running_loop()
        self.assertEqual((local_addr, family), (self.ap_endpoint, socket.AF_INET))
        self.protocol = factory()
        self.udp.abort.side_effect = lambda: self.loop.call_soon(self.protocol.connection_lost, None)
        if self.on_bind:
            self.on_bind()
        return self.udp, self.protocol

    def start(self):
        self.assertEqual(self.clock.start(self.selected), self.ap_endpoint)
        self.assertIsNot(self.worker, threading.current_thread())

    def flush(self):
        self.clock._loop.call(asyncio.sleep(0), timeout=2)

    def reply(self, data, peer=None):
        self.loop.call_soon_threadsafe(self.protocol.datagram_received, data, peer or self.remote)

    def test_roundtrip_uses_verified_ap_and_one_selected_peer(self):
        self.assertFalse(self.clock.submit(request()))
        borrowed = self.adapter.loop
        self.start()
        with self.assertRaises(RuntimeError):
            self.clock.start(self.selected)
        self.owner_scope.controller_closed()
        self.assertTrue(self.clock.submit(request()))
        self.flush()
        self.udp.sendto.assert_called_once_with(request()[42:], self.remote)
        self.reply(answer(), self.wrong)
        self.reply(answer(), (self.remote[0], 51134))
        self.reply(answer()[:-1])
        self.reply(answer(STAMP[::-1]))
        self.flush()
        self.assertEqual(self.frames, [])
        self.reply(answer())
        self.reply(answer())
        self.flush()
        expected = timing.TimingLink()
        expected.request(request())
        self.assertEqual(self.frames, [expected.reply(51133, answer())])
        self.assertTrue(self.owner_scope.close())
        self.clock.close()
        self.udp.abort.assert_called_once()
        self.assertTrue(self.loop.is_closed())
        self.assertFalse(self.worker.is_alive())
        self.assertIs(self.adapter.loop, borrowed)
        self.assertFalse(self.clock.submit(request()))

    def test_real_inlet_serializes_one_reply_without_blocking_clock(self):
        stream = Stream()
        stream.release.clear()
        inlet = ProjectionInlet(self.owner_scope, stream)
        self.clock = timing.OwnerClock(self.owner_scope, self.adapter, inlet.send_clock)
        self.start()
        self.assertTrue(self.clock.submit(request()))
        self.flush()
        self.udp.sendto.assert_called_once_with(request()[42:], self.remote)
        self.reply(answer())
        try:
            self.assertTrue(stream.started.wait(1))
            self.flush()  # The AP worker is free while the inlet write is blocked.
        finally:
            stream.release.set()
        with inlet._state:
            self.assertTrue(inlet._state.wait_for(lambda: inlet._counts["clock_writes"] == 1, 2))
        expected = timing.TimingLink()
        expected.request(request())
        self.assertEqual(stream.sent, (74).to_bytes(4, "big") + expected.reply(51133, answer()))
        self.assertEqual(inlet.snapshot(), dict(clock_writes=1, controller_writes=0, inlet_errors=0))
        self.assertNotIn(self.worker, stream.writers)
        self.assertTrue(self.owner_scope.close())
        self.assertEqual((stream.shutdowns, stream.closed), (1, 1))
        self.assertFalse(self.worker.is_alive())

    def test_only_complete_guest_requests_on_the_original_route(self):
        self.start()
        frame = request()
        for invalid in (None, bytearray(frame), frame[:-1], frame + b"!", request(local=6021),
                        request(port=0), frame[:23] + b"\x06" + frame[24:],
                        frame[:26] + frame[30:34] + frame[26:30] + frame[34:]):
            self.assertFalse(self.clock.submit(invalid))
        self.assertTrue(self.clock.submit(frame))
        self.assertFalse(self.clock.submit(request(port=51134)))
        self.assertFalse(self.clock.submit(b"\x02" + frame[1:]))
        self.flush()
        self.udp.sendto.assert_called_once()

    def test_queue_bounded_while_worker_busy_and_revocation_discards_backlog(self):
        self.start()
        entered, release = threading.Event(), threading.Event()

        def hold():
            entered.set()
            release.wait(3)

        self.loop.call_soon_threadsafe(hold)
        try:
            self.assertTrue(entered.wait(1))
            for _ in range(8):
                self.assertTrue(self.clock.submit(request()))
            self.assertFalse(self.clock.submit(request()))
            self.owner_scope.revoke()
            self.assertFalse(self.clock.submit(request()))
        finally:
            release.set()
        self.assertTrue(self.owner_scope.close())
        self.udp.sendto.assert_not_called()
        self.assertFalse(self.worker.is_alive())

    def test_equal_but_distinct_selection_rejected_before_bind(self):
        with self.assertRaises(RuntimeError):
            self.clock.start(replace(self.selected))
        self.assertIsNone(self.worker)
        self.assertTrue(self.owner_scope.stopped.is_set())

    def test_receiver_must_belong_to_this_owner(self):
        foreign = self.owner()
        clock = timing.OwnerClock(foreign, self.adapter, self.fail)
        with self.assertRaises(RuntimeError):
            clock.start(self.selected)
        self.assertIsNone(self.worker)
        self.assertFalse(self.owner_scope.stopped.is_set())

    def test_tunnel_conflict_rejected(self):
        self.adapter.timing_tunnel = True
        with self.assertRaises(RuntimeError):
            self.clock.start(self.selected)
        self.assertIsNone(self.worker)

    def test_registration_failure_acquires_nothing(self):
        with patch.object(self.owner_scope, "add_cleanup", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.clock.start(self.selected)
        self.assertIsNone(self.worker)
        self.assertFalse(self.clock.submit(request()))

    def test_bind_failure_closes_loop_and_hides_private_error(self):
        def fail():
            raise OSError("private fixture error")

        self.on_bind = fail
        with self.assertRaisesRegex(RuntimeError, "^clock startup failed$"):
            self.clock.start(self.selected)
        self.assertFalse(self.worker.is_alive())
        self.assertTrue(self.loop.is_closed())
        self.assertTrue(self.owner_scope.close())

    def test_misbound_endpoint_rolls_back_before_reporting_readiness(self):
        self.udp.get_extra_info.return_value = self.local
        with self.assertRaises(RuntimeError):
            self.clock.start(self.selected)
        self.udp.abort.assert_called_once()
        self.assertFalse(self.worker.is_alive())
        self.assertFalse(self.clock.submit(request()))

    def test_owner_revoked_during_bind(self):
        self.on_bind = self.owner_scope.revoke
        with self.assertRaises(RuntimeError):
            self.clock.start(self.selected)
        self.assertTrue(self.owner_scope.close())
        self.udp.abort.assert_called_once()
        self.assertFalse(self.worker.is_alive())

    def test_ap_loss_checked_on_worker_before_send(self):
        self.start()
        self.ap_live = False
        self.assertTrue(self.clock.submit(request()))
        self.assertTrue(self.owner_scope.stopped.wait(2))
        self.assertTrue(self.owner_scope.close())
        self.udp.sendto.assert_not_called()

    def test_expired_selection_cannot_deliver_a_reply(self):
        self.start()
        self.assertTrue(self.clock.submit(request()))
        self.flush()
        self.now = self.selected.record.expires_at
        self.reply(answer())
        self.assertTrue(self.owner_scope.stopped.wait(2))
        self.assertTrue(self.owner_scope.close())
        self.assertEqual(self.frames, [])

    def test_failed_delivery_revokes_owner(self):
        self.clock = timing.OwnerClock(self.owner_scope, self.adapter, lambda _: False)
        self.start()
        self.assertTrue(self.clock.submit(request()))
        self.flush()
        self.reply(answer())
        self.assertTrue(self.owner_scope.stopped.wait(2))
        self.assertTrue(self.owner_scope.close())
        self.assertFalse(self.worker.is_alive())

    def test_async_sink_cannot_claim_a_synchronous_delivery(self):
        async def enqueue(frame):
            self.frames.append(frame)

        with self.assertRaises(TypeError):
            timing.OwnerClock(self.owner_scope, self.adapter, enqueue)
        self.clock = timing.OwnerClock(self.owner_scope, self.adapter, lambda frame: enqueue(frame))
        self.start()
        self.assertTrue(self.clock.submit(request()))
        self.flush()
        self.reply(answer())
        self.assertTrue(self.owner_scope.stopped.wait(2))
        self.assertTrue(self.owner_scope.close())
        self.assertEqual(self.frames, [])

    def test_silent_bridge_send_failure_revokes_even_without_more_traffic(self):
        self.udp.sendto.side_effect = OSError("private fixture error")
        self.start()
        self.assertTrue(self.clock.submit(request()))
        self.assertTrue(self.owner_scope.stopped.wait(2))
        self.assertTrue(self.owner_scope.close())
        self.assertFalse(self.worker.is_alive())

    def test_shutdown_failure_signaled_and_worker_joined(self):
        self.start()
        self.udp.abort.side_effect = OSError("private fixture error")
        self.assertFalse(self.owner_scope.close())
        self.assertIn("cleanup_error", self.events)
        self.assertFalse(self.worker.is_alive())
        self.assertTrue(self.loop.is_closed())


if __name__ == "__main__":
    unittest.main()
