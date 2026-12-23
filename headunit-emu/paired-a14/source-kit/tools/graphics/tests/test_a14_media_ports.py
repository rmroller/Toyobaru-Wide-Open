"""Pure argument checks and mocked receiver admission. No sockets or guests."""
from functools import partial
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_media_ports as media
from a14_projection_link import isolated_args
import bridge


class ForwardTests(unittest.TestCase):
    def test_only_netdev_changes_with_or_without_uart(self):
        for uart in (None, 42002):
            args = isolated_args(42001, uart_port=uart)
            expected = args.copy()
            expected[1] += (",hostfwd=tcp:127.0.0.1:17081-192.0.2.1:7000"
                            ",hostfwd=tcp:127.0.0.1:17082-192.0.2.1:5001"
                            ",hostfwd=tcp:127.0.0.1:17083-192.0.2.1:6030")
            media.attach_media_ports(args, feed_port=42001, uart_port=uart,
                                     reserved_ports=(42003, 42004))
            self.assertEqual(args, expected)
            self.reject(args, uart_port=uart)

    def reject(self, args, *, feed_port=42001, **options):
        original = args.copy()
        with self.assertRaises(ValueError):
            media.attach_media_ports(args, feed_port=feed_port, **options)
        self.assertEqual(args, original)

    def test_requires_exact_observed_link_before_other_attachments(self):
        base = isolated_args(42001)
        for index, replacement in (
                (1, base[1].replace("restrict=on", "restrict=off")),
                (1, base[1] + ",guestfwd=tcp:192.0.2.11:19701-tcp:127.0.0.1:41111"),
                (1, base[1] + ",hostfwd=tcp:127.0.0.1:41112-192.0.2.1:7000"),
                (3, base[3].replace("status=off", "status=on")),
                (-3, base[-3].replace("127.0.0.1", "0.0.0.0")),
                (-1, base[-1].replace("queue=all", "queue=rx"))):
            args = base.copy()
            args[index] = replacement
            self.reject(args)
        self.reject(base + ["-object", "filter-redirector,id=fixture_ctrl"])
        self.reject(isolated_args(), feed_port=None)
        self.reject(base, feed_port=42002)
        self.reject(base, uart_port=42003)
        self.reject(base, feed_port=True)
        self.reject(base[:-4])

    def test_mirror_uart_and_other_listener_collisions(self):
        for port in (17081, 17082, 17083):
            self.reject(isolated_args(port), feed_port=port)
            self.reject(isolated_args(42001, uart_port=port), uart_port=port)
            self.reject(isolated_args(42001), reserved_ports=(42004, port))
        for values in ((42001,), (42002,), (42003, 42003), (True,), (0,), (65536,), ("42",)):
            self.reject(isolated_args(42001, uart_port=42002), uart_port=42002,
                        reserved_ports=values)


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.binding = Mock(spec=media.OwnerBinding, guest_ipv4="192.0.2.1",
                            gateway_ipv4="192.0.2.2", ap_ipv4="198.51.100.1")
        self.lease = media.OwnerLease(self.binding, 90.0, 170.0)
        self.record = SimpleNamespace(ipv4="198.51.100.23", expires_at=140.0)
        selected = Mock(spec=media.SelectedApController, record=self.record, selected_at=99.0)
        self.read = Mock(return_value=self.lease)
        self.ap = Mock()
        self.guard = partial(media.require_media_peer, binding=self.binding, ap=self.ap,
                             read_owner=self.read, selected=selected, clock=lambda: 100.0)
        self.peer = (self.record.ipv4, 45000)
        self.upstream = ("127.0.0.1", 17081)
        check = patch.object(media, "require_selected", return_value=self.record)
        self.selection = check.start()
        self.addCleanup(check.stop)

    def test_current_selection_and_lease_rechecked(self):
        for port in (17081, 17082, 17083):
            self.assertIsNone(self.guard(self.peer, ("127.0.0.1", port)))
        self.selection.assert_called_with(self.guard.keywords["selected"], self.binding,
                                          self.ap, now=100.0)
        self.assertEqual(self.read.call_count, 6)

    def test_wrong_or_missing_endpoints_and_selection(self):
        for peer in (None, (), ("127.0.0.1", 9000), ("198.51.100.24", 45000),
                     (self.binding.ap_ipv4, 45000), self.peer + (0, 0),
                     (self.record.ipv4, 0), (self.record.ipv4, True)):
            with self.assertRaises(RuntimeError):
                self.guard(peer, self.upstream)
        for target in (None, ("localhost", 17081), ("127.0.0.1", 17081.0),
                       ("127.0.0.1", 7000), ("0.0.0.0", 17082)):
            with self.assertRaises(RuntimeError):
                self.guard(self.peer, target)
        with self.assertRaises(RuntimeError):
            self.guard(self.peer, self.upstream, selected=None)
        self.selection.assert_not_called()

    def test_rejects_stale_changed_or_unavailable_owner(self):
        for times in ((89, 89), (98, 100), (100, 99), (100, 140), (100, 170),
                      (100, float("nan"))):
            with self.assertRaises(RuntimeError):
                self.guard(self.peer, self.upstream, clock=Mock(side_effect=times))
        self.read.side_effect = [self.lease, media.OwnerLease(Mock(), 90, 180)]
        with self.assertRaises(RuntimeError):
            self.guard(self.peer, self.upstream)
        self.read.side_effect = None
        self.selection.side_effect = ValueError("suppressed upstream detail")
        with self.assertRaisesRegex(RuntimeError, "^receiver TCP peer is not current$"):
            self.guard(self.peer, self.upstream)

    def test_bridge_rejects_before_upstream_connect_for_every_role(self):
        # All awaits resolve synchronously. No event loop or OS socket is needed.
        for port in (17081, 17082, 17083):
            relay = bridge.Bridge(("198.51.100.1", 7000), ("127.0.0.1", port),
                                  traffic_factory=self.guard)
            api = Mock(TimeoutError=TimeoutError, gather=AsyncMock(return_value=None))
            api.open_connection.side_effect = OSError()
            with patch.object(bridge, "asyncio", api):
                for peer in (("198.51.100.24", 45000), self.peer):
                    writer = Mock()
                    writer.get_extra_info.return_value = peer
                    with self.assertRaises(StopIteration):
                        relay._accept(Mock(), writer).send(None)
                    writer.close.assert_called_once()
                    self.assertEqual(api.open_connection.call_count, int(peer == self.peer))


if __name__ == "__main__":
    unittest.main()
