import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_emulator_backup as backup


class BackupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.source = self.tmp / "stock-linux-pair.aaaa0000"
        self.base = self.tmp / "stock-linux-pair.bbbb1111" / "root-air-transmitter.img"
        self.target = self.tmp / "stock-linux-pair.cccc2222"
        self.archive = self.tmp / "usb-stock-tools" / "bench.zip"
        for d in (self.source, self.base.parent, self.archive.parent):
            d.mkdir()
        self.base.write_bytes(b"base")
        (self.source / "whpx-owner").write_text("WHPX Linux disposable peer\n")
        for name in backup.FILES:
            (self.source / name).write_bytes((name * 20).encode())
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(backup, "TMP", self.tmp))
        stack.enter_context(patch.object(backup, "backing", return_value=self.base))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def test_roundtrip_and_scope(self):
        backup.make_backup(self.source, self.archive)
        with zipfile.ZipFile(self.archive) as f:
            index = json.loads(f.read("manifest.json"))
        self.assertEqual(index["scope"], "stopped-linux-files-only")
        backup.restore_backup(self.archive, self.target)
        for name in backup.FILES:
            self.assertEqual((self.source / name).read_bytes(), (self.target / name).read_bytes())
        with self.assertRaisesRegex(ValueError, "already exists"):
            backup.restore_backup(self.archive, self.target)

    def test_same_size_change_during_write_detected_by_readback(self):
        original = zipfile.ZipFile.write

        def change(z, path, arcname):
            if arcname == "vdf.img":
                path.write_bytes(b"X" * path.stat().st_size)
            return original(z, path, arcname=arcname)

        with patch.object(zipfile.ZipFile, "write", change):
            with self.assertRaisesRegex(ValueError, "archive readback differs"):
                backup.make_backup(self.source, self.archive)

    def test_changed_base_blocks_restore(self):
        backup.make_backup(self.source, self.archive)
        self.base.write_bytes(b"new base")
        with self.assertRaisesRegex(ValueError, "backing file changed"):
            backup.restore_backup(self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_duplicate_entry_blocks_restore(self):
        backup.make_backup(self.source, self.archive)
        with warnings.catch_warnings(), zipfile.ZipFile(self.archive, "a") as z:
            warnings.simplefilter("ignore", UserWarning)
            z.writestr("vdf.img", b"other")
        with self.assertRaisesRegex(ValueError, "backup entries differ"):
            backup.restore_backup(self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_busy_refuses_archive(self):
        (self.tmp / "qemu_slot.lock").touch()
        with self.assertRaisesRegex(ValueError, "still reserved"):
            backup.make_backup(self.source, self.archive)
        self.assertFalse(self.archive.exists())


if __name__ == "__main__":
    unittest.main()
