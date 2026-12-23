"""Synthetic controller staging tests. No WSL, builds or actual profiles."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


PROJECT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT / "tools/graphics/radio_peer"))
import stage_controller as stage


DATA = b"synthetic wrapper" * 10000
HASH = hashlib.sha256(DATA).hexdigest()
RELATIVE = "tmp/bluez-controller.AbCd1234/bt-controller"
WSL_ROOT = b"/other mount/c/workspaces/GR86 fixture"
FULL = WSL_ROOT + b"/" + RELATIVE.encode("ascii")
RECORDS = [
    b"H4_CREDIT=ok H4_RESET=ok H4_READ_LOCAL_VERSION=ok INQUIRY_TYPE=ok",
    b"H4_BOUNDS=ok CLASSIC_LINK=ok ACL_CREDITS=ok L2CAP_ECHO=both DISCONNECT=ok",
    b"CONTROLLER_PATH=" + FULL,
    HASH.encode("ascii") + b"  " + FULL,
]


class Staging(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="bluez-stage-test.", dir=PROJECT / "tmp")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.tmp = self.root / "tmp"
        self.home = self.tmp / "a14-home"
        self.home.mkdir(parents=True)
        self.profile = self.home / "controller.json"
        self.profile.write_bytes(b"original")
        self.lock = self.tmp / "qemu_slot.lock"
        self.binary = self.root / RELATIVE
        self.src = self.root / "tools/graphics/radio_peer"
        self.src.mkdir(parents=True)
        for name in ("stage_controller.py", "build_controller.sh", "bluez_peer.c", "test_bluez_acl.py"):
            (self.src / name).write_bytes(b"fixture")
        (self.tmp / "hci-reference").mkdir()
        (self.tmp / "hci-reference/bluez-5.88.tar.xz").write_bytes(b"fixture")
        self.records = RECORDS.copy()
        self.on_build = self.make_binary
        mock = patch.object(stage.subprocess, "run", side_effect=self.fake_wsl)
        self.run_wsl = mock.start()
        self.addCleanup(mock.stop)

    def make_binary(self):
        self.binary.parent.mkdir(exist_ok=True)
        self.binary.write_bytes(DATA)

    def fake_wsl(self, command, **options):
        self.assertEqual(options["cwd"], self.root)
        self.assertEqual(options["stdin"], subprocess.DEVNULL)
        self.assertEqual(options["stdout"], subprocess.PIPE)
        self.assertEqual(options["stderr"], subprocess.DEVNULL)
        self.assertTrue(options["check"])
        self.assertFalse(options.get("shell"))
        self.assertGreater(options["timeout"], 0)
        self.assertEqual(command[:4], ["wsl.exe", "-d", "Ubuntu", "--"])
        if command[4:] == ["pwd", "-P"]:
            return SimpleNamespace(stdout=WSL_ROOT + b"\r\n")
        self.assertEqual(command[4:], ["bash", "tools/graphics/radio_peer/build_controller.sh",
                                       "--check"])
        self.on_build()
        return SimpleNamespace(stdout=b"\r\n".join(self.records) + b"\r\n")

    def unchanged(self):
        self.assertEqual(self.profile.read_bytes(), b"original")
        self.assertEqual(list(self.home.iterdir()), [self.profile])
        self.assertFalse(self.lock.exists())

    def test_atomic_commit_in_same_directory_under_reservation(self):
        replace = os.replace

        def commit(src, dst):
            self.assertEqual(dst, self.profile)
            self.assertEqual(src.parent, self.home)
            self.assertEqual(self.profile.read_bytes(), b"original")
            self.assertTrue(self.lock.exists())
            self.assertEqual(json.loads(src.read_text("ascii")), {"file": RELATIVE, "sha256": HASH})
            replace(src, dst)

        with patch.object(stage.os, "replace", side_effect=commit) as swap:
            self.assertEqual(stage._stage(self.root), HASH)
        swap.assert_called_once()
        self.assertEqual(self.run_wsl.call_count, 2)
        self.assertEqual(json.loads(self.profile.read_text("ascii")), {"file": RELATIVE, "sha256": HASH})
        self.assertEqual(list(self.home.iterdir()), [self.profile])
        self.assertFalse(self.lock.exists())

    def test_first_stage(self):
        self.profile.unlink()
        self.home.rmdir()
        stage._stage(self.root)
        self.assertEqual(json.loads(self.profile.read_text("ascii"))["file"], RELATIVE)

    def test_active_before_or_during_build(self):
        self.lock.write_bytes(b"busy")
        with self.assertRaisesRegex(stage.StageError, "slot_busy"):
            stage._stage(self.root)
        self.run_wsl.assert_not_called()
        self.assertEqual(self.lock.read_bytes(), b"busy")
        self.lock.unlink()

        def concurrent_start():
            self.make_binary()
            self.lock.write_bytes(b"new owner")

        self.on_build = concurrent_start
        with self.assertRaisesRegex(stage.StageError, "slot_busy"):
            stage._stage(self.root)
        self.assertEqual(self.lock.read_bytes(), b"new owner")
        self.assertEqual(self.profile.read_bytes(), b"original")

    def test_reject_incomplete_or_unrelated_output(self):
        self.on_build = lambda: None
        bad = [RECORDS[1:], RECORDS[:1] + RECORDS[2:], RECORDS + [RECORDS[3]],
               [RECORDS[0], RECORDS[1].replace(b"both", b"one"), *RECORDS[2:]],
               RECORDS[:3] + [RECORDS[3].replace(b"AbCd1234", b"ZZZZ1234")],
               RECORDS[:3] + [b"x" + RECORDS[3][1:]]]
        for path in (FULL + b".exe", FULL.replace(WSL_ROOT, b"/unrelated"),
                     FULL.replace(b"AbCd1234", b"../other"), FULL.replace(b"AbCd1234", b"short"),
                     FULL.replace(b"/tmp/", b"/tmp/other/../tmp/")):
            bad.append([line.replace(FULL, path) for line in RECORDS])
        for i, records in enumerate(bad):
            with self.subTest(case=i):
                self.records = records
                with self.assertRaises(stage.StageError):
                    stage._stage(self.root)
                self.unchanged()

    def test_stale_build(self):
        self.make_binary()
        with self.assertRaisesRegex(stage.StageError, "stale_build"):
            stage._stage(self.root)
        self.unchanged()

    def test_digest_mismatch(self):
        self.records[-1] = b"0" * 64 + RECORDS[-1][64:]
        with self.assertRaisesRegex(stage.StageError, "digest_mismatch"):
            stage._stage(self.root)
        self.unchanged()

    def test_invalid_wsl_directory_never_builds(self):
        for cwd in (b"", b"/", b"relative", b"/a/../b", b"/a\n/b"):
            self.run_wsl.side_effect = None
            self.run_wsl.return_value = SimpleNamespace(stdout=cwd)
            with self.assertRaisesRegex(stage.StageError, "wsl_cwd"):
                stage._stage(self.root)
            self.assertEqual(self.run_wsl.call_args.args[0][4:], ["pwd", "-P"])
            self.unchanged()

    def test_destination_rechecked_after_build(self):
        def changed_profile():
            self.make_binary()
            os.link(self.profile, self.tmp / "other")

        self.on_build = changed_profile
        with self.assertRaisesRegex(stage.StageError, "unsafe_path"):
            stage._stage(self.root)
        self.unchanged()

    def test_missing_binary(self):
        self.on_build = lambda: None
        with self.assertRaises(FileNotFoundError):
            stage._stage(self.root)
        self.unchanged()

    def test_failed_replace_cleans_pending_and_releases_slot(self):
        with patch.object(stage.os, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                stage._stage(self.root)
        self.unchanged()

    def test_linked_profile_and_binary(self):
        link = self.tmp / "other"
        os.link(self.profile, link)
        with self.assertRaisesRegex(stage.StageError, "unsafe_path"):
            stage._stage(self.root)
        self.run_wsl.assert_not_called()
        self.unchanged()
        link.unlink()

        def linked_binary():
            self.make_binary()
            os.link(self.binary, link)

        self.on_build = linked_binary
        with self.assertRaisesRegex(stage.StageError, "unsafe_path"):
            stage._stage(self.root)
        self.unchanged()

    def test_reparse_point_or_symlink(self):
        # Windows may restrict symlink creation. Exercise both metadata
        # forms without requiring privileges or redirecting any real path.
        lstat = Path.lstat
        for path in (self.home, self.profile, self.src, self.src / "bluez_peer.c"):
            for mode, attrs in ((stat.S_IFLNK, 0), (lstat(path).st_mode, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
                def redirect(p):
                    if p == path:
                        return SimpleNamespace(st_mode=mode, st_nlink=1, st_file_attributes=attrs)
                    return lstat(p)

                with patch.object(Path, "lstat", redirect):
                    with self.assertRaisesRegex(stage.StageError, "unsafe_path"):
                        stage._stage(self.root)
                self.run_wsl.assert_not_called()
                self.unchanged()

    def test_no_build_failure_details_on_console(self):
        for failure in (subprocess.CalledProcessError(1, "private path", output=b"fixture"),
                        subprocess.TimeoutExpired("private path", 2), OSError("private path")):
            self.run_wsl.side_effect = failure
            out = StringIO()
            with patch.object(stage, "ROOT", self.root), patch.object(sys, "argv", ["stage"]), \
                    redirect_stdout(out), redirect_stderr(out):
                self.assertEqual(stage.main(), 1)
            self.assertIn(out.getvalue(), ("GR86_BLUEZ_STAGE=wsl_failed\n",
                                           "GR86_BLUEZ_STAGE=local_io_failed\n"))
            self.unchanged()


if __name__ == "__main__":
    unittest.main()
