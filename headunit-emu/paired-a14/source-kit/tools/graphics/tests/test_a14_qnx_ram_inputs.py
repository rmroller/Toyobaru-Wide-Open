"""Synthetic inputs only. Do not enter the launcher or start a guest."""
from collections import Counter
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch


GRAPHICS = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(GRAPHICS), *sys.path]):
    import probe_qnx_vmvga_emmc_es1370_busproxy_persistent as probe


class RamInputsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(
            prefix="qnx-ram-test-", dir=GRAPHICS.parents[1] / "tmp")))
        self.store = self.root / "ram"
        self.store.mkdir()
        self.source = {name: self.root / name for name in ("qnx-root", "helper", "host-ifs", "card")}
        for name, path in self.source.items():
            path.write_bytes(b"fixture\x00" + name.encode("ascii"))
        self.paths = self.source.copy()
        self.helper = hashlib.sha256(self.source["helper"].read_bytes()).hexdigest()
        pin = hashlib.sha256(self.source["card"].read_bytes()).hexdigest()
        self.enterContext(patch.object(probe, "CARD_SHA256", pin))
        self.report = self.enterContext(patch.object(probe, "print", create=True))

    def test_one_source_read_and_one_independent_destination_read_per_file(self):
        opened = Counter()
        original = Path.open

        def counted(path, mode, *args, **kwargs):
            opened[path, mode] += 1
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", counted), patch.object(probe, "time") as timer:
            timer.monotonic.side_effect = (10, 10.5, 10.75)
            result = probe._verify_qnx_inputs(self.paths, self.helper, store=self.store)
        self.assertEqual(result, self.helper)
        expected = Counter()
        for name, source in self.source.items():
            target = self.store / name
            expected[source, "rb"] = expected[target, "xb"] = expected[target, "rb"] = 1
            self.assertEqual(self.paths[name], target)
            self.assertEqual(source.read_bytes(), target.read_bytes())
            self.assertFalse(target.stat().st_mode & 0o222)
        self.assertEqual(opened, expected)
        self.assertEqual(self.report.call_args_list, [
            call("GR86_RAM_INPUTS_VERIFIED=4 elapsed_ms=500", flush=True),
            call("GR86_QNX_INPUT_CHECKS_COMPLETE=1 elapsed_ms=750", flush=True),
        ])

    def test_existing_copy_is_never_replaced(self):
        target = self.store / "helper"
        target.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            probe._verify_qnx_inputs(self.paths, self.helper, store=self.store)
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(self.paths, self.source)
        self.report.assert_not_called()

    def test_bad_readback_stops_before_pin_checks(self):
        original = Path.open

        def corrupt(path, mode, *args, **kwargs):
            if path == self.store / "qnx-root" and mode == "rb":
                path.chmod(0o600)
                with original(path, "wb") as out:
                    out.write(b"wrong")
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", corrupt), self.assertRaisesRegex(ValueError, "RAM copy mismatch"):
            probe._verify_qnx_inputs(self.paths, self.helper, store=self.store)
        self.assertEqual(self.paths, self.source)
        self.report.assert_not_called()

    def test_identical_source_bytes_do_not_substitute_for_destination_readback(self):
        original = Path.open

        def redirected(path, mode, *args, **kwargs):
            if path == self.store / "helper" and mode == "rb":
                path = self.source["helper"]
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", redirected), self.assertRaisesRegex(ValueError, "RAM copy changed"):
            probe._verify_qnx_inputs(self.paths, self.helper, store=self.store)
        self.assertEqual(self.paths, self.source)
        self.report.assert_not_called()

    def test_changed_destination_after_readback_is_rejected(self):
        def change(*_, **kwargs):
            target = self.store / "helper"
            target.chmod(0o600)
            target.write_bytes(b"changed")
            target.chmod(0o400)

        self.report.side_effect = change
        with self.assertRaisesRegex(ValueError, "RAM copy changed for helper"):
            probe._verify_qnx_inputs(self.paths, self.helper, store=self.store)
        self.report.assert_called_once()
        self.assertEqual(self.paths, self.source)

    def test_pins_are_rechecked_independently_on_new_attempts(self):
        probe._verify_qnx_inputs(self.paths, self.helper, store=self.store)
        for name in ("card", "helper"):
            with self.subTest(name=name):
                store = self.root / ("second-" + name)
                store.mkdir()
                before = self.source[name].read_bytes()
                self.source[name].write_bytes(b"changed")
                self.report.reset_mock()
                paths = self.source.copy()
                with self.assertRaisesRegex(ValueError, name + " hash changed"):
                    probe._verify_qnx_inputs(paths, self.helper, store=store)
                self.assertEqual(paths, self.source)
                self.report.assert_called_once()
                self.source[name].write_bytes(before)

    def test_direct_files_still_require_both_pins_without_ram_reports(self):
        self.assertEqual(probe._verify_qnx_inputs(self.paths, self.helper), self.helper)
        with self.assertRaisesRegex(ValueError, "helper hash changed"):
            probe._verify_qnx_inputs(self.paths, "0" * 64)
        self.source["card"].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "card hash changed"):
            probe._verify_qnx_inputs(self.paths, self.helper)
        self.assertEqual(self.paths, self.source)
        self.report.assert_not_called()


if __name__ == "__main__":
    unittest.main()
