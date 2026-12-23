"""In-memory tests for the isolated-capture timing report. No device or network I/O."""

import contextlib
import io
import json
import struct
import unittest

if __package__:
    from . import busproxy_timing as bt
else:
    import busproxy_timing as bt


class _HeaderOnly(io.BytesIO):
    """Fail if a read request crosses an intentionally opaque payload."""

    def __init__(self, blob, forbidden):
        super().__init__(blob)
        self.forbidden = forbidden

    def read(self, n=-1):
        start = self.tell()
        if n < 0 or any(start < b and start + n > a for a, b in self.forbidden):
            raise AssertionError("attempted payload read")
        return super().read(n)


def _record(ms, *, port=65432, reverse=False, client=33001, flags=16, seq=20,
            ack=1, opaque=0, closed=False, udp=False, outsider=False,
            fragment=False, options=False, invert=False):
    src, dst = (port, client) if invert else (client, port)
    ips = (bt._LINUX, bt._QNX)
    if reverse:
        src, dst = dst, src
        ips = ips[::-1]
    if outsider:
        ips = (b"\0" * 4, ips[1])
    extra = bytes(4) if options else b""
    if udp:
        segment = struct.pack(">4H", src, dst, 8 + opaque, 0)
    else:
        segment = struct.pack(">HHIIBBHHH", src, dst, seq, ack, (5 + int(options)) << 4,
                              flags, 0 if closed else 8192, 0, 0) + extra
    size = 20 + len(extra) + len(segment) + opaque
    ip = struct.pack(">BBHHHBBH4s4s", 0x45 + int(options), 0, size, 0,
                     0x2000 if fragment else 0, 1, 17 if udp else 6, 0, *ips)
    return ms, bytes(12) + b"\x08\x00" + ip + extra + segment, opaque


def _capture(*records, big=False, nano=False, tail=b""):
    order = ">" if big else "<"
    magic = 0xA1B23C4D if nano else 0xA1B2C3D4
    data = bytearray(struct.pack(order + "IHHIIII", magic, 2, 4, 0, 0, 65535, 1))
    blocked = []
    for ms, header, opaque in records:
        size = len(header) + opaque
        data.extend(struct.pack(order + "IIII", 980000000 + ms // 1000,
                                ms % 1000 * (10**6 if nano else 1000), size, size))
        data.extend(header)
        if opaque:
            blocked.append((len(data), len(data) + opaque))
            data.extend(bytes(opaque))
    return _HeaderOnly(bytes(data) + tail, blocked)


class TimingTests(unittest.TestCase):
    def test_filter_and_payload_skip(self):
        report = bt.summarize(_capture(
            _record(1000, port=12345, opaque=100),
            _record(1001, outsider=True, opaque=111),
            _record(1002, fragment=True, opaque=500),
            _record(1003, port=65442, opaque=17),
            _record(1004, port=54321, udp=True, opaque=52),
            _record(1005, port=65441, opaque=32, options=True),
            _record(1006, port=54534, reverse=True, opaque=2),
            _record(1007, port=65005, opaque=5)))
        self.assertEqual(set(report["tcp"]), {"65441", "54534", "65005"})
        self.assertEqual(report["udp_54321"]["linux_to_qnx"]["count"], 1)
        self.assertEqual(report["tcp"]["65441"]["linux_to_qnx"]["data"]["first_s"], .005)
        self.assertNotIn("33001", json.dumps(report))
        self.assertNotIn("980000000", json.dumps(report))
        self.assertFalse(report["partial_tail"])

    def test_wrap_repeated_data_and_cumulative_ack(self):
        for big in (True, False):
            for nano in (True, False):
                data = _capture(
                    _record(300, seq=0xFFFFFFFD, opaque=4),
                    _record(350, seq=0xFFFFFFFD, opaque=4),
                    _record(401, seq=1, opaque=3),
                    _record(450, reverse=True, ack=4),
                    big=big, nano=nano)
                tx = bt.summarize(data)["tcp"]["65432"]["linux_to_qnx"]
                self.assertEqual(tx["data"]["count"], 3)
                self.assertEqual(tx["acked_unique"], 2)
                self.assertEqual(tx["unacked_unique"], 0)
                self.assertEqual(tx["max_repeat_ms"], 50)
                self.assertEqual(tx["max_ack_ms"], 150)

    def test_zero_window_two_connections_and_closure(self):
        report = bt.summarize(_capture(
            _record(0, seq=20, opaque=6),
            _record(1, reverse=True, ack=26, closed=True),
            _record(2, seq=25),
            _record(3, seq=25, invert=True),
            _record(4, reverse=True, invert=True, flags=17),
            _record(5, reverse=True, ack=26, closed=True),
            _record(6, reverse=True, ack=26, flags=17),
            _record(7, seq=26, opaque=30),
            _record(8, reverse=True, flags=20, ack=56)))
        rx, tx = (report["tcp"]["65432"][k] for k in ("qnx_to_linux", "linux_to_qnx"))
        self.assertEqual(rx["window_closed"]["count"], 1)
        self.assertEqual(rx["zero_window"]["count"], 2)
        self.assertNotIn("window_reopened", rx)
        self.assertEqual(rx["fin_while_closed"]["count"], 1)
        self.assertEqual(tx["persist_probe"]["count"], 1)
        self.assertEqual(tx["data_after_peer_fin"]["count"], 1)
        self.assertEqual(tx["unacked_unique"], 1)
        self.assertEqual(rx["reset"]["count"], 1)

    def test_window_reopening_and_flow_reuse(self):
        report = bt.summarize(_capture(
            _record(0, flags=2, seq=19),
            _record(1, reverse=True, flags=18, ack=20),
            _record(2, seq=20, opaque=8),
            _record(3, reverse=True, ack=28, closed=True),
            _record(4, reverse=True, ack=28),
            _record(5, reverse=True, flags=17),
            _record(9, flags=2, seq=19),
            _record(10, seq=20, opaque=8)))
        rx, tx = (report["tcp"]["65432"][k] for k in ("qnx_to_linux", "linux_to_qnx"))
        self.assertEqual(rx["window_reopened"]["count"], 1)
        self.assertNotIn("fin_while_closed", rx)
        self.assertEqual(tx["acked_unique"], 1)
        self.assertEqual(tx["unacked_unique"], 1)
        self.assertNotIn("repeat", tx)

    def test_partial_and_invalid_capture(self):
        for tail in (b"\0", struct.pack("<4I", 2, 0, 64, 64)):
            report = bt.summarize(_capture(_record(0, opaque=10), tail=tail))
            self.assertTrue(report["partial_tail"])
            self.assertEqual(report["tcp"]["65432"]["linux_to_qnx"]["data"]["count"], 1)
        with self.assertRaises(ValueError):
            bt.summarize(io.BytesIO(b"invalid"))
        with self.assertRaises(ValueError):
            bt.summarize(_capture(tail=struct.pack("<4I", 1, 0, 80, 20)))

    def test_cli_rejects_arbitrary_paths_without_echo(self):
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            self.assertEqual(bt.main(["../outside"]), 1)
            self.assertEqual(bt.main([]), 2)
        self.assertNotIn("outside", err.getvalue())
        self.assertFalse(out.getvalue())


if __name__ == "__main__":
    unittest.main()
