#!/usr/bin/env python3
from pathlib import Path
import struct, sys
P = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14/extracted/qnx/dos/FHI-sd.ifs"
d = open(P, 'rb').read()
startup_end = 0x200 + struct.unpack_from('<I', d, 0x200 + 0x20)[0]
print("startup_end ~= 0x%x" % startup_end, flush=True)

def nrv2b(src, cap, variant):
    out = bytearray(); ip = 0; bb = 0; bc = 0
    def gb():
        nonlocal bb, bc, ip
        if bc == 0:
            if variant == 'le32':
                bb = src[ip] | (src[ip+1]<<8) | (src[ip+2]<<16) | (src[ip+3]<<24); ip += 4; bc = 32
            elif variant == 'be32':
                bb = (src[ip]<<24)|(src[ip+1]<<16)|(src[ip+2]<<8)|src[ip+3]; ip += 4; bc = 32
            else:
                bb = src[ip]; ip += 1; bc = 8
        bc -= 1
        return (bb >> bc) & 1
    last = 1
    while len(out) < cap:
        while gb():
            out.append(src[ip]); ip += 1
            if len(out) >= cap: return bytes(out)
        mo = 1
        while True:
            mo = (mo<<1)+gb()
            if gb(): break
        if mo == 2:
            mo = last
        else:
            mo = ((mo-3)<<8)+src[ip]; ip += 1
            if mo == 0xFFFFFFFF: return bytes(out)
            mo += 1; last = mo
        ml = gb(); ml = (ml<<1)+gb()
        if ml == 0:
            ml = 1
            while True:
                ml = (ml<<1)+gb()
                if gb(): break
            ml += 2
        if mo > 0xd00: ml += 1
        s = len(out)-mo
        if s < 0: raise ValueError("off")
        for i in range(ml+1): out.append(out[s+i])
    return bytes(out)

for variant in ('le32','b8','be32'):
    for start in range(startup_end-8, startup_end+40):
        L = struct.unpack_from('>H', d, start)[0]
        if not (0x200 <= L <= 0x10000) or start+2+L > len(d): continue
        try:
            c = nrv2b(d[start+2:start+2+L], 4096, variant)  # just 4KB to validate header
        except Exception:
            continue
        if c[:7] == b'imagefs':
            print("HIT variant=%s start=0x%x L=%d head=%s" % (variant, start, L, c[:16].hex(' ')), flush=True)
            sys.exit(0)
print("no hit in narrow window", flush=True)
