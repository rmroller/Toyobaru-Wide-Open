"""Regression checks for VM console command status."""
import socket
import sys
import unittest
from unittest.mock import Mock, patch

import vm_console


class VmConsoleStatusTest(unittest.TestCase):
    def test_missing_marker_fails_after_sending_all_commands(self):
        console = Mock()
        console.recv.side_effect = socket.timeout
        with patch.object(vm_console.socket, "create_connection", return_value=console), \
                patch.object(vm_console.time, "sleep"), \
                patch.object(sys, "argv", ["vm_console.py", "--marker-timeout", "0",
                                           "--wait", "0", "--quiet", "first", "second"]):
            status = vm_console.main()
        self.assertEqual(status, 1)
        self.assertEqual(console.sendall.call_count, 4)

    def test_observed_marker_succeeds(self):
        console = Mock()
        console.recv.side_effect = [socket.timeout(), b"R3M0X", socket.timeout()]
        with patch.object(vm_console.socket, "create_connection", return_value=console), \
                patch.object(vm_console.time, "sleep"), \
                patch.object(vm_console.time, "time", side_effect=[0, 0, 0, 1]), \
                patch.object(sys, "argv", ["vm_console.py", "--wait", "0", "--quiet", "true"]):
            status = vm_console.main()
        self.assertEqual(status, 0)


if __name__ == "__main__":
    unittest.main()
