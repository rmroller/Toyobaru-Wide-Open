"""Exercise the private DLC with synthetic records and no radio."""
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

BUMBLE = find_spec("bumble") is not None
if BUMBLE:
    from bumble import rfcomm
    from test_bench_iap import Channel
    from test_local_iap_link import ACK, DETECT, SYN, SYN_ACK
    def checked(data):
        return data + bytes((-sum(data) % 256,))

    def frame(flags, seq, ack, payload=b"", session=0):
        body = checked(payload) if payload else b""
        return checked(bytes((255, 90, 0, 9 + len(body), flags, seq, ack, session))) + body

    base = Path(__file__).resolve().parents[1] / "radio_peer"
    with patch.object(sys, "path", [str(base), *sys.path]):
        import bench_capabilities as cap
        import bench_host
        import bench_iap


def field(key, value):
    return (4 + len(value)).to_bytes(2, "big") + key.to_bytes(2, "big") + value


def response(extended):
    component = field(0, b"\x00\x01") + field(1, b"Fixture\x00")
    head = field(17, component)
    if extended:
        head += field(24, field(0, b"\0\2") + field(1, b"Virtual\0"))
    data = (head + field(6, b"\x12\x34" + b"\x57\x03" * extended)
            + field(7, b"\x12\x35" + b"\x57\x02\x4e\x0d\x4e\x0e" * extended))
    return b"@@" + (len(data) + 6).to_bytes(2, "big") + b"\x1d\x01" + data


@unittest.skipUnless(BUMBLE, "requires staged Bumble 0.0.236")
class BenchCapabilities(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.spawn = self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError))
        self.server = rfcomm.Server(SimpleNamespace(create_l2cap_server=Mock(), sdp_service_records={}))
        self.link = SimpleNamespace(authenticated=True, is_encrypted=True)
        self.events = []
        self.phone = bench_iap.install(self.server.device, self.server,
            authorize=lambda candidate: candidate is self.link, report=self.events.append,
            session_factory=cap.VirtualCapabilities())
        self.addCleanup(self.phone.close)
        self.dlc = Channel(self.link, self.phone.channel)

    def open(self):
        self.server.on_dlc(self.dlc)
        self.dlc.sink(DETECT + SYN)
        self.assertEqual(self.dlc.sent, [DETECT, SYN_ACK])
        # SYN and ACK deliberately have different sequence numbers. The
        # guest's last sequence wraps from 255 to 0 on its first response.
        self.dlc.sink(ACK)
        self.assertEqual(self.dlc.sent[-1], frame(0x40, 50, 255, b"@@\x00\x06\x1d\x00", 10))
        self.assertEqual(self.events[-2:], ["link_ack", "cap_request"])

    def test_virtual_capability_and_ordinary_link_acks_only(self):
        self.open()
        data = response(True)
        stream = frame(0x40, 0, 50, data[:10], 10) + frame(0x40, 1, 50, data[10:], 10)
        for byte in stream:
            self.dlc.sink(bytes([byte]))
        self.assertEqual(self.dlc.sent[3:], [frame(0x40, 50, 0), frame(0x40, 50, 1)])
        self.assertEqual(self.events[-6:], ["cap_bluetooth_yes", "cap_wireless_yes",
            "cap_wifi_send_yes", "cap_wifi_request_yes", "cap_updates_yes", "cap_complete"])
        self.dlc.sink(stream)
        self.assertEqual(len(self.dlc.sent), 5)
        self.assertIsNone(self.phone._session.exchange)
        self.dlc.emit(self.dlc.EVENT_CLOSE)
        self.server.on_dlc(Channel(self.link, self.phone.channel))
        self.assertEqual(self.events[-1], "rejected")
        self.spawn.assert_not_called()

    def test_queued_stock_response_with_synchronous_dlc_write(self):
        write = self.dlc.write

        def reply(data):
            write(data)
            if len(data) == 16:
                self.dlc.sink(frame(0x40, 0, 50, response(False), 10))

        self.dlc.write = reply
        self.dlc.queued = [DETECT, SYN, ACK]
        self.server.on_dlc(self.dlc)
        self.assertEqual(self.events[-6:], ["cap_bluetooth_yes", "cap_wireless_no",
            "cap_wifi_send_no", "cap_wifi_request_no", "cap_updates_no", "cap_complete"])
        self.assertEqual(len(self.dlc.sent), 4)
        self.assertIsNone(self.phone._session.exchange)
        self.spawn.assert_not_called()

    def test_disconnect_and_invalid_records_never_publish_an_absence(self):
        self.open()
        self.dlc.sink(frame(0x40, 0, 50, b"@@\0\x07\x1d\x01\x00", 10))
        self.assertEqual(self.events[-2:], ["failed", "detached"])
        self.assertEqual([e for e in self.events if e.startswith("cap_")], ["cap_request"])
        self.spawn.assert_not_called()

    def test_encryption_loss_on_same_dlc(self):
        self.open()
        self.link.is_encrypted = False
        self.dlc.sink(frame(0x40, 0, 50, response(True), 10))
        self.assertEqual(self.events[-2:], ["failed", "detached"])
        self.assertEqual(len(self.dlc.sent), 3)
        self.spawn.assert_not_called()

    async def test_exclusive_manual_fixture(self):
        for override in ({"paired_first_request": True}, {"check": True}, {"compare": None},
                         {"initiate_hf": False}, {"local_iap": True}, {"capabilities": 1}):
            options = dict(compare=Mock(), initiate_hf=True, capabilities=True)
            options.update(override)
            with self.assertRaises(ValueError):
                await bench_host.run(SimpleNamespace(two_acl=True), self.fail, **options)
        self.spawn.assert_not_called()
