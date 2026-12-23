"""Offline tests for the opt-in QNX capture. Uses synthetic files only."""

from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import probe_qnx_vmvga_emmc_dualpair as pair
import probe_qnx_vmvga_emmc_es1370_busproxy_persistent as probe


HEADER = struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, 65536, 1)
RECORD = struct.pack("<IIII", 0, 1, 14, 14) + bytes(14)


class RamTapTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[2] / "tmp/panel-linux"
        scratch.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name) / "out"
        self.root = Path(temp.name) / "ram"
        self.run_dir.mkdir()
        self.root.mkdir()
        self.target = self.run_dir / "qnx-link.pcap"
        self.live = self.root / self.target.name
        self.mount = ["tmpfs", str(self.root), "tmpfs", "rw,noexec,nosuid,nodev"]
        self.log = io.StringIO()
        redirect = redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def tap(self, *, mode=0o700, capacity=64 << 20, mounts=None):
        # The host tests need neither Unix directory modes nor a real mount.
        original = Path.stat

        def fake_stat(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path != self.root:
                return result
            return os.stat_result(((result.st_mode & ~0o777) | mode, *result[1:]))

        with patch.object(probe.RamFactoryTap, "root", self.root), \
                patch.object(Path, "stat", fake_stat), \
                patch.object(probe.shutil, "disk_usage", return_value=SimpleNamespace(total=capacity)):
            return probe.RamFactoryTap(self.run_dir, [self.mount] if mounts is None else mounts)

    def test_normal_rpc_return_waits_for_shutdown_and_preserves_bytes(self):
        def session():
            with self.tap() as tap:
                self.assertEqual(tap.path, self.live)
                self.live.write_bytes(HEADER)
                try:
                    self.assertFalse(self.target.exists())
                    return "returned"
                finally:
                    with self.live.open("ab") as stream:
                        stream.write(RECORD)
                    self.assertFalse(self.target.exists())

        self.assertEqual(session(), "returned")
        self.assertEqual(self.target.read_bytes(), HEADER + RECORD)
        self.assertEqual(self.log.getvalue().splitlines(), [
            "GR86_QNX_RAM_FACTORY_TAP=1", "GR86_QNX_RAM_FACTORY_TAP_SAVED=1 bytes=54"])
        self.assertEqual(list(self.run_dir.iterdir()), [self.target])

    def test_bad_mount_is_not_a_shared_fallback(self):
        for kwargs in (dict(mounts=[]), dict(mounts=[self.mount] * 2),
                       dict(mounts=[[*self.mount[:2], "ext4", self.mount[3]]]),
                       dict(mounts=[[*self.mount[:3], "rw,nosuid,nodev"]]),
                       dict(capacity=128 << 20), dict(mode=0o755)):
            with self.subTest(kwargs=kwargs), self.assertRaises(RuntimeError):
                self.tap(**kwargs)

    def test_capture_failure_never_masks_an_existing_guest_failure(self):
        with self.assertRaisesRegex(RuntimeError, "original failure"):
            with self.tap() as tap:
                tap.stderr(tap.write_error)
                raise RuntimeError("original failure")
        self.assertFalse(self.target.exists())
        self.assertNotIn("SAVED", self.log.getvalue())

    def test_split_write_error_even_after_a_whole_record(self):
        with self.assertRaisesRegex(probe.FactoryTapError, "drain") as caught:
            with self.tap() as tap:
                self.live.write_bytes(HEADER + RECORD)
                tap.stderr(tap.write_error[:17])
                tap.stderr(tap.write_error[17:])
        self.assertIn("write failure", str(caught.exception.__cause__))
        self.assertFalse(self.target.exists())
        self.assertNotIn("SAVED", self.log.getvalue())

    def test_reject_missing_or_truncated_capture(self):
        for content in (None, b"", bytes(24), HEADER + RECORD[:10],
                        HEADER + RECORD[:-1], HEADER + struct.pack("<IIII", 0, 0, 1, 2)):
            with self.subTest(size=None if content is None else len(content)), self.assertRaises(probe.FactoryTapError):
                with self.tap():
                    if content is not None:
                        self.live.write_bytes(content)
            self.live.unlink(missing_ok=True)
            self.assertFalse(self.target.exists())

    def test_copy_error_leaves_no_staged_or_final_file(self):
        with patch.object(probe.shutil, "copyfileobj", side_effect=OSError("full")), \
                self.assertRaisesRegex(probe.FactoryTapError, "drain") as caught:
            with self.tap():
                self.live.write_bytes(HEADER + RECORD)
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertEqual(list(self.run_dir.iterdir()), [])
        self.assertNotIn("SAVED", self.log.getvalue())

    def test_refuse_occupied_capture_and_late_collision(self):
        self.live.write_bytes(HEADER)
        with self.assertRaises(FileExistsError):
            self.tap()
        self.live.unlink()
        with self.assertRaisesRegex(probe.FactoryTapError, "drain"):
            with self.tap():
                self.live.write_bytes(HEADER + RECORD)
                self.target.write_bytes(HEADER)
        self.assertEqual(self.target.read_bytes(), HEADER)
        self.assertEqual(list(self.run_dir.iterdir()), [self.target])

    def test_both_parsers_reject_missing_prerequisites_before_io(self):
        for runner in (pair, probe):
            fields = ["qemu", "roms", "fhi", "qnx-root", "helper", "host-ifs", "card", "output"]
            if runner is pair:
                fields += ["qnx-probe", "linux-kernel", "linux-disks"]
            argv = ["test", "--ram-factory-tap", "--integrated-cid", "--control-dir", "unused"]
            argv += ["--" + field + "=unused" for field in fields]
            for option in ("--ram-qnx-inputs", "--passive-stock-observation"):
                error = io.StringIO()
                with self.subTest(runner=runner.__name__, option=option), \
                        patch("sys.argv", argv + [option]), redirect_stderr(error), \
                        patch("subprocess.Popen", side_effect=AssertionError("unexpected launch")), \
                        self.assertRaises(SystemExit) as exit_status:
                    runner.main()
                self.assertEqual(exit_status.exception.code, 2)
                self.assertIn("RAM factory capture requires", error.getvalue())


if __name__ == "__main__":
    unittest.main()
