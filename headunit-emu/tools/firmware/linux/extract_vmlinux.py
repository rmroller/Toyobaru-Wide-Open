#!/usr/bin/env python3
"""Decompress an LZ4-legacy-compressed x86 bzImage payload to vmlinux.bin."""
from pathlib import Path
import os, struct, lz4.block
BASE = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14"
bz = open(os.path.join(BASE, r'carved\NAVIHVOS\bzImage'), 'rb').read()
MAGIC = b'\x02!L\x18'
off = bz.find(MAGIC, (bz[0x1f1] + 1) * 512)
print(f"lz4 legacy magic @ 0x{off:x}")
p = off + 4
out = bytearray()
MAXBLK = 8 * 1024 * 1024
while p + 4 <= len(bz):
    blksz = struct.unpack_from('<I', bz, p)[0]
    p += 4
    if blksz == 0 or blksz > MAXBLK or p + blksz > len(bz):
        # next 4 bytes may be a new legacy magic (0x184C2102) -> stop at padding/garbage
        break
    block = bz[p:p + blksz]
    try:
        d = lz4.block.decompress(block, uncompressed_size=MAXBLK)
    except Exception as e:
        print(f"  block @0x{p-4:x} size={blksz} decode stop: {e}")
        break
    out += d
    p += blksz
print(f"decompressed vmlinux: {len(out):,} bytes (consumed to 0x{p:x})")
open(os.path.join(BASE, 'vmlinux.bin'), 'wb').write(out)
# sanity: ELF? or just raw. Print first bytes + locate kernel banner.
print("first16:", out[:16].hex(' '))
i = out.find(b'Linux version')
print("banner:", out[i:i+120].decode('latin-1', 'replace') if i >= 0 else "not found")
