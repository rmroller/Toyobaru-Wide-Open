"""In-memory SDP and RFCOMM listener tests with a synthetic exchange."""

from importlib.util import find_spec
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


BUMBLE = find_spec("bumble") is not None
if BUMBLE:
    from bumble import rfcomm, sdp, utils

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "radio_peer"))
    try:
        import bench_hfp
        import bench_iap
    finally:
        sys.path.pop(0)


PHONE = bytes.fromhex("35 11 1c 00000000 deca fade deca deafdecacafe")
HANDLE = bytes.fromhex("00010002")


def sequence(body):
    return bytes((0x35, len(body))) + body


class Exchange:
    """Two synthetic bytes per stage, with no application protocol."""

    def __init__(self):
        self.state = "detect"
        self.count = 0

    def feed(self, data):
        result = b""
        for byte in data:
            self.count += 1
            if self.count > 6 or byte != b"ddssaa"[self.count - 1]:
                raise ValueError("synthetic invalid input")
            if self.count == 2:
                self.state = "syn"
                result += b"first"
            elif self.count == 4:
                self.state = "ack"
                result += b"second"
            elif self.count == 6:
                self.state = "done"
        return result


class Channel(utils.EventEmitter if BUMBLE else object):
    EVENT_CLOSE = "close"

    def __init__(self, link, channel, queued=()):
        super().__init__()
        self.dlci = channel << 1
        self.state = rfcomm.DLC.State.CONNECTED
        self.multiplexer = SimpleNamespace(l2cap_channel=SimpleNamespace(connection=link),
                                           role=rfcomm.Multiplexer.Role.RESPONDER)
        self.queued = queued
        self._sink = None
        self.sent = []

    @property
    def sink(self):
        return self._sink

    @sink.setter
    def sink(self, callback):
        self._sink = callback
        if callback:
            for data in self.queued:
                callback(data)
            self.queued = ()

    def write(self, data):
        self.sent.append(data)


