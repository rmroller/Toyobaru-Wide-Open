"""Synthetic feed tests. No packet capture, sockets or DNS-SD publisher."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import struct
import sys
import threading
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a14_receiver_feed import ReceiverFeed
from a14_projection_link import GUEST, HOST, publication_plan
from live_mdns import REQUIRED_TXT, SERVICE


def announcement(instance="Fixture", number=1):
    pi = f"00000000-0000-4000-8000-{number:012d}"
    items = [k + "=" + (pi if k == "pi" else "fixture") for k in sorted(REQUIRED_TXT)]
    return {
        "service_type": SERVICE, "instance": instance, "pi": pi,
        "ptr": {"instance": f"{instance}.{SERVICE}", "ttl": 120},
        "srv": {"target": "fixture.local", "port": 7000,
                "priority": 0, "weight": 0, "ttl": 120},
        "txt": {"items": items, "ttl": 120},
        "addresses": {"A": {"value": GUEST, "ttl": 120},
                      "AAAA": {"value": "2001:db8::1", "ttl": 120}},
    }


def labels(parts):
    return b"".join(bytes([len(part)]) + part.encode("ascii") for part in parts)


def name(text):
    return labels(text.split(".")) + b"\0"


def goodbye(kind, record=None, *, ttl=0, klass=0x8001, flags=0x8400):
    record = record or announcement()
    owner = record["ptr"]["instance"]
    if kind == 12:
        # The PTR suffix points at the service name at offset 12.
        data = labels([record["instance"]]) + b"\xc0\x0c"
        owner = SERVICE
    elif kind == 33:
        srv = record["srv"]
        data = struct.pack("!HHH", srv["priority"], srv["weight"], srv["port"])
        data += name(srv["target"].upper())
    elif kind == 16:
        data = labels(record["txt"]["items"])
    else:
        data = b"\xc0\x00\x02\x01"
    return (struct.pack("!6H", 0, flags, 0, 1, 0, 0) + name(owner.upper()) +
            struct.pack("!HHIH", kind, klass, ttl, len(data)) + data)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.now = 10
        self.feed = ReceiverFeed(clock=lambda: self.now, jitter=lambda low, high: low)
        self.record = announcement()
        self.record["srv"]["ttl"] = 100

    def test_independent_windows_from_shortest_ttl(self):
        for key in ("ptr", "srv", "txt", "A", "AAAA"):
            with self.subTest(key=key):
                self.now = 10
                record = announcement()
                group = record if key in record else record["addresses"]
                group[key]["ttl"] = 100
                times = (80, 87, 91.5, 97)
                draw = Mock(side_effect=times)
                feed = ReceiverFeed(clock=lambda: self.now, jitter=draw)
                self.assertFalse(feed.refresh_due())
                self.assertTrue(feed.accept(record))
                for percent in times:
                    self.now = 10 + percent - 0.001
                    self.assertFalse(feed.refresh_due())
                    self.now = 10 + percent
                    self.assertTrue(feed.refresh_due())
                    self.assertFalse(feed.refresh_due())
                self.assertEqual([c.args for c in draw.call_args_list],
                                 [(80, 82), (85, 87), (90, 92), (95, 97)])

    def test_missed_windows_never_burst_or_renew_the_record(self):
        self.feed.accept(self.record)
        self.now = 101  # Already past the first two windows.
        self.assertTrue(self.feed.refresh_due())
        self.assertFalse(self.feed.refresh_due())
        self.now = 108
        self.assertFalse(self.feed.refresh_due())
        self.now = 110
        self.assertFalse(self.feed.refresh_due())
        self.assertEqual(self.feed.status(), "waiting")  # Refresh did not serve it.
        self.assertTrue(self.feed.accept(self.record))
        self.assertFalse(self.feed.refresh_due())
        self.assertIsNotNone(self.feed.poll())
        self.now = 210
        self.assertFalse(self.feed.refresh_due())
        self.assertEqual(self.feed.status(), "withdrawn")
        self.assertFalse(self.feed.accept(self.record))

    def test_short_ttl_windows_at_a_200ms_poll_interval(self):
        self.record["srv"]["ttl"] = 5
        feed = ReceiverFeed(clock=lambda: self.now, jitter=lambda low, high: low + 1)
        self.assertTrue(feed.accept(self.record))
        sent = []
        for tick in range(26):
            self.now = 10 + tick / 5
            if feed.refresh_due():
                sent.append(self.now)
        # The first two windows fell entirely between eligible polls.
        self.assertEqual(sent, [14.6, 14.8])
        self.assertEqual(feed.status(), "waiting")

    def test_only_a_complete_guest_announcement_reschedules(self):
        self.assertTrue(self.feed.accept(self.record))
        self.assertIsNotNone(self.feed.poll())
        self.now = 89
        foreign = announcement()
        foreign["addresses"]["A"]["value"] = "192.0.2.25"
        self.assertFalse(self.feed.accept(foreign))
        self.assertFalse(self.feed.observe_withdrawal(goodbye(33, ttl=120)))
        self.now = 90
        self.assertTrue(self.feed.refresh_due())
        self.assertTrue(self.feed.accept(self.record))
        self.now = 95
        self.assertFalse(self.feed.refresh_due())
        self.now = 170
        self.assertTrue(self.feed.refresh_due())
        self.assertEqual(self.feed.status(), "ready")

    def test_withdrawal_cancels_an_already_due_query(self):
        self.feed.accept(self.record)
        self.now = 90
        self.assertTrue(self.feed.observe_withdrawal(goodbye(12)))
        self.assertFalse(self.feed.refresh_due())
        self.assertEqual(self.feed.status(), "withdrawn")

    def test_concurrent_callers_share_one_opportunity(self):
        self.feed.accept(self.record)
        self.now = 90
        barrier = threading.Barrier(2, timeout=3)
        results = []

        def claim():
            barrier.wait()
            results.append(self.feed.refresh_due())

        worker = threading.Thread(target=claim)
        worker.start()
        claim()
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertCountEqual(results, [True, False])


class ReceiverFeedTests(unittest.TestCase):
    def test_next_refresh_can_wake_an_idle_observer(self):
        feed = ReceiverFeed(clock=lambda: self.now, jitter=lambda low, high: low)
        self.assertEqual(feed.refresh_delay(0.2), 0.2)
        self.assertTrue(feed.accept(announcement()))
        self.assertEqual(feed.refresh_delay(0.2), 0.2)
        self.now += 95.95
        self.assertAlmostEqual(feed.refresh_delay(0.2), 0.05)
        self.now += 0.05
        self.assertEqual(feed.refresh_delay(0.2), 0)
        self.assertTrue(feed.refresh_due())
        self.assertEqual(feed.refresh_delay(0.2), 0.2)
        feed.close()
        self.assertEqual(feed.refresh_delay(0.2), 0.2)

    def setUp(self):
        self.now = 10
        self.feed = ReceiverFeed(clock=lambda: self.now)

    def assert_revoked(self, feed):
        self.assertEqual(feed.status(), "withdrawn")
        self.assertFalse(feed.refresh_due())
        self.assertFalse(feed.accept(announcement()))
        with self.assertRaisesRegex(ValueError, "^receiver registration revoked$"):
            feed.poll()
        with self.assertRaises(ValueError):
            feed.factory(None)

    def test_status_allows_updates_and_refresh_before_first_delivery(self):
        self.assertEqual(self.feed.status(), "waiting")
        self.assertTrue(self.feed.accept(announcement()))
        self.assertEqual(self.feed.status(), "ready")
        changed = announcement()
        changed["srv"]["weight"] = 1
        self.assertTrue(self.feed.accept(changed))
        self.assertEqual(self.feed.status(), "ready")
        self.now += 120
        self.assertEqual(self.feed.status(), "waiting")
        self.assertTrue(self.feed.accept(changed))
        self.assertEqual(self.feed.status(), "ready")
        self.assertEqual(self.feed.poll(), changed)

    def test_status_observes_expiry_once_served_and_close_before_delivery(self):
        self.feed.accept(announcement())
        self.feed.poll()
        self.assertEqual(self.feed.status(), "ready")
        self.now += 120
        self.assert_revoked(self.feed)
        unused = ReceiverFeed()
        unused.close()
        self.assert_revoked(unused)

    def test_factory_publisher_contract_and_detached_snapshots(self):
        consumer = self.feed.factory(object())
        self.assertIsNone(consumer.poll())
        original = announcement()
        self.assertTrue(self.feed.accept(original))
        original["txt"]["items"].clear()
        first = consumer.poll()
        self.assertEqual(first, announcement())
        first["addresses"]["A"]["ttl"] = 0
        first["txt"]["items"].clear()
        self.assertEqual(publication_plan(consumer.poll(), 1, HOST, "fixture.local"),
                         publication_plan(announcement(), 1, HOST, "fixture.local"))

    def test_shortest_ttl_expires_and_reannouncement_extends(self):
        for key in ("ptr", "srv", "txt", "A", "AAAA"):
            with self.subTest(key=key):
                feed = ReceiverFeed(clock=lambda: self.now)
                record = announcement()
                group = record if key in record else record["addresses"]
                group[key]["ttl"] = 5
                feed.accept(record)
                self.assertIsNotNone(feed.poll())
                self.now += 4
                record["addresses"]["AAAA"]["value"] = "2001:db8::2"
                self.assertTrue(feed.accept(record))
                self.now += 4
                self.assertEqual(feed.poll(), record)
                self.now += 1
                self.assert_revoked(feed)

    def test_expiry_before_first_delivery_and_wrong_source(self):
        foreign = announcement()
        foreign["addresses"]["A"]["value"] = "192.0.2.45"
        self.assertFalse(self.feed.accept(foreign))
        self.assertIsNone(self.feed.poll())
        self.feed.accept(announcement())
        self.now += 120
        self.assertIsNone(self.feed.poll())
        self.assertTrue(self.feed.accept(announcement()))
        self.assertEqual(self.feed.poll(), announcement())
        self.now += 120
        with self.assertRaises(ValueError):
            self.feed.poll()

    def test_same_boot_only_and_no_silent_reversal_after_poll(self):
        for other in (announcement("Second"), announcement(number=2)):
            feed = ReceiverFeed()
            feed.accept(announcement())
            self.assertFalse(feed.accept(other))
            self.assert_revoked(feed)
        changed = announcement()
        changed["srv"]["weight"] = 1
        self.feed.accept(announcement())
        self.assertTrue(self.feed.accept(changed))
        self.assertEqual(self.feed.poll(), changed)
        self.assertFalse(self.feed.accept(announcement()))
        self.assertFalse(self.feed.accept(changed))
        self.assert_revoked(self.feed)

    def test_individual_ptr_srv_txt_goodbyes_are_terminal(self):
        for kind in (12, 33, 16):
            with self.subTest(kind=kind):
                feed = ReceiverFeed()
                self.assertFalse(feed.observe_withdrawal(goodbye(kind)))
                feed.accept(announcement())
                self.assertIsNotNone(feed.poll())
                self.assertTrue(feed.observe_withdrawal(goodbye(kind)))
                self.assertFalse(feed.observe_withdrawal(goodbye(kind)))
                self.assert_revoked(feed)

    def test_unrelated_old_query_and_malformed_answers(self):
        record = announcement()
        self.feed.accept(record)
        old = announcement(number=2)
        old["srv"]["target"] = "old.local"
        for packet in (b"", goodbye(12)[:-1], goodbye(16, flags=0),
                       goodbye(12, klass=3), goodbye(33, ttl=1), goodbye(1),
                       goodbye(12, announcement("Other")), goodbye(16, old),
                       goodbye(33, old), goodbye(33, announcement("Other")),
                       goodbye(16, announcement("Other")), b"\0" * 65536):
            self.assertFalse(self.feed.observe_withdrawal(packet))
        self.assertEqual(self.feed.poll(), record)

    def test_mixed_answer_with_independent_goodbye_in_additional_section(self):
        self.feed.accept(announcement())
        header = struct.pack("!6H", 0, 0x8400, 0, 1, 0, 1)
        answer = goodbye(33, announcement("Other"), ttl=120)[12:]
        additional = goodbye(16, klass=1)[12:]
        self.assertTrue(self.feed.observe_withdrawal(header + answer + additional))
        self.assert_revoked(self.feed)

    def test_explicit_close_racing_with_producer_cannot_reopen(self):
        barrier = threading.Barrier(2, timeout=3)
        results = []

        def produce():
            barrier.wait()
            results.append(self.feed.accept(announcement()))

        worker = threading.Thread(target=produce)
        worker.start()
        barrier.wait()
        self.feed.close()
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(results), 1)
        self.feed.revoke()
        self.assert_revoked(self.feed)

    def test_invalid_registration_fails_closed_without_reporting_contents(self):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            for value in (0, False, True, -1, 2 ** 32):
                feed = ReceiverFeed()
                feed.accept(announcement())
                record = announcement()
                record["srv"]["ttl"] = value
                self.assertFalse(feed.accept(record))
                self.assert_revoked(feed)
            record = announcement()
            record["srv"]["target"] = "a" * 248 + ".local"
            self.assertFalse(self.feed.accept(record))
            self.assert_revoked(self.feed)
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
