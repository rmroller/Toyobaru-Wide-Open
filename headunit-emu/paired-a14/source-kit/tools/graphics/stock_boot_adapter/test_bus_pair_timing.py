"""Offline synthetic checks for dual-filter timing and fixed-label reporting."""
import contextlib
import io
import json
import unittest
from unittest.mock import MagicMock, patch

if __package__:
    from . import bus_pair_timing as bp
    from .test_busproxy_timing import _capture, _record
else:
    import bus_pair_timing as bp
    from test_busproxy_timing import _capture, _record


def _pair(port=65432, closing=True):
    """Trace with 5% clock skew, sequence wrap and one delayed reverse ACK."""
    left, right = [], []

    def add(linux_ms, qnx_ms, **kw):
        left.append(_record(linux_ms, port=port, **kw))
        right.append(_record(700 + qnx_ms, port=port, **kw))

    start = 0xFFFFFFFC
    add(0, 0, flags=2, seq=start - 1)
    add(22, 21, reverse=True, flags=18, ack=start)
    add(42, 42, invert=True, reverse=True, client=34002, flags=2)
    add(60, 63, invert=True, client=34002, flags=18)
    for i in range(3):
        t = 100 + 200 * i
        seq = (start + 8 * i) & 0xFFFFFFFF
        add(t, 105 + 210 * i, seq=seq, opaque=8, options=True)
        add(t + (62 if i == 1 else 22), 126 + 210 * i, reverse=True,
            ack=(seq + 8) & 0xFFFFFFFF)
    if closing:
        add(600, 630, invert=True, client=34002, flags=17)
        add(620, 651, reverse=True, flags=17)
        add(640, 672, flags=4)
    return left, right


