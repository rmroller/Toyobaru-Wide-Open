#!/usr/bin/env python3
"""Read a version 3 raw-compressed-alpha ATF atlas and export its base mip."""
import argparse
import struct
from pathlib import Path

from PIL import Image


def read_atf(data):
    if len(data) < 16 or data[:4] != b"ATF\0" or data[6:8] != b"\xff\x03":
        raise ValueError("expected an extended version 3 ATF header")
    if data[12] != 5 or data[15] == 0:
        raise ValueError("expected a 2D raw-compressed-alpha texture")
    if int.from_bytes(data[8:12], "big") != len(data) - 12:
        raise ValueError("ATF length disagrees with file size")
    width, height = 1 << data[13], 1 << data[14]
    offset = 16
    levels = []
    for mip in range(data[15]):
        slots = []
        for codec in ("DXT5", "PVRTC", "ETC1", "ETC2"):
            if offset + 4 > len(data):
                raise ValueError(f"truncated {codec} length at mip {mip}")
            size, = struct.unpack_from(">I", data, offset)
            offset += 4
            if size > len(data) - offset:
                raise ValueError(f"truncated {codec} data at mip {mip}")
            slots.append(data[offset:offset + size])
            offset += size
        levels.append(slots)
    if offset != len(data):
        raise ValueError("unexpected trailing bytes")
    return width, height, levels


def decode_atlas(data):
    width, height, levels = read_atf(data)
    dxt5, _, _, etc2 = levels[0]
    blocks = etc2 or dxt5
    if len(blocks) != ((width + 3) // 4) * ((height + 3) // 4) * 16:
        raise ValueError("missing or incorrectly sized ETC2/DXT5 base level")
    if etc2:
        from texture2ddecoder import decode_etc2a8
        bgra = decode_etc2a8(etc2, width, height)
        return Image.frombytes("RGBA", (width, height), bgra, "raw", "BGRA")
    return Image.frombytes("RGBA", (width, height), dxt5, "bcn", (3, "DXT5"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path, nargs="?", default=Path("/tmp/atlas_home.png"))
    args = parser.parse_args()
    decode_atlas(args.input.read_bytes()).save(args.output)
