"""In-memory WHPX QMP/teardown tests. No QEMU, sockets, or disk images."""

from collections import defaultdict
import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_pair_whpx as host


class PairTeardownTests(unittest.TestCase):
    """Drive main's two shutdown paths with no processes, files or sockets."""

    def setUp(self):
        argv = ["pair", "--base", ".", "--disks", ".", "--control", ".", "--display", "none",
                "--projection-link", "--receiver-link", "--", "run", "--rm", "--network", "none",
                "--duration", "1", "--session-seconds", "1", "--whpx-linux"]
        self.enterContext(patch.object(sys, "argv", argv))
        self.enterContext(patch.object(host, "print"))
        self.enterContext(patch.object(host, "checked", return_value=MagicMock()))
        self.enterContext(patch.object(host, "KERNEL", Mock()))
        self.enterContext(patch.object(host, "QEMU", Mock()))
        self.enterContext(patch.object(host, "_portable_windows_sha", return_value=host.QEMU_SHA))
        digest = self.enterContext(patch.object(host.hashlib, "sha256")).return_value
        digest.hexdigest.side_effect = [host.KERNEL_SHA, host.QEMU_SHA]
        self.command = self.enterContext(patch.object(host, "client_command"))
        self.enterContext(patch.object(host, "start_thread"))
        self.docker, self.linux = Mock(), Mock()
        self.docker.poll.return_value = self.linux.poll.return_value = None
        self.docker.wait.return_value = 0
        self.popen = self.enterContext(patch.object(host.subprocess, "Popen", side_effect=[self.docker, self.linux]))
        self.enterContext(patch.object(host.subprocess, "run"))
        self.stop = self.enterContext(patch.object(host, "stop"))
        self.qmp = self.enterContext(patch.object(host, "WhpxQmp")).return_value
        self.qmp.status = {"exit_code": 0}
        self.end = self.enterContext(patch.object(host, "end_linux", return_value=0))
        self.receiver, self.feed, self.peer = Mock(), Mock(), Mock()
        self.enterContext(patch.dict(sys.modules, {
            "a14_paired_receiver": SimpleNamespace(PairedReceiver=Mock(return_value=self.receiver)),
            "a14_projection_link": SimpleNamespace(BootFeed=Mock(return_value=self.feed)),
        }))
        listener = self.enterContext(patch.object(host.socket, "socket")).return_value
        # This socket is a mock on both hosts. The native constant exists only on Windows.
        if not hasattr(host.socket, "SO_EXCLUSIVEADDRUSE"):
            self.enterContext(patch.object(host.socket, "SO_EXCLUSIVEADDRUSE", -5, create=True))
        listener.__enter__.return_value.accept.return_value = self.peer, None
        events = self.enterContext(patch.object(host, "Queue")).return_value
        events.get.side_effect = ["GR86_DUALPAIR_RUN=/opt/out/qnx-linux-vmvga.abcdefgh",
                                  "GR86_DUALPAIR_WHPX_READY=1",
                                  "GR86_DUALPAIR_QNX_PROBE_EXIT=0", None]
        self.order = []
        for name, action in (("receiver", self.receiver.close), ("qmp", self.end),
                             ("peer", self.peer.close), ("feed", self.feed.close),
                             ("host", self.stop)):
            action.side_effect = self.record(name)

    def record(self, name, failure=None):
        def attempt(*args, **kwargs):
            self.order.append(name)
            if failure:
                raise failure
            return 0
        return attempt

    def test_receiver_failure_on_qnx_exit_cannot_skip_linux_or_retry_receiver(self):
        self.receiver.close.side_effect = self.record("receiver", RuntimeError("receiver failed"))
        with self.assertRaisesRegex(RuntimeError, "receiver failed"):
            host.main()
        self.assertEqual(self.order, ["receiver", "qmp", "peer", "feed", "host"])
        self.assertFalse(self.end.call_args.kwargs.get("cleanup", False))

    def test_connection_failure_retires_receiver_before_linux_even_on_close_error(self):
        self.feed.connect.side_effect = OSError("connection failed")
        self.receiver.close.side_effect = self.record("receiver", RuntimeError("receiver failed"))
        with self.assertRaisesRegex(RuntimeError, "receiver failed"):
            host.main()
        self.assertEqual(self.order, ["receiver", "qmp", "peer", "feed", "host"])
        self.assertTrue(self.end.call_args.kwargs["cleanup"])

    def test_linux_failure_is_chained_and_other_resources_still_close_once(self):
        self.receiver.close.side_effect = self.record("receiver", RuntimeError("receiver failed"))
        self.end.side_effect = self.record("qmp", OSError("linux failed"))
        with self.assertRaisesRegex(OSError, "linux failed") as caught:
            host.main()
        self.assertEqual(str(caught.exception.__context__), "receiver failed")
        self.assertEqual(self.order, ["receiver", "qmp", "peer", "feed", "host"])

    def test_later_peer_failure_keeps_receiver_error_and_finishes_cleanup(self):
        self.receiver.close.side_effect = self.record("receiver", RuntimeError("receiver failed"))
        self.peer.close.side_effect = self.record("peer", OSError("peer failed"))
        with self.assertRaisesRegex(OSError, "peer failed") as caught:
            host.main()
        self.assertEqual(str(caught.exception.__context__), "receiver failed")
        self.assertEqual(self.order, ["receiver", "qmp", "peer", "feed", "host"])

    def test_setup_failure_closes_receiver_even_without_linux(self):
        self.command.side_effect = ValueError("setup failed")
        with self.assertRaisesRegex(ValueError, "setup failed"):
            host.main()
        self.assertEqual(self.order, ["receiver", "feed", "host"])

    def prepare_projection(self, enabled=True):
        sys.argv[sys.argv.index("--display") + 1] = "gtk"
        flags = ["--hydra-card", "--hydra-uart", "--virtual-controller", "--mic2", "high",
                 "--bench-host", "compare-iap", "--two-acl", "--base-sha256", "b" * 64]
        if enabled:
            flags.append("--paired-projection")
        split = sys.argv.index("--")
        sys.argv[split:split] = flags
        self.pin = self.enterContext(patch.object(host, "_check_projection_base"))
        self.profile = self.enterContext(patch.object(host.json, "dump"))
        self.enterContext(patch.object(host.os, "environ", {}))
        self.make_projection, self.make_uart = Mock(), Mock()
        self.projection = self.make_projection.return_value
        self.enterContext(patch.dict(sys.modules, {
            "sdio_lab.whpx_runtime": SimpleNamespace(verify=Mock(return_value=Path("test-qemu"))),
            "a14_projection_session": SimpleNamespace(PairedProjection=self.make_projection),
            "radio_peer.runtime": SimpleNamespace(UartPeer=self.make_uart),
        }))
        self.command.return_value = ["test-qemu"]
        for name, action in (("child", self.projection.child_socket.close),
                             ("attach", self.projection.attach),
                             ("receiver.connect", self.receiver.connect),
                             ("feed.connect", self.feed.connect),
                             ("start", self.projection.start), ("projection", self.projection.close),
                             ("uart", self.make_uart.return_value.close)):
            action.side_effect = self.record(name)

    def test_physical_mode_declined_before_opening_resources(self):
        self.prepare_projection()
        with self.assertRaisesRegex(ValueError, "virtual endpoints"):
            host.main()
        self.popen.assert_not_called()
        self.make_projection.assert_not_called()

    def test_local_comparison_has_no_projection_owner_or_descriptor(self):
        self.prepare_projection(enabled=False)
        self.assertEqual(host.main(), 0)
        self.pin.assert_not_called()
        self.make_projection.assert_not_called()
        self.assertNotIn("projection_socket", self.make_uart.call_args.kwargs)
        self.assertIs(self.profile.call_args.args[0]["paired_projection"], False)


