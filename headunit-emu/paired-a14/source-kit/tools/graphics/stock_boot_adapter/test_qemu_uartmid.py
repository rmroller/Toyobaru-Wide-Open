"""Only Unix socket pairs, no connection to real USB, radio or serial devices."""
import json
from pathlib import Path
import socket
import tempfile
import unittest

if __package__:
    from .qemu_uartmid import QemuUartMid, _READY
    from .uartmid_peer import UartMidTxDecoder
else:
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from stock_boot_adapter.qemu_uartmid import QemuUartMid, _READY
    from stock_boot_adapter.uartmid_peer import UartMidTxDecoder


def path_line(name, err=0):
    return b"GR86_TRACE_PATH t=33 errno=%d %s\r\r\n" % (err, name)


def confirmation(first_param=0, event=0):
    # Independent reflected CRC, without the production lookup table.
    body = bytes([255, 3, 0x90, event, first_param] + [0] * 7 + [1, 2])
    crc = 0xffff
    for value in body:
        crc ^= value
        for _ in range(8):
            crc = (crc >> 1) ^ (0x8408 if crc & 1 else 0)
    wire = body + (crc ^ 0xffff).to_bytes(2, "little")
    return b"\x7e" + wire.replace(b"\x7d", b"\x7d\x5d").replace(b"\x7e", b"\x7d\x5e") + b"\x7e"


