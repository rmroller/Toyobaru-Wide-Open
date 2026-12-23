#!/usr/bin/env python3
"""Encode a PNG as an ETC2 ATF or preserve the codec layout of a reference atlas."""
import argparse
import struct
from pathlib import Path

import etcpak
from PIL import Image

from atf_decode import read_atf


def encode_atlas(image, reference=None, mips=None):
    width, height = image.size
    if width & (width - 1) or height & (height - 1):
        raise ValueError("ATF dimensions must be powers of two")
    if reference is None:
        count = 1 if mips is None else mips
        if not 1 <= count <= max(width, height).bit_length():
            raise ValueError("invalid number of mip levels")
        signature = b"ATF\0\0\0\xff\x03"
        layout = [[False, False, False, True] for _ in range(count)]
    else:
        rw, rh, layout = read_atf(reference)
        if (width, height) != (rw, rh) or mips not in (None, len(layout)):
            raise ValueError("dimensions and mip count must match the reference")
        if not any(layout[0]):
            raise ValueError("reference has no base-level texture")
        signature = reference[:8]

    body = bytearray([5, width.bit_length() - 1, height.bit_length() - 1, len(layout)])
    image = image.convert("RGBA")
    for mip, slots in enumerate(layout):
        if slots[1] or slots[2]:
            raise ValueError("reference requires PVRTC or ETC1 encoding")
        blocks = [b""] * 4
        if slots[0] or slots[3]:
            size = (max(1, width >> mip), max(1, height >> mip))
            pixels = image if mip == 0 else image.resize(size, Image.Resampling.BOX)
            if min(size) < 4:
                padded = Image.new("RGBA", (max(4, size[0]), max(4, size[1])))
                for y in range(0, padded.height, size[1]):
                    for x in range(0, padded.width, size[0]):
                        padded.paste(pixels, (x, y))
                pixels = padded
            raw = pixels.tobytes()
            if slots[0]:
                blocks[0] = etcpak.compress_bc3(raw, *pixels.size)
            if slots[3]:
                blocks[3] = etcpak.compress_etc2_rgba(raw, *pixels.size)
        for block in blocks:
            body += struct.pack(">I", len(block)) + block
    return signature + struct.pack(">I", len(body)) + body


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ref", type=Path)
    parser.add_argument("--mips", type=int)
    args = parser.parse_args()
    with Image.open(args.input) as image:
        result = encode_atlas(image, args.ref.read_bytes() if args.ref else None, args.mips)
    args.output.write_bytes(result)