class StockDiskObservation(unittest.TestCase):
    def test_counts_only_and_distinct_roles(self):
        totals = dict(rd_bytes=512, wr_bytes=0, rd_operations=1, wr_operations=0)
        payload = [{"device": dev, "stats": {**totals, "path": "not a counter"}}
                   for dev in ("virtio0", "virtio1", "gr86_abc12345_src_disk",
                               "gr86_abc12345_dst_disk", "virtio2", "host-file")]
        self.assertEqual(host.update_io_totals(payload),
                         {k: totals for k in ("vda", "vdb", "usb_release", "usb_marker")})

    def test_absent_or_invalid_counts_are_unknown(self):
        self.assertEqual(host.update_io_totals(None), {})
        for value in (True, -1, 1 << 64, "0", None):
            stats = dict(rd_bytes=value, wr_bytes=0, rd_operations=0, wr_operations=0)
            self.assertEqual(host.update_io_totals([{"device": "virtio1", "stats": stats}]), {})


class WhpxShutdownTests(unittest.TestCase):
    def setUp(self):
        self.files = defaultdict(MagicMock)
        self.run = MagicMock()
        self.run.__truediv__.side_effect = self.files.__getitem__
        self.files["linux-whpx.ppm"].is_file.return_value = False
        self.output = Queue()
        self.writes = Queue()
        self.sent = []
        self.proc = Mock(returncode=None)
        self.proc.poll.side_effect = lambda: self.proc.returncode
        self.proc.stdout.readline.side_effect = lambda _: self.output.get()
        self.proc.stdin.write.side_effect = self.write
        self.qmp = host.WhpxQmp(self.proc)
        self.vga = self.enterContext(patch.object(host, "LinuxVgaObserver")).return_value
        self.enterContext(patch.object(host, "print"))
        self.addCleanup(self.finish)

    def finish(self):
        self.exit(1)
        self.qmp.stopping.set()
        for thread in (self.qmp.reader, self.qmp.writer):
            if thread:
                thread.join(1)
                self.assertFalse(thread.is_alive())

    def write(self, wire):
        message = json.loads(wire)
        op = message["execute"]
        self.assertEqual(message["id"], op)
        self.sent.append(op)
        self.writes.put(op)
        return len(wire)

    def incoming(self, message):
        self.output.put(json.dumps(message).encode("ascii") + b"\r\n")

    def response(self, op):
        self.incoming({"return": {}, "id": op})

    def next_op(self, expected):
        self.assertEqual(self.writes.get(timeout=2), expected)

    def start(self):
        self.qmp.start(self.run)
        self.incoming({"QMP": {}})
        self.next_op("qmp_capabilities")
        self.response("qmp_capabilities")
        self.next_op("screendump")

    def exit(self, code):
        self.proc.returncode = code
        self.output.put(b"")
        return code

    def shutdown(self, reason="host-qmp-quit"):
        self.incoming({"event": "SHUTDOWN", "data": {"guest": False, "reason": reason}})

    def end(self, *, code=0, result=0, cleanup=False):
        self.assertEqual(host.end_linux(self.qmp, self.run, cleanup=cleanup), result)
        saved = self.files["linux-qemu-shutdown.json"].write_text
        saved.assert_called_once()
        text = saved.call_args.args[0]
        self.assertNotIn("private-fixture", text)
        self.assertNotIn("filename", text)
        status = json.loads(text)
        self.assertEqual(status["request"], "cleanup" if cleanup else "qnx_exit")
        self.assertEqual(status["exit_code"], code)
        self.assertEqual(status["result"], result)
        self.assertTrue(status["writer_done"])
        marker = self.files["linux-qemu-exit.txt"].write_text
        if code is None:
            self.assertIsNone(status["exit_ms"])
            marker.assert_not_called()
        else:
            self.assertIsInstance(status["exit_ms"], int)
            marker.assert_called_once_with(f"{code}\n", encoding="ascii")
        return status

    def test_private_comparison_uses_only_post_pair_requests(self):
        self.qmp = host.WhpxQmp(self.proc, virtual_controller=True, manual_compare=True)
        serving = threading.Event()

        def wait(timeout):
            self.next_op("quit")
            self.shutdown()
            self.response("quit")
            return self.exit(0)

        self.proc.wait.side_effect = wait
        with patch.object(host, "observe") as normal, patch("a14_post_pair_frame.serve",
                side_effect=lambda *_: serving.set()) as private:
            self.qmp.start(self.run)
            self.incoming({"QMP": {}})
            self.next_op("qmp_capabilities")
            self.response("qmp_capabilities")
            self.assertTrue(serving.wait(2))
            self.end()
            normal.assert_not_called()
            private.assert_called_once_with(self.qmp, self.run)
            self.assertEqual(self.sent, ["qmp_capabilities", "quit"])

    def test_inflight_scanout_finishes_then_quit_reader_drains_after_shutdown(self):
        self.start()

        def wait(timeout):
            self.assertTrue(self.qmp.stopping.is_set())
            self.assertTrue(self.writes.empty())
            self.response("screendump")
            self.next_op("quit")
            self.shutdown()
            self.response("quit")
            return self.exit(0)

        self.proc.wait.side_effect = wait
        status = self.end()
        self.assertEqual(status["pending_at_request"], "screendump")
        self.assertEqual(status["quit_reply"], "ok")
        self.assertEqual(status["shutdown_reason"], "host-qmp-quit")
        self.assertFalse(status["shutdown_guest"])
        self.assertTrue(status["reader_drained"])
        for field in ("request_ms", "quit_sent_ms", "shutdown_ms", "quit_reply_ms", "reader_end_ms"):
            self.assertIsInstance(status[field], int)
        self.assertEqual(self.sent, ["qmp_capabilities", "screendump", "quit"])
        self.vga.record.assert_not_called()
        self.proc.terminate.assert_not_called()

    def test_outstanding_input_ack_is_not_quit_reply_and_release_is_suppressed(self):
        def input_only(qmp, *_args):
            self.assertTrue(host.settings_button(qmp, True))
            self.assertIsNone(host.settings_button(qmp, False))

        def wait(timeout):
            self.response("input-send-event")
            self.next_op("quit")
            # QEMU can close the channel without a final quit response.
            return self.exit(0)

        with patch.object(host, "observe", side_effect=input_only):
            self.qmp.start(self.run)
            self.incoming({"QMP": {}})
            self.next_op("qmp_capabilities")
            self.response("qmp_capabilities")
            self.next_op("input-send-event")
            self.proc.wait.side_effect = wait
            status = self.end()
        self.assertEqual(status["pending_at_request"], "input-send-event")
        self.assertEqual(status["quit_reply"], "unknown")
        self.assertIsNone(status["quit_reply_ms"])
        self.assertEqual(status["fallback"], "none")
        self.assertEqual(self.sent, ["qmp_capabilities", "input-send-event", "quit"])

    def test_already_exited_guest_keeps_its_error_and_scrubs_unknown_reason(self):
        self.start()
        self.shutdown("private-fixture")
        self.exit(7)
        self.qmp.note_exit()
        first = self.qmp.status["exit_ms"]
        status = self.end(code=7, result=7)
        self.assertEqual(status["exit_ms"], first)
        self.assertTrue(status["already_exited"])
        self.assertIsNotNone(status["shutdown_ms"])
        self.assertEqual(status["shutdown_reason"], "unknown")
        self.assertNotIn("quit", self.sent)
        self.proc.wait.assert_not_called()
        self.proc.terminate.assert_not_called()

    def test_shutdown_event_before_request_needs_no_duplicate_quit(self):
        self.start()
        self.shutdown("host-ui")
        self.assertTrue(self.qmp.stopping.wait(2))
        self.proc.wait.side_effect = lambda timeout: self.exit(0)
        status = self.end()
        self.assertEqual(status["shutdown_reason"], "host-ui")
        self.assertIsNone(status["quit_sent_ms"])
        self.assertNotIn("quit", self.sent)

    def test_early_shutdown_negotiates_only_what_quit_needs(self):
        self.qmp.start(self.run)

        def wait(timeout):
            self.incoming({"QMP": {}})
            self.next_op("qmp_capabilities")
            self.response("qmp_capabilities")
            self.next_op("quit")
            self.response("quit")
            return self.exit(0)

        self.proc.wait.side_effect = wait
        status = self.end(cleanup=True)
        self.assertEqual(self.sent, ["qmp_capabilities", "quit"])
        self.assertEqual(status["quit_reply"], "ok")

    def test_normal_tablet_press_and_release_resume_scanout(self):
        serial = self.files["linux-serial.log"]
        serial.stat.return_value.st_size = 0
        stream = serial.open.return_value.__enter__.return_value
        stream.seek.return_value = 0
        stream.read.return_value = b"GR86_TABLET_PRESS touch=1 surface=1"

        def wait(timeout):
            self.response("screendump")
            self.next_op("quit")
            self.response("quit")
            return self.exit(0)

        self.proc.wait.side_effect = wait
        with patch.object(host, "home_settings_available", return_value=True):
            self.qmp.start(self.run, probe="home")
            self.incoming({"QMP": {}})
            for op in ("qmp_capabilities", "screendump", "input-send-event", "input-send-event"):
                self.next_op(op)
                self.response(op)
            self.next_op("screendump")
            self.assertEqual(self.end()["quit_reply"], "ok")
        actions = [json.loads(c.args[0])["arguments"]["events"][-1]["data"]["down"]
                   for c in self.proc.stdin.write.call_args_list
                   if json.loads(c.args[0])["execute"] == "input-send-event"]
        self.assertEqual(actions, [True, False])

    def test_broken_quit_pipe_keeps_native_exit_status(self):
        self.start()
        attempted = threading.Event()

        def broken(_wire):
            attempted.set()
            raise BrokenPipeError("private-fixture")

        def wait(timeout):
            self.response("screendump")
            self.assertTrue(attempted.wait(2))
            return self.exit(1)

        self.proc.stdin.write.side_effect = broken
        self.proc.wait.side_effect = wait
        status = self.end(code=1, result=1)
        self.assertTrue(status["quit_write_error"])
        self.assertIsNone(status["quit_sent_ms"])
        self.assertEqual(status["fallback"], "none")
        self.proc.terminate.assert_not_called()

    def test_idle_cadence_is_interrupted_on_stop(self):
        self.start()
        sampled = threading.Event()
        self.vga.record.side_effect = lambda *_: sampled.set()
        self.response("screendump")
        self.assertTrue(sampled.wait(2))

        def wait(timeout):
            self.assertEqual(self.writes.get(timeout=1), "quit")
            self.shutdown()
            self.response("quit")
            return self.exit(0)

        self.proc.wait.side_effect = wait
        status = self.end()
        self.assertIsNone(status["pending_at_request"])
        self.assertEqual(self.sent.count("screendump"), 1)

    def test_local_observer_failure_still_leaves_quit_available(self):
        self.start()
        failed = threading.Event()

        def fail(*_args):
            failed.set()
            raise OSError("private-fixture")

        self.vga.record.side_effect = fail
        self.response("screendump")
        self.assertTrue(failed.wait(2))

        def wait(timeout):
            self.next_op("quit")
            self.response("quit")
            return self.exit(0)

        self.proc.wait.side_effect = wait
        self.assertTrue(self.end()["observation_error"])

    def test_fallback_fails_even_if_child_exit_is_zero(self):
        self.start()

        def wait(timeout):
            if not self.proc.terminate.called:
                self.response("screendump")
                self.next_op("quit")
                self.incoming({"id": "quit", "error": {"desc": "private-fixture"}})
                raise subprocess.TimeoutExpired("mock", timeout)
            return self.exit(0)

        self.proc.wait.side_effect = wait
        status = self.end(result=1)
        self.assertEqual(status["quit_reply"], "error")
        self.assertEqual(status["fallback"], "terminate")
        self.assertIsInstance(status["terminate_ms"], int)
        self.assertIsNone(status["kill_ms"])
        self.proc.kill.assert_not_called()

    def test_stalled_screen_escalates_with_finite_budget_and_real_exit_code(self):
        self.start()

        def wait(timeout):
            if not self.proc.kill.called:
                raise subprocess.TimeoutExpired("mock", timeout)
            return self.exit(9)

        self.proc.wait.side_effect = wait
        status = self.end(code=9, result=9)
        self.assertEqual(status["pending_at_fallback"], "screendump")
        self.assertEqual(status["fallback"], "kill")
        self.assertIsNotNone(status["kill_ms"])
        self.assertNotIn("quit", self.sent)
        self.assertEqual(self.proc.wait.call_args_list,
                         [call(timeout=8), call(timeout=2), call(timeout=2)])

    def test_unconfirmed_exit_cannot_publish_completion(self):
        self.qmp.start(self.run)
        self.output.put(b"")
        self.proc.wait.side_effect = subprocess.TimeoutExpired("mock", 1)
        self.proc.terminate.side_effect = OSError("private-fixture")
        status = self.end(code=None, result=1, cleanup=True)
        self.assertTrue(status["terminate_error"])
        self.assertEqual(status["fallback"], "kill")


if __name__ == "__main__":
    unittest.main()