@unittest.skipUnless(BUMBLE, "requires staged Bumble 0.0.236")
class PhoneServiceTests(unittest.TestCase):
    def setUp(self):
        bindings = {}

        def register(*, spec, handler):
            self.assertNotIn(spec.psm, bindings)
            bindings[spec.psm] = handler

        self.device = SimpleNamespace(create_l2cap_server=register)
        directory = sdp.Server(self.device)
        directory.register(SimpleNamespace(create_classic_server=register))
        self.device.sdp_service_records = directory.service_records
        self.server = rfcomm.Server(self.device)
        self.replies = []
        self.sdp = SimpleNamespace(peer_mtu=672, write=lambda pdu: self.replies.append(bytes(pdu)))
        bindings[1](self.sdp)
        self.link = SimpleNamespace(authenticated=True, is_encrypted=True)
        self.events = []
        self.exchanges = []

    def factory(self):
        exchange = Exchange()
        self.exchanges.append(exchange)
        return exchange

    def install(self, **kwargs):
        kwargs.setdefault("report", self.events.append)
        kwargs.setdefault("authorize", lambda link: link is self.link)
        kwargs.setdefault("exchange_factory", self.factory)
        service = bench_iap.install(self.device, self.server, **kwargs)
        self.addCleanup(service.close)
        return service

    def connect(self, service, *, queued=(), link=None):
        dlc = Channel(self.link if link is None else link, service.channel, queued)
        self.server.on_dlc(dlc)
        return dlc

    def request(self, op, params):
        self.sdp.sink(struct.pack(">BHH", op, 1, len(params)) + params)
        self.assertEqual(len(self.replies), 1)
        response = self.replies.pop()
        self.assertEqual(struct.unpack_from(">BHH", response), (op + 1, 1, len(response) - 5))
        return response[5:]

    def test_both_discovery_paths_and_shared_hfp_listener(self):
        hfp = bench_hfp.install(self.device, self.server, authorize=lambda _: False,
                                report=lambda _: None)
        self.addCleanup(hfp.close)
        service = self.install()
        self.assertEqual((hfp.channel, service.channel), (1, 2))
        self.assertIn(2, self.server.dlc_configs)
        attributes = {
            0: b"\x0a" + HANDLE,
            1: PHONE,
            4: bytes.fromhex("35 0c 35 03 19 0100 35 05 19 0003 08 02"),
            5: bytes.fromhex("35 03 19 1002"),
            9: bytes.fromhex("35 08 35 06 19 1101 09 0102"),
            0x100: b"\x25\x04iAP2",
        }

        def encoded(ids):
            return sequence(b"".join(struct.pack(">BH", 9, i) + attributes[i] for i in ids))

        def reply(body):
            return struct.pack(">H", len(body)) + body + b"\0"

        # Registration uses one combined request. Connect uses a handle
        # search followed by individual attribute requests on that handle.
        registration = PHONE + bytes.fromhex("00ff 35 06 09 0001 09 0004 00")
        self.assertEqual(self.request(6, registration), reply(sequence(encoded([1, 4]))))
        search = PHONE + bytes.fromhex("0040 00")
        found = bytes.fromhex("0001 0001") + HANDLE + b"\0"
        self.assertEqual(self.request(2, search), found)
        for i in (1, 4, 9, 0x100, 5, 0):
            params = HANDLE + b"\0\x70" + sequence(struct.pack(">BH", 9, i)) + b"\0"
            self.assertEqual(self.request(4, params), reply(encoded([i])))
        # Bumble matches UUIDs recursively, including the profile descriptor.
        self.assertEqual(self.request(2, bytes.fromhex("35 03 19 1101 0040 00")), found)
        service.close()
        self.assertEqual(self.request(2, search), bytes(5))
        self.assertEqual(list(self.server.acceptors), [1])
        self.assertEqual(list(self.server.dlc_configs), [1])
        self.assertEqual(list(self.device.sdp_service_records), [0x10001])
        self.assertEqual(self.events, ["registered", "closed"])

    def test_queued_fragments_stop_at_ack_and_do_not_release_the_dlc(self):
        service = self.install(channel=7)
        dlc = self.connect(service, queued=[b"d", b"ds"])
        self.assertEqual(self.events, ["registered", "rfcomm", "detect"])
        self.assertEqual(dlc.sent, [b"first"])
        dlc.sink(b"sa")
        self.assertEqual(self.events[-1], "syn")
        self.assertEqual(dlc.sent, [b"first", b"second"])
        dlc.sink(b"a" + b"x" * 30)
        dlc.sink(b"x")
        self.assertEqual(self.exchanges[0].count, 6)
        self.assertIsNone(self.connect(service).sink)
        self.assertEqual(self.events, ["registered", "rfcomm", "detect", "syn",
                                       "link_ack", "rejected"])
        self.assertEqual(len(self.exchanges), 1)
        service.close()
        service.close()
        self.assertIsNone(dlc.sink)
        self.assertFalse(dlc.listeners("close"))
        self.assertEqual(self.events[-2:], ["detached", "closed"])

    def test_reconnect_has_fresh_state_and_stale_callbacks_are_inert(self):
        service = self.install()
        first = self.connect(service, queued=[b"d"])
        stale = first.sink
        stale_close, = first.listeners("close")
        first.emit("close")
        self.assertIsNone(first.sink)
        self.assertIn(0x10002, self.device.sdp_service_records)
        second = self.connect(service)
        stale(b"dssaa")
        stale_close()
        second.sink(b"ddssaa")
        self.assertEqual([e.count for e in self.exchanges], [1, 6])
        self.assertEqual(second.sent, [b"first", b"second"])
        self.assertEqual(self.events, ["registered", "rfcomm", "detached", "rfcomm",
                                       "detect", "syn", "link_ack"])

    def test_requires_authorized_encrypted_link_and_unused_connected_channel(self):
        service = self.install()
        for candidate in (SimpleNamespace(authenticated=True, is_encrypted=True), object()):
            self.assertIsNone(self.connect(service, link=candidate).sink)
        for field in ("authenticated", "is_encrypted"):
            with patch.object(self.link, field, False):
                self.assertIsNone(self.connect(service).sink)
        dlc = Channel(self.link, service.channel)
        dlc.state = rfcomm.DLC.State.CONNECTING
        self.server.on_dlc(dlc)
        self.assertIsNone(dlc.sink)
        dlc.state = rfcomm.DLC.State.CONNECTED
        dlc.sink = other = self.events.append
        self.server.on_dlc(dlc)
        self.assertIs(dlc.sink, other)
        self.assertFalse(self.exchanges)
        self.assertEqual(self.events, ["registered"] + ["rejected"] * 6)

    def test_revoked_encryption_and_substituted_link_stop_before_next_byte(self):
        service = self.install(authorize=lambda _: True)
        for replace in (False, True):
            dlc = self.connect(service, queued=[b"d"])
            stale = dlc.sink
            if replace:
                dlc.multiplexer.l2cap_channel.connection = SimpleNamespace(
                    authenticated=True, is_encrypted=True)
            else:
                self.link.is_encrypted = False
            stale(b"dssaa")
            self.link.is_encrypted = True
            stale(b"dssaa")
            self.assertEqual(self.exchanges[-1].count, 1)
            self.assertFalse(dlc.sent)
            self.assertEqual(self.events[-2:], ["failed", "detached"])
            self.assertIsNone(dlc.sink)

    def test_invalid_exchange_or_failed_write_never_marks_a_completed_stage(self):
        service = self.install()
        broken = self.connect(service, queued=[b"x", b"ddssaa"])
        self.assertIsNone(broken.sink)
        dlc = self.connect(service)
        with patch.object(dlc, "write", side_effect=OSError("synthetic failure")):
            dlc.sink(b"ddssaa")
        self.assertIsNone(dlc.sink)
        self.assertEqual(self.events, ["registered"] + ["rfcomm", "failed", "detached"] * 2)

    def test_authorization_is_checked_at_open_and_between_coalesced_stages(self):
        allowed = False

        def authorize(link):
            if not allowed:
                raise RuntimeError("synthetic unavailable")
            return link is self.link

        def report(event):
            nonlocal allowed
            self.events.append(event)
            if event == "detect":
                allowed = False

        service = self.install(authorize=authorize, report=report)
        self.assertIsNone(self.connect(service).sink)
        self.assertFalse(self.exchanges)
        allowed = True
        dlc = self.connect(service, queued=[b"ddssaa"])
        self.assertIsNone(dlc.sink)
        self.assertEqual(dlc.sent, [b"first"])
        self.assertEqual(self.exchanges[0].count, 2)
        self.assertEqual(self.events, ["registered", "rejected", "rfcomm", "detect",
                                       "failed", "detached"])

    def test_factory_failure_and_close_during_attach_cannot_claim_queued_bytes(self):
        def broken():
            raise RuntimeError("synthetic factory failure")

        service = self.install(exchange_factory=broken)
        dlc = self.connect(service, queued=[b"ddssaa"])
        self.assertFalse(dlc.listeners("close"))
        self.assertIsNone(dlc.sink)
        self.assertEqual(self.events, ["registered", "rfcomm", "failed", "detached"])
        service.close()

        def close_on_open(event):
            self.events.append(event)
            if event == "rfcomm":
                service.close()

        service = self.install(report=close_on_open)
        dlc = self.connect(service, queued=[b"ddssaa"])
        self.assertIsNone(dlc.sink)
        self.assertFalse(dlc.listeners("close"))
        self.assertFalse(self.exchanges)
        self.assertEqual(self.events[-4:], ["registered", "rfcomm", "detached", "closed"])

    def test_conflicts_rollback_and_external_replacements(self):
        service = self.install(channel=8)
        with self.assertRaises(ValueError):
            self.install(channel=7)
        with self.assertRaises(ValueError):
            self.install(channel=8, handle=0x10003)
        with patch.object(bench_iap, "_record", side_effect=ValueError):
            with self.assertRaises(RuntimeError):
                self.install(channel=7, handle=0x10003)
        self.assertEqual(list(self.server.acceptors), [8])
        self.assertEqual(list(self.server.dlc_configs), [8])
        dlc = self.connect(service)
        stale = dlc.sink
        dlc.sink = replacement = self.events.append
        self.server.acceptors[8] = other = object()
        self.device.sdp_service_records[0x10002] = record = []
        service.close()
        stale(b"ddssaa")
        self.assertIs(dlc.sink, replacement)
        self.assertIs(self.server.acceptors[8], other)
        self.assertIn(8, self.server.dlc_configs)
        self.assertIs(self.device.sdp_service_records[0x10002], record)
        self.assertFalse(dlc.sent)


if __name__ == "__main__":
    unittest.main()
