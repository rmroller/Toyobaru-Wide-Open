"""Offline verification of the private, two-bank QNX update fixture."""

import binascii
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from tools.graphics import prepare_qnx_update_card as card

MiB = 1 << 20
manifest = ROOT / card.SOURCE
SOURCE = ROOT / json.loads(manifest.read_text("utf-8-sig"))["card"]["file"] if manifest.is_file() else manifest
SELECTORS = tuple(ROOT / path for path in card.SELECTORS)
HAS_SOURCES = all(path.is_file() for path in (SOURCE, *SELECTORS))


def read(stream, offset, size):
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("short test read")
    return data


def digest_range(stream, start_mb, count_mb):
    h = hashlib.sha256()
    for offset in range(start_mb, start_mb + count_mb):
        h.update(read(stream, offset * MiB, MiB))
    return h.hexdigest()


def superblock_crc(b):
    # Check the MSB-first CRC independently through the standard reflected CRC.
    reverse = bytes(int(f"{v:08b}"[::-1], 2) for v in range(256))
    value = binascii.crc32(b[8:512].translate(reverse), 0xffffffff) ^ 0xffffffff
    return int(f"{value:032b}"[::-1], 2)


class InputTests(unittest.TestCase):
    def test_only_fresh_ram_output(self):
        with self.assertRaises(ValueError):
            card.build_card(SOURCE, *SELECTORS, SOURCE)

    def test_reject_bad_partition_chain(self):
        with self.assertRaises(ValueError):
            card._partitions(io.BytesIO(bytes(512)), card.OLD_PARTS)

    @unittest.skipUnless(HAS_SOURCES, "requires local GR86 A14 inputs")
    def test_swapped_selectors_and_nonempty_target(self):
        with self.assertRaisesRegex(ValueError, "wrong A14 selector"):
            card._build(SOURCE, *reversed(SELECTORS), io.BytesIO())
        prior = io.BytesIO(b"existing")
        with self.assertRaisesRegex(ValueError, "must be new"):
            card._build(SOURCE, *SELECTORS, prior)
        self.assertEqual(prior.getvalue(), b"existing")


@unittest.skipUnless(HAS_SOURCES and hasattr(os, "memfd_create"),
                     "requires local GR86 A14 inputs and Linux memfd")
class CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.output = os.fdopen(os.memfd_create("gr86-test-qnx-card"), "w+b")
        cls.addClassCleanup(cls.output.close)
        cls.result = card._build(SOURCE, *SELECTORS, cls.output)

    @unittest.skipUnless(shutil.which("sfdisk"), "optional independent partition parser")
    def test_sfdisk_reads_every_partition(self):
        fd = self.output.fileno()
        info = subprocess.check_output(
            ["sfdisk", "--json", f"/proc/self/fd/{fd}"], pass_fds=(fd,))
        table = json.loads(info)["partitiontable"]
        self.assertEqual(table["label"], "dos")
        self.assertEqual(table["sectorsize"], 512)
        self.assertEqual(len(table["partitions"]), 11)
        self.assertEqual(
            [(row["start"], row["size"], row["type"]) for row in table["partitions"][4:]],
            [(start * 2048, size * 2048, "b3") for start, size in (
                (69, 64), (134, 1), (136, 600), (737, 600),
                (1338, 64), (1403, 64), (1468, 64))])

    def test_card_identity_both_banks_and_scratch(self):
        self.assertEqual(os.fstat(self.output.fileno()).st_size, 2048 * MiB)
        self.assertEqual(self.result["sha256"], card.UPDATE_CARD_SHA256)
        with SOURCE.open("rb") as old:
            self.assertEqual(digest_range(old, 0, 1024), card.SOURCE_SHA256)
            expected = digest_range(old, 136, 600)
            for start in (136, 737):
                self.assertEqual(digest_range(self.output, start, 600), expected)
            for before, after in ((739, 1338), (804, 1403), (869, 1468)):
                # The new synthetic scratch header reflects its new start LBA.
                first = bytearray(read(old, before * MiB, MiB))
                struct.pack_into("<I", first, 4, after * 2048)
                self.assertEqual(read(self.output, after * MiB, MiB), first)
                self.assertEqual(digest_range(self.output, after+1, 63), digest_range(old, before+1, 63))

    def test_boot_directory_by_inode_and_allocation(self):
        # Follow the root pointers from each on-disk superblock independently
        # of the builder. Verify the previous snapshot still resolves too.
        def block(number):
            return read(self.output, 69 * MiB + (number + 3) * 4096, 4096)

        for where, generation in ((69 * MiB + 8192, 3), (133 * MiB - 4096, 2)):
            sb = read(self.output, where, 512)
            self.assertEqual(struct.unpack_from("<IIQ", sb), (0x68191122, superblock_crc(sb), generation))
            blocksize, total_ino, free_ino, blocks, free_blocks = struct.unpack_from("<5I", sb, 48)
            self.assertEqual((blocksize, total_ino, blocks), (4096, 2048, 16380))
            index = block(struct.unpack_from("<I", sb, 80)[0])
            inode_table = block(struct.unpack_from("<I", index)[0])
            bitmap = block(struct.unpack_from("<I", sb, 160)[0])
            used = {i for i in range(blocks) if bitmap[i // 8] & (1 << (i % 8))}
            self.assertEqual(len(used), blocks - free_blocks)
            self.assertEqual(total_ino - free_ino, generation + 1)
            rootno = struct.unpack_from("<I", inode_table, 36)[0]
            self.assertIn(rootno, used)
            entries = {}
            for ino, length, name in struct.iter_unpack("<IB27s", block(rootno)):
                if ino:
                    self.assertLessEqual(length, 27)
                    self.assertNotIn(name[:length], entries)
                    entries[name[:length]] = ino
            expected = {b".": 1, b"..": 1, b".boot": 2, b"mount_qnxrootfs.sh": 3}
            if generation == 3:
                expected.update({b"mount_qnxrootfs_1.sh": 3, b"mount_qnxrootfs_2.sh": 4})
            self.assertEqual(entries, expected)
            for ino, references in Counter(entries.values()).items():
                if ino < 3:
                    continue
                record = inode_table[(ino - 1) * 128:ino * 128]
                mode, links, data = struct.unpack_from("<HHI", record, 32)
                self.assertTrue(stat.S_ISREG(mode))
                self.assertEqual(links, references)
                self.assertIn(data, used)
                size = struct.unpack_from("<Q", record)[0]
                self.assertEqual(block(data)[:size], SELECTORS[ino - 3].read_bytes())


if __name__ == "__main__":
    unittest.main()