@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "The QEMU harness uses Linux Unix pairs")
class PrivatePeerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[3] / "tmp")
        self.addCleanup(self.temp.cleanup)

    def open_pair(self, enabled, ack=False, power=False, rtc=False):
        peer = QemuUartMid(Path(self.temp.name), enabled, ack, power, model_rtc=rtc)
        peer.child.setblocking(False)
        self.addCleanup(peer.rx.close)
        self.addCleanup(peer.child.close)
        self.assertEqual(peer.child.family, socket.AF_UNIX)
        return peer

    def test_clock_requires_both_driver_nodes_on_one_observer(self):
        peer = self.open_pair(True, rtc=True)
        def rx(name, error=0):
            return path_line(name, error).replace(b"TRACE_PATH", b"TRACE_RX_PATH")
        peer.observe_console(path_line(b"/dev/uart0") + rx(b"/dev/ser2") + rx(b"/dev/uart0", 260))
        self.assertFalse(peer.rtc_attempted)
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.observe_console(rx(b"/dev/uart0")[:-1])
        self.assertFalse(peer.rtc_attempted)
        peer.observe_console(b"\n")
        frame = peer.child.recv(1024)
        self.assertTrue(peer.rtc_sent)
        self.assertTrue(frame.startswith(b"\x7e\xff\x03\x30\x01"))
        self.assertTrue(frame.endswith(b"\x7e"))
        self.assertFalse(peer.attempted)
        peer.observe_console(rx(b"/dev/uart0") + rx(b"/dev/ser2"))
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)

    def test_clock_default_is_off(self):
        peer = self.open_pair(True)
        for name in (b"/dev/ser2", b"/dev/uart0"):
            peer.observe_console(path_line(name).replace(b"TRACE_PATH", b"TRACE_RX_PATH"))
        self.assertFalse(peer.rtc_attempted)
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        with self.assertRaises(ValueError):
            self.open_pair(False, rtc=True)

    def test_event_loop_observer_ignores_unrelated_and_timed_out_stats(self):
        peer = self.open_pair(True)
        def power(name, err=0):
            return path_line(name, err).replace(b"TRACE_PATH", b"TRACE_POWER_PATH")
        peer.observe_console(b"".join(map(power, sorted(_READY))))
        queue = b"/dev/mqueue/prcm_mq"
        peer.observe_console(power(queue, 260))
        peer.observe_console(b"".join(map(path_line, sorted(_READY))) + path_line(queue))
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.observe_console(power(queue))
        self.assertTrue(peer.child.recv(1024))
        self.assertEqual(len(peer.ready), len(_READY) + 1)
        peer.observe_console(power(queue))
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)

    def test_reader_marker_requires_all_paths_in_same_profile(self):
        peer = self.open_pair(True)
        events = b"".join(path_line(p) for p in sorted(_READY) + [b"/dev/mqueue/prcm_mq"])
        peer.observe_console(events.replace(b"TRACE_PATH", b"TRACE_RX_PATH"))
        peer.observe_console(events)
        peer.observe_console(b"echo GR86_TRACE_RX_READY=1\r\nGR86_TRACE_RX_READY=0\r\n")
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.observe_console(b"GR86_TRACE_RX_READY=1\r\r\n")
        self.assertEqual(peer.child.recv(1024)[4], 0x20)

    def test_receiver_resampling_stops_at_confirmation(self):
        peer = self.open_pair(True, ack=True)
        events = b"".join(path_line(p) for p in sorted(_READY) + [b"/dev/mqueue/prcm_mq"])
        peer.observe_console(events.replace(b"TRACE_PATH", b"TRACE_RX_PATH"))
        def waiting(tick):
            peer.observe_console(b"GR86_TRACE_RX_WAITING t=%d\r\n" % tick)
        waiting(38)
        self.assertEqual(peer.child.recv(1024)[4], 0x20)
        waiting(38)
        waiting(37)
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        waiting(39)
        self.assertEqual(peer.child.recv(1024)[4], 0x20)
        peer.write(confirmation())
        self.assertEqual(peer.child.recv(1024)[4], 0x23)
        waiting(40)
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        self.assertEqual(peer.requests, 2)

    def test_passive_no_output(self):
        peer = self.open_pair(False)
        peer.observe_console(b"".join(map(path_line, _READY)))
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.child.sendall(b"\x7e\xff\x03abc\x09\x47\x7e")
        peer.finish()
        self.assertEqual(json.loads(peer.report.read_text())["valid_frames"], 1)
        self.assertNotIn("abc", peer.report.read_text())

    def test_accessory_model_responds_to_distinct_stock_messages(self):
        peer = self.open_pair(True, ack=True, power=True)
        peer.observe_console(b"".join(map(path_line, sorted(_READY))))
        self.assertEqual(peer.child.recv(1024)[4], 0x20)
        peer.write(confirmation(event=3))  # Can't precede confirmation.
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.write(confirmation())
        power = peer.child.recv(1024)
        self.assertEqual(power[4:7], bytes([0x21, 0, 4]))
        check = UartMidTxDecoder()
        check.feed(power)
        self.assertEqual(check.finish()["length_10"], 1)
        peer.write(confirmation(event=1))
        self.assertEqual(peer.decoder.snapshot()["power_state_confirmation_candidate"], 1)
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.write(confirmation(event=3))
        self.assertEqual(peer.child.recv(1024)[4], 0x23)
        peer.write(confirmation(event=3))
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)

    def test_ack_requires_an_outstanding_request_and_valid_echo(self):
        peer = self.open_pair(True, ack=True)
        reply = confirmation()
        peer.write(reply)
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.observe_console(b"".join(map(path_line, sorted(_READY))))
        self.assertEqual(peer.child.recv(1024)[4], 0x20)
        peer.write(confirmation(1))
        damaged = bytearray(reply)
        damaged[-2] ^= 1
        peer.write(bytes(damaged))
        peer.write(reply[:-1])
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        peer.write(reply[-1:])
        self.assertEqual(peer.child.recv(1024)[4], 0x23)
        peer.write(reply)
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)

    def test_disabled_until_all_real_successes_and_never_repeat(self):
        peer = self.open_pair(True)
        paths = sorted(_READY)
        peer.observe_console(b"".join(map(path_line, paths[:-1])))
        peer.observe_console(path_line(paths[0], 260))
        peer.observe_console(path_line(paths[-1]))
        peer.observe_console(b"echo " + path_line(paths[0]))
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)
        for b in path_line(paths[0]):
            peer.observe_console(bytes([b]))
        msg = peer.child.recv(1024)
        check = UartMidTxDecoder()
        check.feed(msg)
        self.assertEqual(check.finish()["length_10"], 1)
        peer.observe_console(b"".join(map(path_line, paths)))
        with self.assertRaises(BlockingIOError):
            peer.child.recv(1024)


if __name__ == "__main__":
    unittest.main()