class PairTimingTests(unittest.TestCase):
    def test_clock_skew_excess_direction_closure_and_fixed_output(self):
        left, right = _pair()
        other = [_record(710, outsider=True, opaque=75),
                 _record(720, fragment=True, opaque=82),
                 _record(730, udp=True, opaque=90),
                 _record(740, port=65005, opaque=81),
                 _record(750, port=54321, opaque=92)]
        # Shared test fixture raises if any read crosses a body.
        result = bp.summarize(_capture(*left, *other), _capture(*right, big=True, nano=True))
        self.assertEqual(list(result), ["primary"])
        item = result["primary"]
        self.assertEqual(item["status"], "matched")
        self.assertEqual(item["linux_headers"], 13)
        self.assertEqual(item["qnx_clock_ratio"], 1.05)
        self.assertEqual(item["linux_fin_s"], .60)
        self.assertEqual(item["qnx_fin_s"], .62)
        self.assertEqual(item["first_reset_s"], .64)
        self.assertEqual(item["linux_to_qnx"]["excess"]["p95_ms"], 0)
        ack = item["qnx_to_linux"]["ack_only_excess"]
        self.assertEqual(ack, {"count": 3, "over_30ms": 1, "p50_ms": 0, "p95_ms": 40})
        tail = item["last_two_seconds"]
        self.assertEqual(tail["linux_to_ack"]["p95_ms"], 62)
        self.assertEqual(tail["qnx_local_to_ack"]["p95_ms"], 20)
        for raw in ("65432", "33001", "34002", "980000000", "4294967292", "8192"):
            self.assertNotIn(raw, json.dumps(result))

    def test_retransmission_and_first_cumulative_ack(self):
        left, right = _pair(closing=False)
        # Suppress the first ACK. A retransmission of the first data header
        # precedes a cumulative ACK which must cover both original sends.
        for rows in (left, right):
            rows[5] = (rows[5][0], *rows[4][1:])
        item = bp.summarize(_capture(*left), _capture(*right))["primary"]
        self.assertIsNone(item["linux_fin_s"])
        self.assertEqual(item["last_two_seconds"]["linux_to_ack"]["count"], 3)
        self.assertEqual(item["last_two_seconds"]["linux_to_ack"]["p95_ms"], 262)
        self.assertEqual(item["qnx_to_linux"]["ack_only_excess"]["count"], 2)

    def test_retry_evaluated_independently(self):
        left, right = _pair()
        second_l, second_q = _pair(65433, closing=False)
        second_l = [(ms + 1000, *r) for ms, *r in second_l]
        second_q = [(ms + 1050, *r) for ms, *r in second_q]
        result = bp.summarize(_capture(*left, *second_l), _capture(*right, *second_q))
        self.assertEqual(result["primary"]["linux_fin_s"], .6)
        self.assertEqual(result["retry_1"]["status"], "matched")
        self.assertIsNone(result["retry_1"]["linux_fin_s"])

    def test_reverse_departures_compressed_at_linux_only(self):
        left, right = _pair()
        left[1] = (left[2][0], *left[1][1:])
        item = bp.summarize(_capture(*left), _capture(*right))["primary"]
        self.assertEqual(item["qnx_to_linux"]["compressed_gaps"], 1)
        self.assertEqual(item["linux_to_qnx"]["compressed_gaps"], 0)

    def test_unpaired_or_mismatched_headers_withhold_timing(self):
        left, right = _pair()
        changed = list(right)
        changed[0] = _record(700, flags=2, seq=0xFFFFFFFB, closed=True)
        for q in (changed, right[1:], right + [right[-1]]):
            item = bp.summarize(_capture(*left), _capture(*q))["primary"]
            self.assertEqual(item["status"], "header_mismatch")
            self.assertNotIn("qnx_to_linux", item)
        for n, status in ((2, "ambiguous_or_incomplete_pair"), (6, "insufficient_acks")):
            item = bp.summarize(_capture(*left[:n]), _capture(*right[:n]))["primary"]
            self.assertEqual(item["status"], status)
        flat = [(700, *record[1:]) for record in right]
        item = bp.summarize(_capture(*left), _capture(*flat))["primary"]
        self.assertEqual(item["status"], "insufficient_clock_span")

    def test_empty_truncated_and_oversize_rejected(self):
        left, right = _pair()
        for invalid in (_capture(), _capture(*left, tail=b"\x00"),
                        io.BytesIO(_capture(*left).getvalue()[:-1])):
            with self.assertRaises(ValueError):
                bp.summarize(invalid, _capture(*right))
        with patch.object(bp, "_HEADER_LIMIT", 2), self.assertRaises(ValueError):
            bp.summarize(_capture(*left), _capture(*right))

    def test_cli_rejects_paths_repeated_tag_and_unfinished_run_before_open(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            self.assertEqual(bp.main(["../private", "bbbbbbbb"]), 1)
            self.assertEqual(bp.main(["aaaaaaaa", "aaaaaaaa"]), 1)
            first = MagicMock()
            with patch.object(bp, "_paths", side_effect=[(first, first), OSError("private")]):
                self.assertEqual(bp.main(["aaaaaaaa", "bbbbbbbb"]), 1)
            first.open.assert_not_called()
        self.assertNotIn("private", out.getvalue())

    def test_cli_primary_change_uses_trial_minus_control_and_checks_first_close(self):
        left, right = _pair()
        control = bp.summarize(_capture(*left), _capture(*right))
        left[7] = (322, *left[7][1:])
        trial = bp.summarize(_capture(*left), _capture(*right))
        results = {"control": control, "trial": trial}
        out = io.StringIO()
        with patch.object(bp, "compare_runs", return_value=results), contextlib.redirect_stdout(out):
            self.assertEqual(bp.main(["aaaaaaaa", "bbbbbbbb"]), 0)
        self.assertNotIn("aaaaaaaa", out.getvalue())
        change = json.loads(out.getvalue())["primary_change"]
        self.assertTrue(change["linux_first_close_in_both"])
        self.assertEqual(change["qnx_to_linux_ack_only_excess_p95_delta_ms"], -40)
        trial["primary"]["first_reset_s"] = .59
        self.assertFalse(bp._primary_change(results)["linux_first_close_in_both"])
        trial["primary"]["status"] = "header_mismatch"
        self.assertEqual(bp._primary_change(results), {"status": "unavailable"})

    def test_file_checks_reject_aliases_hardlinks_and_empty_markers(self):
        file = MagicMock()
        with self.assertRaises(ValueError):
            bp._regular(file)
        file.resolve.return_value = file
        file.stat.return_value.st_nlink = 2
        with self.assertRaises(ValueError):
            bp._regular(file)
        file.stat.return_value.st_nlink = 1
        file.stat.return_value.st_size = 0
        with self.assertRaises(ValueError):
            bp._regular(file)

    def test_both_markers_checked_before_capture_lookup(self):
        run = MagicMock()
        run.resolve.return_value = run
        run.__truediv__.side_effect = lambda filename: filename
        with patch.object(bp.bt, "_RUNS") as root, patch.object(bp, "_regular") as checked:
            root.__truediv__.return_value = run
            checked.side_effect = [None, ValueError("unfinished")]
            with self.assertRaises(ValueError):
                bp._paths("aaaaaaaa")
            self.assertEqual([call.args[0] for call in checked.call_args_list],
                             ["linux-qemu-exit.txt", "qnx-runner-exit.txt"])
            run.glob.assert_not_called()


if __name__ == "__main__":
    unittest.main()
