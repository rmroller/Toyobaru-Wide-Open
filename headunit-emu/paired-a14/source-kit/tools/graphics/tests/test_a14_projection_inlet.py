"""Offline QEMU inlet tests with synthetic frames and in-memory streams."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import BytesIO, StringIO
import socket
import struct
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from .test_a14_projection_owner import OwnerFixture
else:
    from test_a14_projection_owner import OwnerFixture
import a14_projection_inlet as inlet
from a14_projection_link import GUEST_IP, HOST_IP, SOURCE_MAC, read_frame
from a14_timing_link import TimingLink, REQUEST, RESPONSE
from controller_answer import MeasuredAlias, encode_answer


class Stream:
    family = socket.AF_INET
    type = socket.SOCK_STREAM
    local = ("127.0.0.1", 45100)
    peer = ("127.0.0.1", 45101)

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.release.set()
        self.closed = self.shutdowns = 0
        self.sent = bytearray()
        self.writers, self.timeouts = [], []
        self.timeout = None
        self.on_send = lambda: None

    def getsockname(self):
        return self.local

    def getpeername(self):
        return self.peer

    def settimeout(self, value):
        self.timeouts.append(value)
        self.timeout = value

    def gettimeout(self):
        return self.timeout

    def sendall(self, data):
        self.writers.append(threading.current_thread())
        self.started.set()
        if not self.release.wait(3) or self.shutdowns:
            raise OSError("private interrupted stream")
        self.on_send()
        self.sent.extend(data)

    def shutdown(self, how):
        if how != socket.SHUT_RDWR:
            raise AssertionError
        self.shutdowns += 1
        self.release.set()

    def close(self):
        self.closed += 1


def clock_reply(local=6020):
    link = TimingLink(check_port=None if local == 6020 else 51010)
    ip = struct.pack("!BBHHHBBH", 0x45, 0, 60, 1, 0x4000, 64, 17, 0) + GUEST_IP + HOST_IP
    udp = struct.pack("!4H", local, 51010, 40, 0)
    stamp = bytes(range(8))
    packet = (b"\x52\x55" + HOST_IP + SOURCE_MAC + b"\x08\x00" + ip + udp
              + REQUEST + bytes(20) + stamp)
    port, _ = link.request(packet)
    return link.reply(port, RESPONSE + bytes(4) + stamp + bytes(range(16)))


class BrowseTests(unittest.TestCase):
    def test_idle_question_only_and_mode_restored(self):
        question = (struct.pack("!6H", 0, 0, 1, 0, 0, 0)
                    + b"\x08_airplay\x04_tcp\x05local\x00" + struct.pack("!HH", 12, 1))
        for prior in (None, 0.0, 0.03, 2.0):
            stream = Stream()
            stream.timeout = prior
            self.assertIsNone(inlet.refresh_idle(stream))
            self.assertEqual(stream.gettimeout(), prior)
            self.assertEqual(stream.timeouts, [min(prior or 0.25, 0.25), prior])
            self.assertEqual(len(stream.writers), 1)
            self.assertFalse(stream.closed or stream.shutdowns)
            data = BytesIO(stream.sent)
            frame = read_frame(data)
            self.assertIsNone(read_frame(data))
            self.assertEqual(frame[:12], inlet.MULTICAST_MAC + inlet.BRIDGE_MAC)
            self.assertEqual(frame[26:34], HOST_IP + b"\xe0\x00\x00\xfb")
            self.assertEqual(frame[34:38], struct.pack("!HH", 5353, 5353))
            self.assertTrue(inlet._udp(frame, b"\xe0\x00\x00\xfb", 255))
            self.assertEqual(frame[42:], question)
            self.assertFalse(inlet._clock_reply(frame) or inlet._controller_answer(frame))

    def test_idle_rejects_bad_endpoints_and_no_arbitrary_input(self):
        for field, value in (("local", ("0.0.0.0", 1)), ("peer", ("127.0.0.2", 10)),
                             ("peer", ("127.0.0.1", 0)), ("type", socket.SOCK_DGRAM)):
            stream = Stream()
            setattr(stream, field, value)
            with self.assertRaises(ValueError):
                inlet.refresh_idle(stream)
            self.assertFalse(stream.sent or stream.timeouts)
        with self.assertRaises(TypeError):
            inlet.refresh_idle(Stream(), b"other")

    def test_idle_failure_and_endpoint_change_restore_prior_timeout(self):
        for mode in ("timeout", "partial", "changed"):
            stream = Stream()
            stream.timeout = 1.0
            if mode == "timeout":
                def timeout():
                    raise TimeoutError
                stream.on_send = timeout
            elif mode == "partial":
                stream.sendall = lambda data: 1
            else:
                peers = iter((stream.peer, ("127.0.0.1", 45502)))
                stream.getpeername = lambda: next(peers)
            with self.assertRaises((TimeoutError, RuntimeError)):
                inlet.refresh_idle(stream)
            self.assertEqual(stream.gettimeout(), 1.0)
            self.assertFalse(stream.closed or stream.sent)


class InletTests(OwnerFixture):
    def setUp(self):
        super().setUp()
        self.clock = clock_reply()
        self.record = replace(self.selected.record, instance="Fíx\\.ture._carplay-ctrl._tcp.local",
                              txt_items=(b"id=02:00:00:00:00:11", b"data=\xff\x80"))
        self.route = MeasuredAlias(self.record.target, self.record.ipv4, self.record.port,
                                   "192.0.2.11", 19701, 8, self.now, "fixture")
        self.answer = self.encode()

    def encode(self, **route):
        return encode_answer(self.record, self.binding, replace(self.route, **route), now=self.now)

    def open_inlet(self):
        self.session, self.stream = self.owner(), Stream()
        self.writer = inlet.ProjectionInlet(self.session, self.stream)

    def announce(self, check=lambda: None, *, deadline=None, frame=None):
        return self.writer.send_controller(self.answer if frame is None else frame, check=check,
                                           deadline=time.monotonic()+2 if deadline is None else deadline)

    def test_active_browse_uses_the_writer_and_never_counts_as_delivery(self):
        self.open_inlet()
        idle = Stream()
        inlet.refresh_idle(idle)
        self.stream.release.clear()
        self.assertTrue(self.writer.refresh())
        self.assertTrue(self.stream.started.wait(1))
        self.assertFalse(self.writer.refresh())
        self.writer.send_clock(self.clock)
        self.stream.release.set()
        self.announce()
        self.assertEqual(len(set(self.stream.writers)), 1)
        self.assertNotIn(threading.current_thread(), self.stream.writers)
        data = BytesIO(self.stream.sent)
        self.assertEqual(read_frame(data), read_frame(BytesIO(idle.sent)))
        self.assertEqual(read_frame(data), self.clock)
        self.assertEqual(read_frame(data), self.answer)
        self.assertIsNone(read_frame(data))
        self.assertEqual(self.writer.snapshot(), dict(controller_writes=1, clock_writes=1, inlet_errors=0))
        self.assertTrue(self.session.close())
        self.assertFalse(self.writer.refresh())

    def test_browse_yields_to_clocks_and_controller_before_dispatch(self):
        for clock in (False, True):
            self.open_inlet()
            # The writer cannot pop the pending item until this lock is released.
            with self.writer._state:
                self.assertTrue(self.writer.refresh())
                self.assertFalse(self.writer.refresh())
                if clock:
                    self.writer.send_clock(self.clock)
                    self.assertFalse(self.writer.refresh())
                self.announce()
            data = BytesIO(self.stream.sent)
            if clock:
                self.assertEqual(read_frame(data), self.clock)
            self.assertEqual(read_frame(data), self.answer)
            self.assertIsNone(read_frame(data))
            self.assertTrue(self.session.close())

    def test_browse_yields_to_a_clock_during_setup(self):
        self.open_inlet()
        settimeout = self.stream.settimeout

        def insert_clock(value):
            settimeout(value)
            if len(self.stream.timeouts) == 1:
                self.writer.send_clock(self.clock)

        self.stream.settimeout = insert_clock
        self.assertTrue(self.writer.refresh())
        self.assertTrue(self.stream.started.wait(1))
        self.announce()
        data = BytesIO(self.stream.sent)
        self.assertEqual(read_frame(data), self.clock)
        self.assertEqual(read_frame(data), self.answer)
        self.assertIsNone(read_frame(data))

    def test_active_browse_does_not_write_on_a_changed_stream(self):
        self.open_inlet()
        self.stream.peer = ("127.0.0.1", 45502)
        self.assertTrue(self.writer.refresh())
        self.assertTrue(self.session.stopped.wait(1))
        self.assertEqual(self.writer.snapshot(), dict(controller_writes=0, clock_writes=0, inlet_errors=1))
        self.assertFalse(self.stream.writers)

    def test_active_browse_timeout_retires_the_possibly_partial_stream(self):
        self.open_inlet()

        def timeout():
            raise TimeoutError

        self.stream.on_send = timeout
        self.assertTrue(self.writer.refresh())
        self.assertTrue(self.session.stopped.wait(1))
        self.assertTrue(self.session.close())
        self.assertFalse(self.writer.refresh())
        self.assertEqual(self.stream.closed, 1)
        self.assertEqual(self.writer.snapshot(), dict(controller_writes=0, clock_writes=0, inlet_errors=1))

    def test_clock_then_one_announcement_are_serialized_and_framed(self):
        self.open_inlet()
        self.stream.release.clear()
        self.writer.send_clock(self.clock)
        self.assertTrue(self.stream.started.wait(1))
        checked = []
        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(self.announce, lambda: checked.append(len(self.stream.sent)))
            with self.writer._state:
                self.assertTrue(self.writer._state.wait_for(lambda: self.writer._claimed, 1))
            self.assertFalse(checked or task.done())
            self.stream.release.set()
            self.assertIsNone(task.result(1))
        self.assertEqual(checked, [4 + len(self.clock)])
        with self.assertRaises(RuntimeError):
            self.announce()
        self.assertFalse(self.session.stopped.is_set())
        self.assertEqual(len(set(self.stream.writers)), 1)
        self.assertNotIn(threading.current_thread(), self.stream.writers)
        self.assertTrue(all(0 < v <= 3 for v in self.stream.timeouts))
        data = BytesIO(self.stream.sent)
        self.assertTrue(read_frame(data) == self.clock)
        self.assertTrue(read_frame(data) == self.answer)
        self.assertIsNone(read_frame(data))
        self.assertEqual(self.writer.snapshot(), dict(controller_writes=1, clock_writes=1, inlet_errors=0))
        self.assertTrue(self.session.close())
        self.writer.close()
        self.assertEqual((self.stream.shutdowns, self.stream.closed), (1, 1))

    def test_never_accept_an_unowned_or_changed_stream(self):
        for attr, value in (("local", ("0.0.0.0", 45000)), ("peer", ("127.0.0.2", 45000)),
                            ("peer", ("127.0.0.1", True)), ("peer", ()), ("type", socket.SOCK_DGRAM)):
            owner, stream = self.owner(), Stream()
            setattr(stream, attr, value)
            with self.assertRaises(RuntimeError):
                inlet.ProjectionInlet(owner, stream)
            self.assertTrue(owner.stopped.is_set())
            self.assertEqual(stream.closed, 1)
        self.open_inlet()
        with self.assertRaises(RuntimeError):
            self.announce(lambda: setattr(self.stream, "peer", ("127.0.0.1", 45501)))
        self.assertFalse(self.stream.writers)

    def test_failed_registration_owns_cleanup(self):
        owner, stream = self.owner(), Stream()
        with patch.object(owner, "add_cleanup", side_effect=RuntimeError("private")):
            with self.assertRaisesRegex(RuntimeError, "^projection inlet unavailable$"):
                inlet.ProjectionInlet(owner, stream)
        self.assertTrue(owner.stopped.is_set())
        self.assertEqual((stream.shutdowns, stream.closed), (1, 1))

    def test_only_application_replies_and_fixed_virtual_alias(self):
        for frame in (self.answer, self.clock[:-1], self.clock + b"\0", bytearray(self.clock),
                      clock_reply(51011), self.clock[:42] + REQUEST + self.clock[46:],
                      self.clock[:-1] + b"\0", bytes(6) + self.clock[6:]):
            self.open_inlet()
            with self.assertRaises(RuntimeError):
                self.writer.send_clock(frame)
            self.assertTrue(self.session.stopped.is_set())
            self.assertFalse(self.stream.writers)
        for frame in (self.clock, self.answer[:-1], self.answer + b"\0", bytearray(self.answer),
                      self.encode(guest_port=19700), self.encode(guest_ipv4="192.0.2.12")):
            self.open_inlet()
            with self.assertRaises(RuntimeError):
                self.announce(frame=frame)
            self.assertTrue(self.session.stopped.is_set())
            self.assertFalse(self.stream.writers)

    def test_bad_guard_and_send_errors_are_terminal_and_private(self):
        async def coroutine():
            pass

        def fail():
            raise OSError("private error")

        output = StringIO()
        with redirect_stderr(output), redirect_stdout(output):
            for guard in (coroutine, lambda: False, lambda: iter(()), fail, None, lambda: self.session.revoke()):
                self.open_inlet()
                with self.assertRaises(RuntimeError):
                    self.announce(guard)
                self.assertFalse(self.stream.writers or self.stream.timeouts)
                self.assertTrue(self.session.stopped.is_set())
            self.open_inlet()
            self.stream.on_send = fail
            with self.assertRaises(RuntimeError) as failure:
                self.announce()
            self.assertTrue(self.session.close())
        public = output.getvalue() + str(failure.exception) + repr(self.events) + repr(self.writer.snapshot())
        for item in ("private", self.record.target, self.record.instance, self.binding.selected_bluetooth):
            self.assertNotIn(item, public)
        self.assertEqual(self.writer.snapshot(), dict(controller_writes=0, clock_writes=0, inlet_errors=1))
        self.assertEqual(self.stream.closed, 1)

    def test_deadline_before_during_and_after_write(self):
        for value in (float("nan"), float("inf"), True, "invalid"):
            self.open_inlet()
            with self.assertRaises(RuntimeError):
                self.announce(deadline=value)
            self.assertFalse(self.stream.writers)
        for phase in ("expired", "guard", "send"):
            self.open_inlet()
            stamp = [100.0]

            def advance():
                stamp[0] = 101.0

            if phase == "send":
                self.stream.on_send = advance
            if phase == "expired":
                advance()
            with patch.object(inlet, "time", SimpleNamespace(monotonic=lambda: stamp[0])):
                with self.assertRaises(TimeoutError):
                    self.announce(advance if phase == "guard" else lambda: None, deadline=101)
            self.assertEqual(bool(self.stream.writers), phase == "send")
            self.assertEqual(self.writer.snapshot()["controller_writes"], 0)
            self.assertTrue(self.session.stopped.is_set())

    def test_deadline_in_queue_stops_pending_controller_and_blocked_clock(self):
        self.open_inlet()
        self.stream.release.clear()
        self.writer.send_clock(self.clock)
        self.assertTrue(self.stream.started.wait(1))
        checked = []
        with self.assertRaises(TimeoutError):
            self.announce(lambda: checked.append(True), deadline=time.monotonic()+0.05)
        self.assertTrue(self.session.stopped.is_set())
        self.assertTrue(self.session.close())
        self.assertFalse(checked or self.stream.sent)
        self.assertEqual(len(self.stream.writers), 1)

    def test_controller_send_timeout_interrupts_and_retires_the_stream(self):
        self.open_inlet()
        self.stream.release.clear()
        start = time.monotonic()
        deadline = start + 0.1
        with self.assertRaises(TimeoutError):
            self.announce(deadline=deadline)
        self.assertTrue(self.session.stopped.is_set())
        self.assertTrue(self.session.close())
        self.assertEqual(len(self.stream.timeouts), 1)
        self.assertTrue(0 < self.stream.timeouts[0] <= deadline - start)
        self.assertFalse(self.stream.sent)
        self.assertEqual(self.stream.closed, 1)

    def test_clock_backpressure_cancels_a_blocked_write_without_draining(self):
        self.open_inlet()
        self.stream.release.clear()
        self.writer.send_clock(self.clock)
        self.assertTrue(self.stream.started.wait(1))
        for _ in range(inlet._QUEUE_LIMIT):
            self.writer.send_clock(self.clock)
        with self.assertRaises(RuntimeError):
            self.writer.send_clock(self.clock)
        self.assertTrue(self.session.stopped.is_set())
        self.assertTrue(self.session.close())
        self.assertEqual(len(self.stream.writers), 1)
        self.assertFalse(self.stream.sent)
        self.assertEqual(self.writer.snapshot()["clock_writes"], 0)
        with self.assertRaises(RuntimeError):
            self.writer.send_clock(self.clock)

    def test_clock_rechecks_the_owner_on_the_writer(self):
        self.open_inlet()
        self.approved = False
        self.writer.send_clock(self.clock)
        self.assertTrue(self.session.stopped.wait(1))
        self.assertTrue(self.session.close())
        self.assertFalse(self.stream.writers)

    def test_clock_failure_stops_owner_after_controller_success(self):
        self.open_inlet()
        self.announce()
        self.session.controller_closed()

        def fail():
            raise TimeoutError("private timing failure")

        self.stream.on_send = fail
        self.writer.send_clock(self.clock)
        self.assertTrue(self.session.stopped.wait(1))
        self.assertTrue(self.session.close())
        self.assertEqual(self.writer.snapshot(), dict(controller_writes=1, clock_writes=0, inlet_errors=1))
        self.assertEqual(self.stream.closed, 1)

    def test_lingering_close_is_bounded_and_never_repeated(self):
        self.open_inlet()
        resume = threading.Event()

        def linger():
            self.stream.closed += 1
            resume.wait(3)

        self.stream.close = linger
        try:
            with patch.object(inlet, "_STOP_TIMEOUT", 0.05):
                with self.assertRaisesRegex(RuntimeError, "^projection inlet shutdown incomplete$"):
                    self.writer.close()
        finally:
            resume.set()
        self.writer.close()
        self.assertTrue(self.session.close())
        self.assertEqual((self.stream.shutdowns, self.stream.closed), (1, 1))

    def test_close_is_bounded_even_when_a_guard_is_stuck(self):
        self.open_inlet()
        entered, resume = threading.Event(), threading.Event()

        def stall():
            entered.set()
            resume.wait(3)

        with ThreadPoolExecutor(1) as pool, patch.object(inlet, "_STOP_TIMEOUT", 0.02):
            task = pool.submit(self.announce, stall)
            try:
                self.assertTrue(entered.wait(1))
                self.session.revoke()
                self.assertFalse(self.session.close())
                self.assertIn("cleanup_error", self.events)
                with self.assertRaises(RuntimeError):
                    task.result(1)
            finally:
                resume.set()
        self.writer.close()
        self.assertFalse(self.stream.writers)
        self.assertEqual(self.stream.closed, 1)


if __name__ == "__main__":
    unittest.main()
