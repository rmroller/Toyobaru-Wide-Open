"""The diagnostic UART never uses the factory telephone or console stream."""
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_phone_port as port


class PhonePortTests(unittest.TestCase):
    def test_one_chardev_and_no_console_or_hydra_reassignment(self):
        listener = Mock()
        listener.getsockname.return_value = ("127.0.0.1", 40014)
        with patch.object(port, "_listener", return_value=listener):
            check = port.PhonePortCheck(Path("unused"))
        self.addCleanup(check.close)
        cmd = ["qemu", "-append", "console=ttyS0 gr86.receiver_link=1",
               "-serial", "file:console", "-serial", "chardev:hydra_uart"]
        for broken in (cmd[:-2], [*cmd[:-1], "null"], [*cmd, "-device", "pci-serial"]):
            with self.assertRaises(ValueError):
                check.attach(broken)
        check.attach(cmd)
        self.assertEqual([cmd[i+1] for i, x in enumerate(cmd) if x == "-serial"],
                         ["file:console", "chardev:hydra_uart"])
        self.assertIn("host=127.0.0.1,port=40014,server=off", cmd[-3])
        self.assertIn("gr86.phone_port_check=1", cmd[2].split())
        self.assertTrue(cmd[-1].startswith("pci-serial,"))
        with self.assertRaises(ValueError):
            check.attach(cmd)

    def test_fixed_messages_may_cross_read_boundaries(self):
        stream = Mock()
        stream.recv.side_effect = [socket.timeout(), b"GR86-", b"PORT-HELLO\n",
                                   b"GR86-PORT-", b"DONE\n"]
        port.exchange(stream, lambda: True)
        stream.sendall.assert_called_once_with(b"GR86-PORT-READY\n")

    def test_open_socket_or_other_serial_data_never_implies_confirmation(self):
        for fragment in (b"", b"\x00", b"GR86-PORT-DONE\n", b"\r\n"):
            stream = Mock()
            stream.recv.return_value = fragment
            with self.assertRaises(ValueError):
                port.exchange(stream, lambda: True)
            stream.sendall.assert_not_called()
        with self.assertRaises(TimeoutError):
            port.exchange(stream, lambda: False)

    def test_cancellation_between_records(self):
        stream = Mock()
        stream.recv.return_value = b"GR86-PORT-HELLO\n"
        with self.assertRaises(TimeoutError):
            port.exchange(stream, Mock(side_effect=[True, False]))
        stream.sendall.assert_not_called()
