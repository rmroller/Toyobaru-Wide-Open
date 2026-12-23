"""Synthetic line streams for the QNX boot summary."""

from io import BytesIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a14_qnx_readiness import summarize_qnx


UNKNOWN = {
    "ioc_resolve": None, "canlib_init": None, "can_mask": None, "can_mask_error": None,
    "can_init": None, "meter_init": None, "loop_enter": None, "slm_complete_seen": None,
}
ABSENT = b"GR86_TRACE_PATH t=1 errno=2 /dev/shmem/slm_complete\n"
PRESENT = b"GR86_TRACE_PATH t=3 errno=0 /dev/shmem/slm_complete\n"


def resolve(status, attempt=1):
    return (f"GR86_TRACE_CANMID ms=12 event=ioc_resolve attempt={attempt} "
            f"status={status} elapsed_us=35\r\n").encode("ascii")


def event(name, sign=0, error=0):
    source = "CANMID" if name == "canlib_init" else "STC"
    return f"GR86_TRACE_{source} ms=25 event={name} sign={sign} error={error}\n".encode("ascii")


class QnxReadinessTests(unittest.TestCase):
    def test_boot_results_are_independent_of_slm(self):
        ok = b"".join((ABSENT, resolve("ok"), event("canlib_init"), event("can_mask"),
                       event("can_init"), event("meter_init"), event("loop_enter"), PRESENT))
        self.assertEqual(summarize_qnx(BytesIO(ok)), {
            "ioc_resolve": "ok", "canlib_init": 0, "can_mask": 0, "can_mask_error": 0,
            "can_init": 0, "meter_init": 0, "loop_enter": 0, "slm_complete_seen": True,
        })
        failed = iter((ABSENT, resolve("route_unavailable"), event("canlib_init", -1),
                       event("can_mask", 1, 22), event("can_init", -1), PRESENT))
        self.assertEqual(summarize_qnx(failed), dict(
            UNKNOWN, ioc_resolve="route_unavailable", canlib_init=-1, can_mask=1,
            can_mask_error=22, can_init=-1, slm_complete_seen=True,
        ))

    def test_preserves_failures_in_either_order_and_keeps_mask_error_paired(self):
        good = [resolve("ok"), event("canlib_init"), event("can_mask"), event("meter_init")]
        bad = [resolve("route_kind"), event("canlib_init", -1), event("can_mask", 1, 22),
               event("meter_init", -1)]
        for stream in (good + bad, bad + good):
            self.assertEqual(summarize_qnx(stream), dict(
                UNKNOWN, ioc_resolve="route_kind", canlib_init=-1, can_mask=1,
                can_mask_error=22, meter_init=-1,
            ))
        masks = [event("can_mask", 1, 22), event("can_mask", -1, 5), event("can_mask")]
        self.assertEqual(summarize_qnx(masks), dict(UNKNOWN, can_mask=-1, can_mask_error=5))

    def test_only_first_ioc_attempt_and_first_failure(self):
        self.assertEqual(summarize_qnx([resolve("ok", 2)]), UNKNOWN)
        stream = [resolve("no_status"), resolve("other"), resolve("ok", 2)]
        self.assertEqual(summarize_qnx(stream), dict(UNKNOWN, ioc_resolve="no_status"))

    def test_slm_seen_is_sticky_and_unknown_without_a_measurement(self):
        self.assertEqual(summarize_qnx([]), UNKNOWN)
        self.assertEqual(summarize_qnx([ABSENT]), dict(UNKNOWN, slm_complete_seen=False))
        self.assertEqual(summarize_qnx([PRESENT, ABSENT]), dict(UNKNOWN, slm_complete_seen=True))

    def test_rejects_malformed_foreign_and_out_of_range_markers(self):
        invalid = [
            b"prefix " + resolve("ok"), resolve("unlisted"), resolve("ok", 0),
            resolve("ok").replace(b"35", b"2147483648"),
            event("can_init").replace(b"25", b"4294967296"),
            event("can_init").replace(b"STC", b"CANMID"),
            event("canlib_init").replace(b"CANMID", b"STC"),
            event("canlib_init", 0, 78), event("can_init", 2), event("meter_init", 0, 1),
            event("can_mask", 1, 513), event("can_mask", 0, 22), event("loop_enter", -1),
            event("can_init").strip() + b" other", PRESENT.replace(b"t=3", b"t=x"),
            PRESENT.replace(b"errno=0", b"errno=999"), PRESENT.strip() + b"_other",
            b"GR86_TRACE_STC " + b"x" * 10000, b"\xff" + PRESENT,
        ]
        self.assertEqual(summarize_qnx(invalid), UNKNOWN)

    def test_accepts_bounded_error_and_elapsed_sentinels(self):
        stream = [event("can_mask", -1, -1), resolve("system").replace(b"35", b"-1").strip()]
        self.assertEqual(summarize_qnx(stream), dict(
            UNKNOWN, ioc_resolve="system", can_mask=-1, can_mask_error=-1,
        ))


if __name__ == "__main__":
    unittest.main()
