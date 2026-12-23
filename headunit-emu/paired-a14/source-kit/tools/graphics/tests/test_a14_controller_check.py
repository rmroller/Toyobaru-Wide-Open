"""In-memory controller fixture tests. No guest, files or live sockets."""
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_controller_check as check
from a14_projection_link import isolated_args


class ControllerCheckTests(unittest.TestCase):
    def setUp(self):
        self.run_dir = MagicMock()
        self.run_dir.__truediv__.return_value.exists.return_value = False
        self.run_dir.__truediv__.return_value.is_file.return_value = False
        self.start_patch(check.socket, "socket", side_effect=AssertionError("unexpected socket"))
        self.connect = self.start_patch(check.socket, "create_connection",
                                        side_effect=AssertionError("unexpected connect"))
        self.start_patch(check, "LocalClock", return_value=Mock(port=42004))
        self.local = self.start_patch(check, "local_socket")

    def start_patch(self, target, name, **kwargs):
        patcher = patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def fixture(self, inlet=42001, control=42002, **opts):
        sockets = []
        for port in (inlet, control, 42003):
            sock = MagicMock()
            sock.getsockname.return_value = ("127.0.0.1", port)
            sock.__enter__.return_value = sock
            sockets.append(sock)
        self.local.side_effect = sockets
        fixture = check.ControllerCheck(self.run_dir, **opts)
        self.addCleanup(fixture.close)
        return fixture

    @staticmethod
    def attach_media(fixture, args, factory=42007, feed=42005, uart=None):
        fixture.attach_media(args, feed_port=feed, uart_port=uart, factory_port=factory)

    def test_default_keeps_ephemeral_forward_and_no_media_dependency(self):
        with patch.dict(sys.modules, {"a14_media_ports": None}):
            fixture = self.fixture()
            self.assertEqual((self.local.call_count, fixture.rtsp), (3, 42003))
            args = isolated_args(42005)
            with self.assertRaises(ValueError):
                self.attach_media(fixture, args)
            fixture.attach(args)
            self.assertEqual(args[1], isolated_args(42005)[1] +
                             ",guestfwd=tcp:192.0.2.11:19701-tcp:127.0.0.1:42002"
                             ",hostfwd=tcp:127.0.0.1:42003-192.0.2.1:7000")
            with self.assertRaises(ValueError):
                fixture.attach(args)

    def test_explicit_flag_only(self):
        for value in (None, 1, "true"):
            with self.assertRaises(ValueError):
                check.ControllerCheck(self.run_dir, media_check=value)
        self.local.assert_not_called()

    def test_media_preserves_inlet_mirror_uart_and_hardware(self):
        fixture = self.fixture(media_check=True)
        self.assertEqual((self.local.call_count, fixture.rtsp), (2, 17081))
        args = isolated_args(42005, uart_port=42006)
        expected = args.copy()
        self.attach_media(fixture, args, uart=42006)
        devices = ["-device", "gr86-lab-sdio,bus=sd-bus,hsp-primary=on,bt-class=on,bt-uart=on",
                   "-device", "gr86-apl-north,mic2-det=on"]
        args.extend(devices)
        fixture.attach(args)
        expected[1] += (",hostfwd=tcp:127.0.0.1:17081-192.0.2.1:7000"
                        ",hostfwd=tcp:127.0.0.1:17082-192.0.2.1:5001"
                        ",hostfwd=tcp:127.0.0.1:17083-192.0.2.1:6030"
                        ",guestfwd=tcp:192.0.2.11:19701-tcp:127.0.0.1:42002")
        expected[4:4] = [
            "-chardev", "socket,id=fixture_in,host=127.0.0.1,port=42001,server=off",
            "-object", "filter-redirector,id=fixture_ctrl,netdev=projection,queue=tx,indev=fixture_in"]
        self.assertEqual(args, expected + devices)
        self.assertEqual(fixture.clock.port, 42004)
        with self.assertRaises(ValueError):
            fixture.attach(args)

    def test_collisions_do_not_mutate_arguments(self):
        for which in ("inlet", "control", "factory", "feed", "uart"):
            fixture = self.fixture(media_check=True,
                                   **({which: 17082} if which in ("inlet", "control") else {}))
            ports = dict(factory=42007, feed=42005, uart=42006)
            if which in ports:
                ports[which] = 17082
            args = isolated_args(ports["feed"], uart_port=ports["uart"])
            before = args.copy()
            with self.assertRaises(ValueError):
                self.attach_media(fixture, args, **ports)
            self.assertEqual(args, before)

    def test_media_requires_same_validated_link_and_listeners(self):
        fixture = self.fixture(media_check=True)
        args = isolated_args(42005)
        with self.assertRaises(ValueError):
            fixture.attach(args)
        self.attach_media(fixture, args)
        with self.assertRaises(ValueError):
            self.attach_media(fixture, isolated_args(42005))
        for change in ("restrict=on", "127.0.0.1:17081", "queue=all"):
            modified = [s.replace(change, "other") for s in args]
            with self.assertRaises(ValueError):
                fixture.attach(modified)
        with self.assertRaises(ValueError):
            fixture.attach(args + ["-netdev", "user,id=other"])
        fixture.listeners[1].getsockname.return_value = ("127.0.0.1", 17083)
        with self.assertRaises(ValueError):
            fixture.attach(args)

    def test_options_and_info_use_only_fixed_rtsp_forward(self):
        fixture = self.fixture(media_check=True)
        args = isolated_args(42005)
        self.attach_media(fixture, args)
        fixture.attach(args)
        fixture._set = fixture.result.update
        fixture._fresh_registration = Mock(return_value=True)
        fixture.serial.open.return_value = BytesIO(
            b"GR86_PHONE_SERVICES t=9 hydra=1 ptap=1 aaam_listen=1 control_listen=1 "
            b"control_accepted=1 tcp7000_v4=1 tcp7000_v6=0 owner=unknown client=unknown\n")
        self.connect.side_effect = None
        peer = self.connect.return_value.__enter__.return_value
        peer.recv.return_value = b"RTSP/1.0 200 OK\r\nCSeq: 1\r\nPublic: OPTIONS\r\n\r\n"
        with patch.object(check, "read_receiver_info", return_value={"info": "ok"}):
            fixture._options()
        self.assertEqual(self.connect.call_args_list, [call(("127.0.0.1", 17081), timeout=10)] * 2)
        self.assertEqual((fixture.result["options"], fixture.result["info"]), ("ok", "ok"))


if __name__ == "__main__":
    unittest.main()
