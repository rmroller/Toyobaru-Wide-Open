"""Mock the entire Win32 boundary before asking for a virtual comparison."""

import asyncio
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "radio_peer"))
try:
    import bench_confirm
finally:
    sys.path.pop(0)


class Dialog:
    answer = 6
    waiting = False
    timer = 1
    cleaned = False
    format_ok = False
    closed = False

    def __init__(self):
        self.opened = threading.Event()

    def SetTimer(self, window, token, interval, callback):
        self.check = callback
        return self.timer

    def MessageBoxW(self, owner, body, title, flags):
        self.worker = threading.get_native_id()
        self.format_ok = ("GR86 A14 QEMU display" in body and
                          "\n\n000042\n\n" in body and "000042" not in title and
                          flags & 0xF == 3 and flags & 0x300 == 0x100)
        self.opened.set()
        if self.waiting:
            for _ in range(200):
                self.check()
                if self.closed:
                    break
                threading.Event().wait(0.005)
        if self.answer is None:
            raise OSError("synthetic error")
        return self.answer

    def EnumThreadWindows(self, thread_id, callback, param):
        if self.worker == thread_id == threading.get_native_id():
            return callback(123, param)
        return False

    def PostMessageW(self, window, message, wparam, lparam):
        self.closed = (window, message, wparam, lparam) == (123, 0x10, 0, 0)
        return self.closed

    def KillTimer(self, window, token):
        self.cleaned = token == self.timer
        return self.cleaned


class ComparisonTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dialog = Dialog()
        self.api = self.enterContext(patch.object(
            bench_confirm, "_win32", return_value=(self.dialog, lambda f: f, lambda f: f)))
        self.enterContext(patch.object(bench_confirm, "_WINDOWS", True))

    async def test_only_explicit_yes_and_default_no(self):
        for answer in (7, 2, 0, 1, 6):
            self.dialog.answer = answer
            self.assertIs(await bench_confirm.compare(42), answer == 6)
            self.assertTrue(self.dialog.format_ok and self.dialog.cleaned)
        self.assertIs(await bench_confirm.compare(0), True)
        self.assertIs(await bench_confirm.compare(999999), True)

    async def test_invalid_values_and_platform_never_open(self):
        for value in (-1, 1000000, True, 1.0, "000042", None, object()):
            self.assertIs(await bench_confirm.compare(value), False)
        with patch.object(bench_confirm, "_WINDOWS", False):
            self.assertIs(await bench_confirm.compare(42), False)
        self.assertFalse(self.api.called)

    async def test_errors_reject_without_output(self):
        output = StringIO()
        with redirect_stderr(output), redirect_stdout(output):
            self.dialog.timer = 0
            self.assertIs(await bench_confirm.compare(42), False)
            self.assertFalse(self.dialog.opened.is_set())
            self.dialog.timer = 1
            self.dialog.answer = None
            self.assertIs(await bench_confirm.compare(42), False)
            self.assertTrue(self.dialog.cleaned)
        self.assertTrue(output.getvalue() == "")

    @unittest.skipUnless(hasattr(asyncio, "timeout"), "Requires Python 3.11 asyncio.timeout")
    async def test_cancellation_closes_only_owned_dialog_and_discards_late_yes(self):
        self.dialog.waiting = True
        task = asyncio.create_task(bench_confirm.compare(42))
        async with asyncio.timeout(2):
            while not self.dialog.opened.is_set():
                await asyncio.sleep(0.001)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(self.dialog.closed and self.dialog.cleaned)


if __name__ == "__main__":
    unittest.main()
