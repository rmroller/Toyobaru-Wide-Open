#!/usr/bin/env python3
from pathlib import Path
import os, gzip, lzma, zlib, bz2
BASE = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14"
bz = open(os.path.join(BASE, r'carved\NAVIHVOS\bzImage'), 'rb').read()
pm = (bz[0x1f1] + 1) * 512
MAGICS = {
    'gzip': b'\x1f\x8b\x08', 'xz': b'\xfd7zXZ\x00', 'bzip2': b'BZh',
    'lzma': b'\x5d\x00\x00', 'lz4_legacy': b'\x02!L\x18', 'lz4_frame': b'\x04"M\x18',
    'lzop': b'\x89LZO\x00', 'zstd': b'\x28\xb5\x2f\xfd',
}
print(f"bzImage {len(bz):,}  pm_start=0x{pm:x}")
for name, mg in MAGICS.items():
    i = pm; offs = []
    while True:
        j = bz.find(mg, i)
        if j < 0 or len(offs) >= 6: break
        offs.append(j); i = j + 1
    if offs:
        print(f"{name:12} {mg.hex()} @ {[hex(o) for o in offs]}")

# try gzip specifically with full error
for mg, nm in [(b'\x1f\x8b\x08', 'gzip')]:
    i = pm
    while True:
        j = bz.find(mg, i)
        if j < 0: break
        try:
            d = zlib.decompressobj(31).decompress(bz[j:])
            print(f"  gzip@0x{j:x} -> {len(d):,} bytes {'OK' if len(d)>1e6 else 'small'}")
        except Exception as e:
            print(f"  gzip@0x{j:x} ERR {e}")
        i = j + 1
