"""Create the paired A14 update lab's two-bank QNX card in private RAM.

Only the pinned synthetic emulator fixture and the two unmodified A14 root
selectors are accepted. No physical disks, device nodes or VM are opened.
Run from the project root in Linux/WSL with --check for a memory-only test.
The paired launcher can call build_card() after its normal input checks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
from typing import BinaryIO


MIB = 1 << 20
SECTOR = 512
BLOCK = 4096
CARD_SIZE = 2048 * MIB
SOURCE_SIZE = 1024 * MIB
SOURCE_SHA256 = "3317bd62a2eedfbeb7923553272713f8215086cfbbf70a9d63b9a026c67937ce"
UPDATE_CARD_SHA256 = "888eddfcb866ab7b863404f597a9b6b2de3caa3be80ea794dcda27c8ebcc4f01"
PORTABLE_SOURCE_SHA256 = "3317bd62a2eedfbeb7923553272713f8215086cfbbf70a9d63b9a026c67937ce"
PORTABLE_UPDATE_CARD_SHA256 = "888eddfcb866ab7b863404f597a9b6b2de3caa3be80ea794dcda27c8ebcc4f01"
SELECTOR1_SHA256 = "6ac95d4a70455914d4eb2338a4ed15fb9be4f4154a3f8b6316c743a64af921f3"
SELECTOR2_SHA256 = "4f180e86e356ade3df6cb637ee73729c2e1ceefc474429efd81f6bdf6fd0ad94"
RAM_STORE = Path("/run/gr86-qnx")
SOURCE = Path("tmp/a14-home/projection.json")
SELECTORS = tuple(Path(f"tmp/a14/NAVIHVOS_mount_qnxrootfs_{i}.sh.bin") for i in (1, 2))
BOOT_START = 69 * MIB
BOOT_SIZE = 64 * MIB
BANK1 = 136 * MIB
BANK2 = 737 * MIB
BANK_SIZE = 600 * MIB
SHIFT = BANK_SIZE - MIB
GENERIC = b"mount_qnxrootfs.sh"
NUMBERED = (b"mount_qnxrootfs_1.sh", b"mount_qnxrootfs_2.sh")
OLD_PARTS = ((69, 64), (134, 1), (136, 600), (737, 1), (739, 64), (804, 64), (869, 64))
NEW_PARTS = ((69, 64), (134, 1), (136, 600), (737, 600), (1338, 64), (1403, 64), (1468, 64))


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _read(stream: BinaryIO, pos: int, size: int) -> bytes:
    stream.seek(pos)
    b = stream.read(size)
    _require(len(b) == size, "short card input")
    return b


def _write(stream: BinaryIO, pos: int, data: bytes) -> None:
    stream.seek(pos)
    if stream.write(data) != len(data):
        raise OSError("short write to new RAM card")


def _digest(stream: BinaryIO) -> str:
    stream.seek(0)
    h = hashlib.sha256()
    while b := stream.read(4 * MIB):
        h.update(b)
    return h.hexdigest()


def _regular(path: Path, size: int) -> None:
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_size == size, "unexpected input type or size")


def _selector(path: Path, digest: str) -> bytes:
    _regular(path, 110)
    b = path.read_bytes()
    _require(hashlib.sha256(b).hexdigest() == digest, "wrong A14 selector")
    return b


def _crc(data: bytes) -> int:
    """QNX6 uses crc32_be with a zero seed on superblock bytes 8 through 511."""
    checksum = 0
    for byte in data:
        checksum ^= byte << 24
        for _ in range(8):
            top = checksum & 0x80000000
            checksum = (checksum << 1) & 0xffffffff
            if top:
                checksum ^= 0x04c11db7
    return checksum


def _u32(b: bytes, pos: int) -> int:
    return struct.unpack_from("<I", b, pos)[0]


def _u64(b: bytes, pos: int) -> int:
    return struct.unpack_from("<Q", b, pos)[0]


def _super(b: bytes, serial: int) -> None:
    _require(_u32(b, 0) == 0x68191122 and _u64(b, 8) == serial
             and _u32(b, 4) == _crc(b[8:512]), "invalid QNX6 snapshot")
    _require(_u32(b, 48) == BLOCK and _u32(b, 52) == 2048 and _u32(b, 60) == 16380
             and b[144] == 1 and b[224] == 0, "unexpected QNX6 boot volume")


def _boot_block(number: int) -> int:
    _require(0 <= number < 16380, "QNX6 block outside boot volume")
    return BOOT_START + (3 + number) * BLOCK


def _dirent(inode: int, name: bytes) -> bytes:
    return struct.pack("<IB27s", inode, len(name), name)


def _add_selectors(dst: BinaryIO, one: bytes, two: bytes) -> None:
    """Commit generation 3 in the unused half of this particular QNX6 fixture.

    The old generation 2 superblock, root, inode tree and file data stay valid.
    QNX6 tree and superblock layout: Documentation/filesystems/qnx6.rst and
    include/linux/qnx6_fs.h in the Linux source. All allocation choices below
    are specific to this pinned, previously staged 64 MiB boot filesystem.
    """
    inactive = BOOT_START + 8192
    active = BOOT_START + BOOT_SIZE - BLOCK
    prior = _read(dst, inactive, 512)
    sb = bytearray(_read(dst, active, 512))
    _super(prior, 1)
    _super(sb, 2)
    _require((_u32(prior, 80), _u32(prior, 160)) == (1, 0)
             and (_u32(sb, 80), _u32(sb, 160)) == (67, 66), "unexpected snapshot roots")
    bitmap = bytearray(_read(dst, _boot_block(66), BLOCK))
    indirect = bytearray(_read(dst, _boot_block(67), BLOCK))
    inodes = bytearray(_read(dst, _boot_block(68), BLOCK))
    root = bytearray(_read(dst, _boot_block(16379), BLOCK))
    _require(_u32(indirect, 0) == 68 and _u32(inodes, 36) == 16379
             and _u32(inodes, 256 + 36) == 135 and _u64(inodes, 256) == len(one)
             and inodes[256 + 34:256 + 36] == bytes((1, 0))
             and not any(inodes[384:512]), "unexpected selector inode layout")
    _require(root[96:128] == _dirent(3, GENERIC) and not any(root[128:])
             and _read(dst, _boot_block(135), len(one)) == one, "unexpected boot directory")
    _require(bitmap[16] == 0xef and not bitmap[17] and bitmap[2047] == 0xf8
             and (_u32(sb, 56), _u32(sb, 64)) == (2045, 16244), "unexpected free block map")

    # A second name for the original inode, and a new inode for bank 2.
    # The 16-bit link count immediately follows the POSIX mode on this image.
    root[128:160] = _dirent(3, NUMBERED[0])
    root[160:192] = _dirent(4, NUMBERED[1])
    struct.pack_into("<I", indirect, 0, 2)
    struct.pack_into("<I", inodes, 36, 132)
    inodes[384:512] = inodes[256:384]
    struct.pack_into("<H", inodes, 256 + 34, 2)
    struct.pack_into("<Q", inodes, 384, len(two))
    struct.pack_into("<I", inodes, 384 + 36, 136)
    for number in (132, 136):
        bitmap[number // 8] |= 1 << (number % 8)
    bitmap[16379 // 8] &= ~(1 << (16379 % 8))
    for n, b in ((0, bitmap), (1, indirect), (2, inodes), (132, root), (136, two.ljust(BLOCK, b"\0"))):
        _write(dst, _boot_block(n), b)
    struct.pack_into("<Q", sb, 8, 3)
    for pos, val in ((56, 2044), (64, 16243), (80, 1), (160, 0)):
        struct.pack_into("<I", sb, pos, val)
    struct.pack_into("<I", sb, 4, _crc(sb[8:]))
    _write(dst, inactive, sb)


def _partitions(stream: BinaryIO, expected: tuple) -> list[int]:
    mbr = _read(stream, 0, SECTOR)
    _require(mbr[510:] == b"\x55\xaa" and mbr[482] == 0x0f, "missing extended partition")
    base = _u32(mbr, 486) * SECTOR
    end = base + _u32(mbr, 490) * SECTOR
    _require(base == 68 * MIB and end == stream.seek(0, os.SEEK_END) - MIB,
             "unexpected extended partition bounds")
    ebr = base
    positions = []
    for index, (start, size) in enumerate(expected):
        pos = start * MIB
        _require(ebr == (base if index == 0 else pos - 65536), "unexpected EBR location")
        row = _read(stream, ebr, SECTOR)
        _require(row[510:] == b"\x55\xaa" and row[450] == 0xb3
                 and ebr + _u32(row, 454) * SECTOR == pos
                 and _u32(row, 458) * SECTOR == size * MIB
                 and pos + size * MIB <= end, "unexpected logical partition")
        positions.append(ebr)
        if index + 1 == len(expected):
            _require(not any(row[462:510]), "extra logical partition")
        else:
            ebr = base + _u32(row, 470) * SECTOR
            _require(row[466] == 5 and pos + size * MIB <= ebr
                     and _u32(row, 474) * SECTOR == expected[index + 1][1] * MIB + 65536,
                     "invalid or overlapping EBR link")
    return positions


def _copy(src: BinaryIO, dst: BinaryIO, pos: int, end: int, target: int) -> None:
    empty = bytes(MIB)
    for offset in range(pos, end, MIB):
        b = _read(src, offset, MIB)
        if b != empty:
            _write(dst, target + offset - pos, b)


def _assemble(src: BinaryIO, one: bytes, two: bytes, dst: BinaryIO, portable: bool) -> None:
    _require(dst.seek(0, os.SEEK_END) == 0, "RAM output must be new")
    chain = _partitions(src, OLD_PARTS)
    dst.truncate(CARD_SIZE)
    _copy(src, dst, 0, BANK2, 0)
    # The two 600 MiB banks occupy disjoint sectors. Both begin with the
    # actual stock root kept in p7 of the original synthetic fixture.
    _copy(src, dst, BANK1, BANK1 + BANK_SIZE, BANK2)
    _copy(src, dst, BANK2 + MIB, SOURCE_SIZE, BANK2 + BANK_SIZE)
    _write(dst, 490, struct.pack("<I", (CARD_SIZE - 69 * MIB) // SECTOR))
    for index, ebr in enumerate(chain):
        new_pos = ebr if index <= 3 else ebr + SHIFT
        if index == 2:
            _write(dst, new_pos + 474, struct.pack("<I", (BANK_SIZE + 65536) // SECTOR))
        if index == 3:
            _write(dst, new_pos + 458, struct.pack("<I", BANK_SIZE // SECTOR))
        if 3 <= index < len(chain) - 1:
            relative = chain[index + 1] + SHIFT - chain[0]
            _write(dst, new_pos + 470, struct.pack("<I", relative // SECTOR))
    if portable:
        # The portable recipe owns the scratch headers. Reflect each new
        # start LBA there, leaving the legacy snapshot byte-for-byte intact.
        for start, _ in NEW_PARTS[4:]:
            _write(dst, start * MIB + 4, struct.pack("<I", start * MIB // SECTOR))
    _add_selectors(dst, one, two)
    _partitions(dst, NEW_PARTS)
    _super(_read(dst, BOOT_START + 8192, 512), 3)
    _super(_read(dst, BOOT_START + BOOT_SIZE - BLOCK, 512), 2)


def _build_stream(src: BinaryIO, selector1: Path, selector2: Path, dst: BinaryIO) -> dict:
    one = _selector(selector1, SELECTOR1_SHA256)
    two = _selector(selector2, SELECTOR2_SHA256)
    _require(dst.seek(0, os.SEEK_END) == 0, "RAM output must be new")
    source_digest = _digest(src)
    _require(source_digest == PORTABLE_SOURCE_SHA256, "wrong synthetic QNX source card")
    portable = source_digest == PORTABLE_SOURCE_SHA256
    _assemble(src, one, two, dst, portable)
    digest = _digest(dst)
    expected = PORTABLE_UPDATE_CARD_SHA256 if portable else UPDATE_CARD_SHA256
    _require(digest == expected, "unexpected assembled RAM card")
    return {"card_bytes": CARD_SIZE, "bank_mib": BANK_SIZE // MIB,
            "selector_bank": 1, "sha256": digest}


def _build(source: Path, selector1: Path, selector2: Path, dst: BinaryIO) -> dict:
    _regular(source, SOURCE_SIZE)
    with source.open("rb") as src:
        return _build_stream(src, selector1, selector2, dst)


def build_card(source: Path, selector1: Path, selector2: Path, output: Path) -> dict:
    """Create one fresh raw card in the launcher's existing private tmpfs."""
    _require(output.parent == RAM_STORE and RAM_STORE.resolve(strict=True) == RAM_STORE
             and output.suffix == ".img", "use a new .img in the paired QNX RAM store")
    mounts = [line.split() for line in Path("/proc/self/mounts").read_text().splitlines()]
    _require(any(row[1:3] == [str(RAM_STORE), "tmpfs"] for row in mounts),
             "paired QNX RAM store is not tmpfs")
    with output.open("x+b") as stream:
        try:
            result = _build(source, selector1, selector2, stream)
            os.fchmod(stream.fileno(), 0o400)
            return result
        except BaseException:
            output.unlink(missing_ok=True)
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True,
                        help="build and validate in an anonymous Linux memory file")
    parser.parse_args()
    import re
    card = json.loads(SOURCE.read_text("utf-8-sig"))["card"]
    if (not re.fullmatch("tmp/qnx-linux-vmvga-runs/input-[a-f0-9]{32}/card[.]img", card["file"])
            or card["sha256"].lower() != SOURCE_SHA256):
        raise SystemExit("Expected the pinned synthetic QNX card")
    source = Path(card["file"]).absolute()
    if source.resolve(strict=True) != source:
        raise SystemExit("Redirected card")
    with os.fdopen(os.memfd_create("gr86-qnx-update-check"), "w+b") as dst:
        print(json.dumps(_build(source, *SELECTORS, dst), sort_keys=True))


if __name__ == "__main__":
    main()
