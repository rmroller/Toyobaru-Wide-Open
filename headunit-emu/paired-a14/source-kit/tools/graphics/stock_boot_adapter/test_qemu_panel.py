"""Offline tests for the one-session panel. No QEMU, guest or UI needed."""
import os
import socket
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from qemu_panel import QemuPanel


class TestPanel(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[3] / "tmp")
        self.addCleanup(self.work.cleanup)
        self.panel = QemuPanel(Path(self.work.name))
        self.guest = self.panel.child.dup()
        self.guest.settimeout(2)
        self.addCleanup(self.guest.close)
        self.panel.start()
        self.addCleanup(self.panel.finish)

    def expect(self, state):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if (self.panel.folder / "state").read_text().strip() == state:
                return
            time.sleep(0.02)
        self.fail("panel status did not reach " + state)

    def test_guest_driven_release(self):
        self.guest.sendall(b"R")
        self.expect("ready")
        for _ in range(2):
            self.panel.request.write_bytes(b"HOME")
            self.assertEqual(self.guest.recv(1), b"H")
            self.expect("down")
            self.guest.sendall(b"H")
            self.assertEqual(self.guest.recv(1), b"h")
            self.expect("up")
            self.guest.sendall(b"h")
            self.expect("consumed")
        self.guest.close()
        self.expect("closed")

    def test_stale_and_invalid_commands_dropped(self):
        self.panel.request.write_bytes(b"HOME")
        self.guest.sendall(b"R")
        self.expect("ready")
        self.assertFalse(self.panel.request.exists())
        self.guest.settimeout(0.2)
        for data in (b"H", b"HOME\n", b"unknown", b"HOME" * 40, b"FACTORY", b"DEALER"):
            self.panel.request.write_bytes(data)
            with self.assertRaises(socket.timeout):
                self.guest.recv(1)
            self.assertFalse(self.panel.request.exists())

    def test_only_complete_gesture_echo_rearms(self):
        self.guest.sendall(b"M")
        self.expect("ready")
        for name, code in ((b"FACTORY", b"F"), (b"DEALER", b"D")):
            self.panel.request.write_bytes(name)
            self.assertEqual(self.guest.recv(1), code)
            self.expect("busy")
            self.guest.sendall(b"h")
            self.panel.request.write_bytes(b"HOME")
            self.guest.sendall(code)
            self.expect("consumed")
            self.assertFalse(self.panel.request.exists())
        self.panel.request.write_bytes(b"HOME")
        self.assertEqual(self.guest.recv(1), b"H")
        self.guest.sendall(b"H")
        self.assertEqual(self.guest.recv(1), b"h")
        self.guest.sendall(b"h")
        self.expect("consumed")

    def test_receiver_restart_discards_gesture_and_does_not_replay(self):
        self.guest.sendall(b"M")
        self.expect("ready")
        self.panel.request.write_bytes(b"DEALER")
        self.assertEqual(self.guest.recv(1), b"D")
        self.panel.request.write_bytes(b"FACTORY")
        self.guest.sendall(b"RD")
        self.expect("ready")
        self.assertFalse(self.panel.request.exists())
        self.guest.settimeout(0.2)
        with self.assertRaises(socket.timeout):
            self.guest.recv(1)

    def test_navigation_claim_excludes_an_overlapping_chord(self):
        self.guest.sendall(b"M")
        self.expect("ready")
        self.panel.navigation.parent.mkdir()
        self.panel.navigation.write_bytes(b"FACTORY_EXIT")
        self.panel.request.write_bytes(b"DEALER")
        self.guest.settimeout(0.2)
        with self.assertRaises(socket.timeout):
            self.guest.recv(1)
        self.assertFalse(self.panel.request.exists())
        self.assertEqual(self.panel.navigation.read_bytes(), b"FACTORY_EXIT")
        self.expect("ready")

    def test_transient_state_replacement_failure_never_replays(self):
        self.guest.sendall(b"M")
        self.expect("ready")
        fail = {"busy": 12, "consumed": 12}
        replace = os.replace

        def held(temp, target):
            state = temp.read_text(encoding="ascii").strip()
            if fail.get(state, 0):
                fail[state] -= 1
                raise PermissionError()
            return replace(temp, target)

        with patch("qemu_panel.os.replace", side_effect=held):
            self.panel.request.write_bytes(b"FACTORY")
            self.assertEqual(self.guest.recv(1), b"F")
            self.expect("busy")
            self.guest.sendall(b"F")
            self.expect("consumed")
            self.assertEqual(fail, {"busy": 0, "consumed": 0})
            self.panel.request.write_bytes(b"DEALER")
            self.assertEqual(self.guest.recv(1), b"D")
            self.guest.sendall(b"D")
            self.expect("consumed")


if __name__ == "__main__":
    unittest.main()
