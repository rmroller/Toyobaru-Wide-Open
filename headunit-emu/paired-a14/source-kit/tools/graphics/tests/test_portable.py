"""Offline fixture tests for the portable pin chain. Never access a guest or device."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.graphics.portable import usb_observer as usb
from tools.graphics.portable import pin_runtime as pins


class LocalProfiles(unittest.TestCase):
    def setUp(self):
        base = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "tmp"))
        self.root = Path(base)
        self.home = self.root / "tmp/a14-home"
        self.home.mkdir(parents=True)
        self.enterContext(patch.object(usb, "SIZE", 512))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        previous = None
        for number, name in enumerate(("projection", "tel-profile", "receiver"), 1):
            file = "tmp/stock-linux-pair." + str(number)*8 + "/root-air-transmitter.img"
            target = self.root / file
            target.parent.mkdir()
            target.write_bytes(bytes([number])*512)
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            self.tip = {"file": file, "sha256": digest}
            item = {"linux": self.tip}
            if previous:
                item["base_sha256"] = previous
            else:
                item["board"] = usb.BOARD
            (self.home / (name + ".json")).write_text(json.dumps(item))
            previous = digest

    def test_usb_observer_pin_is_idempotent(self):
        with patch.object(usb, "verify_snapshot") as check:
            usb.prepare(self.root)
            usb.prepare(self.root)
        self.assertEqual(check.call_count, 2)
        self.assertEqual(json.loads((self.home / "usb-stock.json").read_text()),
                         {"base_sha256": self.tip["sha256"], "linux": self.tip})

    def test_stale_parent_and_changed_image_are_rejected(self):
        name = self.home / "receiver.json"
        item = json.loads(name.read_text())
        item["base_sha256"] = "0"*64
        name.write_text(json.dumps(item))
        with self.assertRaisesRegex(ValueError, "Stale base"):
            usb.prepare(self.root)
        (self.root / "tmp/stock-linux-pair.11111111/root-air-transmitter.img").write_bytes(bytes(512))
        with self.assertRaisesRegex(ValueError, "Changed image"):
            usb.prepare(self.root)
        self.assertFalse((self.home / "usb-stock.json").exists())

    def test_busy_and_wrong_observer_refuse_to_publish(self):
        lock = self.root / "tmp/qemu_slot.lock"
        lock.touch()
        with self.assertRaisesRegex(ValueError, "active emulator"):
            usb.prepare(self.root)
        lock.unlink()
        with patch.object(usb, "verify_snapshot", side_effect=ValueError("observer")):
            with self.assertRaisesRegex(ValueError, "observer"):
                usb.prepare(self.root)
        self.assertFalse((self.home / "usb-stock.json").exists())

    def test_pin_requires_both_format_and_expected_hash(self):
        target = self.root / "local-build"
        target.write_bytes(b"MZfixture")
        expected = hashlib.sha256(target.read_bytes()).hexdigest()
        with patch.object(pins, "ROOT", self.root):
            self.assertEqual(pins.verified(target.name, expected.upper(), b"MZ"), expected)
            with self.assertRaisesRegex(ValueError, "format"):
                pins.verified(target.name, expected, b"\x7fELF")
            with self.assertRaisesRegex(ValueError, "differs"):
                pins.verified(target.name, "0"*64, b"MZ")
