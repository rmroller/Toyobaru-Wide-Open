#!/usr/bin/env python3
import sys, struct, os
from lzallright import LZOCompressor, LZOError

path = sys.argv[1]
d = open(path, 'rb').read()
hdr_end = 256  # header_size
imagefs_size = struct.unpack_from('<I', d, 0x2c)[0]
print(f"{os.path.basename(path)} size={len(d):,} imagefs_size(unc)={imagefs_size:,}")

def valid(out):
    j = out.find(b'imagefs')
    if j < 0: return None
    # image_header fields relative to j
    image_size, hsz, diro = struct.unpack_from('<III', out, j+8)
    return j, image_size, hsz, diro

# --- hypothesis A: single raw LZO1X stream starting at header_end ---
print("\n[A] raw stream @0x100")
try:
    out = LZOCompressor().decompress(d[hdr_end:], output_size_hint=imagefs_size + (1<<20))
    print(f"   decompressed {len(out):,} bytes  first16={bytes(out[:16]).hex(' ')}")
    v = valid(out)
    print("   imagefs:", v)
    if v: open(path+'.unc', 'wb').write(out); print("   -> wrote", path+'.unc')
except Exception as e:
    print("   fail:", type(e).__name__, str(e)[:120])

# --- hypothesis B: QNX blocks: u16 BE complen, uncompressed chunk <=64K ---
for start in (0x100, 0x104, 0x108):
    print(f"\n[B] block mode start=0x{start:x}")
    try:
        p = start; out = bytearray(); nb = 0
        while p + 2 <= len(d):
            L = struct.unpack_from('>H', d, p)[0]
            if L == 0 or p + 2 + L > len(d):
                break
            blk = d[p+2:p+2+L]
            chunk = LZOCompressor().decompress(blk, output_size_hint=65536)
            out += chunk; nb += 1; p += 2 + L
            if len(out) >= imagefs_size:
                break
        print(f"   blocks={nb} out={len(out):,}  first16={bytes(out[:16]).hex(' ')}")
        v = valid(out)
        print("   imagefs:", v)
        if v and len(out) > 1_000_000:
            open(path+'.unc', 'wb').write(out); print("   -> wrote", path+'.unc'); break
    except Exception as e:
        print(f"   fail @blk {nb}:", type(e).__name__, str(e)[:120])
