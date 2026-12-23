"""The portable base and update fixture need only the three clean A14 inputs."""

from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from tools.graphics import prepare_qnx_base_card as base
from tools.graphics import prepare_qnx_update_card as update

SECOND = ROOT / "tmp/a14/NAVIHVOS_mount_qnxrootfs_2.sh.bin"
SOURCES = (base.ROOT_IMAGE, base.SELECTOR, SECOND)
MIB = 1 << 20


def region(stream, start, mib):
    h = hashlib.sha256()
    stream.seek(start * MIB)
    for _ in range(mib):
        part = stream.read(MIB)
        if len(part) != MIB:
            raise ValueError("truncated fixture")
        h.update(part)
    return h.hexdigest()


class PathTests(unittest.TestCase):
    def test_reject_unrelated_output(self):
        runs = ROOT / "tmp/qnx-linux-vmvga-runs"
        for path in (base.ROOT_IMAGE, runs / "card.img", runs / "input-1234/card.img",
                     runs / ("input-" + "f" * 32) / "other.img"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                base._allowed_output(path)

    def test_fixture_ids_are_separate_and_repeatable(self):
        roles = ("disk", "boot", "data", "pdm", "log")
        self.assertEqual(len({base._id(role) for role in roles}), len(roles))
        self.assertEqual(base._id("boot"), base._id("boot"))


@unittest.skipUnless(hasattr(os, "memfd_create") and all(p.is_file() for p in SOURCES),
                     "requires the three clean A14 inputs and Linux memfd")
class PortableCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.base = stack.enter_context(os.fdopen(os.memfd_create("gr86-test-base"), "w+b"))
        cls.pair = stack.enter_context(os.fdopen(os.memfd_create("gr86-test-pair"), "w+b"))
        cls.first = base._build(base.ROOT_IMAGE, base.SELECTOR, cls.base)
        cls.second = update._build_stream(cls.base, base.SELECTOR, SECOND, cls.pair)

    def test_separate_pins_and_stock_roots(self):
        self.assertEqual(self.first["sha256"], update.PORTABLE_SOURCE_SHA256)
        self.assertEqual(self.second["sha256"], update.PORTABLE_UPDATE_CARD_SHA256)
        self.assertEqual(region(self.base, 0, 1024), self.first["sha256"])
        self.assertEqual(region(self.base, 136, 600), base.ROOT_SHA256)
        self.assertEqual(region(self.pair, 136, 600), base.ROOT_SHA256)
        self.assertEqual(region(self.pair, 737, 600), base.ROOT_SHA256)

    @unittest.skipUnless(shutil.which("sfdisk"), "optional independent partition parser")
    def test_partitions_independent_parser(self):
        for stream, expected in ((self.base, update.OLD_PARTS), (self.pair, update.NEW_PARTS)):
            fd = stream.fileno()
            result = subprocess.check_output(["sfdisk", "--json", f"/proc/self/fd/{fd}"],
                                             pass_fds=(fd,))
            table = json.loads(result)["partitiontable"]
            self.assertEqual(len(table["partitions"]), 11)
            for entry, (start, length) in zip(table["partitions"][4:], expected):
                self.assertEqual((entry["type"], entry["start"], entry["size"]),
                                 ("b3", start * 2048, length * 2048))

    def test_empty_scratch_and_selectors(self):
        for offset in (69, 1338, 1403, 1468):
            self.pair.seek(offset * MIB + 4)
            self.assertEqual(struct.unpack("<I", self.pair.read(4))[0], offset * 2048)
        for before, after in ((739, 1338), (804, 1403), (869, 1468)):
            self.base.seek(before * MIB + 8)
            self.pair.seek(after * MIB + 8)
            # Only the start LBA in the scratch volume boot header moved.
            for index in range(64):
                size = MIB if index else MIB - 8
                self.assertEqual(self.base.read(size), self.pair.read(size))
        self.pair.seek(69 * MIB + 8192)
        sb = self.pair.read(512)
        self.assertEqual(struct.unpack_from("<Q", sb, 8)[0], 3)

        def block(number):
            self.pair.seek(69 * MIB + (3 + number) * 4096)
            return self.pair.read(4096)

        indirect = block(struct.unpack_from("<I", sb, 80)[0])
        records = block(struct.unpack_from("<I", indirect)[0])
        directory = block(struct.unpack_from("<I", records, 36)[0])
        files = {name[:size]: inode for inode, size, name in struct.iter_unpack("<IB27s", directory) if inode}
        self.assertEqual(files[b"mount_qnxrootfs.sh"], files[b"mount_qnxrootfs_1.sh"])
        self.assertNotEqual(files[b"mount_qnxrootfs.sh"], files[b"mount_qnxrootfs_2.sh"])
        for bank, path in enumerate((base.SELECTOR, SECOND), 1):
            ino = files[f"mount_qnxrootfs_{bank}.sh".encode()]
            offset = (ino - 1) * 128
            links, ptr = struct.unpack_from("<HI", records, offset + 34)
            self.assertEqual(links, 2 if bank == 1 else 1)
            self.assertEqual(block(ptr)[:110], path.read_bytes())


if __name__ == "__main__":
    unittest.main()
