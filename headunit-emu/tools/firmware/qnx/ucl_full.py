#!/usr/bin/env python3
from pathlib import Path
import struct, time
P = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14/extracted/qnx/dos/FHI-sd.ifs"
d = open(P, 'rb').read()
IMAGEFS = struct.unpack_from('<I', d, 0x200 + 0x2c)[0]
START = 0x26308

def nrv2b_block(src, cap):
    out = bytearray(); ip = 0; bb = 0; bc = 0
    append = out.append
    last = 1
    L = len(src)
    while len(out) < cap and ip < L:
        # literal run
        while True:
            if bc == 0:
                bb = src[ip]; ip += 1; bc = 8
            bc -= 1; bit = (bb >> bc) & 1
            if not bit:
                break
            append(src[ip]); ip += 1
            if len(out) >= cap:
                return bytes(out)
        mo = 1
        while True:
            if bc == 0:
                bb = src[ip]; ip += 1; bc = 8
            bc -= 1; mo = (mo << 1) + ((bb >> bc) & 1)
            if bc == 0:
                bb = src[ip]; ip += 1; bc = 8
            bc -= 1
            if (bb >> bc) & 1:
                break
        if mo == 2:
            mo = last
        else:
            mo = ((mo - 3) << 8) + src[ip]; ip += 1
            if mo == 0xFFFFFFFF:
                return bytes(out)
            mo += 1; last = mo
        # length
        if bc == 0:
            bb = src[ip]; ip += 1; bc = 8
        bc -= 1; ml = (bb >> bc) & 1
        if bc == 0:
            bb = src[ip]; ip += 1; bc = 8
        bc -= 1; ml = (ml << 1) + ((bb >> bc) & 1)
        if ml == 0:
            ml = 1
            while True:
                if bc == 0:
                    bb = src[ip]; ip += 1; bc = 8
                bc -= 1; ml = (ml << 1) + ((bb >> bc) & 1)
                if bc == 0:
                    bb = src[ip]; ip += 1; bc = 8
                bc -= 1
                if (bb >> bc) & 1:
                    break
            ml += 2
        if mo > 0xd00:
            ml += 1
        cnt = ml + 1
        s = len(out) - mo
        if s < 0:
            raise ValueError("bad off")
        if mo >= cnt:
            out += out[s:s + cnt]           # non-overlapping -> fast slice
        else:
            for i in range(cnt):
                append(out[s + i])
    return bytes(out)

t0 = time.time()
out = bytearray(); p = START; nb = 0
while len(out) < IMAGEFS and p + 2 <= len(d):
    Lblk = struct.unpack_from('>H', d, p)[0]
    if Lblk == 0 or p + 2 + Lblk > len(d):
        break
    out += nrv2b_block(d[p + 2:p + 2 + Lblk], 65536)
    nb += 1; p += 2 + Lblk
    if nb % 100 == 0:
        print(f"  {nb} blocks, {len(out):,} bytes, {time.time()-t0:.0f}s", flush=True)
print(f"DONE blocks={nb} out={len(out):,} want={IMAGEFS:,} head={bytes(out[:16]).hex(' ')} {time.time()-t0:.0f}s", flush=True)
if len(out) >= 1_000_000 and out[:7] == b'imagefs':
    open(P + '.unc', 'wb').write(out)
    print("wrote " + P + '.unc', flush=True)
