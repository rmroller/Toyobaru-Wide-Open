#!/usr/bin/env python3
from pathlib import Path
import struct, os
from lzallright import LZOCompressor
P = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14/extracted/hv/hvImage_abl_emmc"
d = open(P, 'rb').read()
sb = 0x224
imagefs_size = struct.unpack_from('<I', d, sb + 0x2c)[0]
startup_end = sb + struct.unpack_from('<I', d, sb + 0x20)[0]
print(f"imagefs_size={imagefs_size:,} startup_end~0x{startup_end:x}")

# find block start in a window: first LZO block decodes to a chunk starting 'imagefs'
start = None
for s in range(startup_end - 16, startup_end + 64):
    L = struct.unpack_from('>H', d, s)[0]
    if not (0x100 <= L <= 0x10000) or s + 2 + L > len(d):
        continue
    try:
        c = LZOCompressor().decompress(d[s+2:s+2+L], output_size_hint=65536)
    except Exception:
        continue
    if c[:7] == b'imagefs':
        start = s
        print(f"block start @0x{s:x} L={L}")
        break
if start is None:
    raise SystemExit("no start found")

out = bytearray(); p = start; nb = 0
while len(out) < imagefs_size and p + 2 <= len(d):
    L = struct.unpack_from('>H', d, p)[0]
    if L == 0 or p + 2 + L > len(d):
        break
    out += LZOCompressor().decompress(d[p+2:p+2+L], output_size_hint=65536)
    nb += 1; p += 2 + L
print(f"blocks={nb} out={len(out):,} want={imagefs_size:,} head={bytes(out[:16]).hex(' ')}")
if out[:7] == b'imagefs':
    open(P + '.unc', 'wb').write(out)
    print("wrote", P + '.unc')
