#!/usr/bin/env python3
"""Decode the UCL-NRV2B-compressed QNX imagefs in FHI-sd.ifs.
Brute-forces bit-reader convention and block-stream start against the oracle
(total == imagefs_size, first bytes == b'imagefs'). Block framing = u16 BE
complen + NRV2B block (<=64 KiB), same container as the LZO images."""
from pathlib import Path
import struct, os
P = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14/extracted/qnx/dos/FHI-sd.ifs"
d = open(P, 'rb').read()
IMAGEFS = struct.unpack_from('<I', d, 0x200 + 0x2c)[0]
print(f"FHI-sd size={len(d):,} imagefs_size={IMAGEFS:,}")

def make_nrv2b(variant):
    def decode(src, out_cap):
        out = bytearray()
        ip = 0
        bb = 0; bc = 0
        def getbit():
            nonlocal bb, bc, ip
            if bc == 0:
                if variant == 'le32':
                    bb = src[ip] | (src[ip+1] << 8) | (src[ip+2] << 16) | (src[ip+3] << 24)
                    ip += 4; bc = 32
                elif variant == 'be32':
                    bb = (src[ip] << 24) | (src[ip+1] << 16) | (src[ip+2] << 8) | src[ip+3]
                    ip += 4; bc = 32
                else:  # 'b8' byte MSB-first
                    bb = src[ip]; ip += 1; bc = 8
            bc -= 1
            return (bb >> bc) & 1
        last_off = 1
        while len(out) < out_cap:
            while getbit():
                out.append(src[ip]); ip += 1
                if len(out) >= out_cap:
                    return bytes(out), ip
            m_off = 1
            while True:
                m_off = (m_off << 1) + getbit()
                if getbit():
                    break
            if m_off == 2:
                m_off = last_off
            else:
                m_off = ((m_off - 3) << 8) + src[ip]; ip += 1
                if m_off == 0xFFFFFFFF:
                    return bytes(out), ip
                m_off += 1
                last_off = m_off
            m_len = getbit()
            m_len = (m_len << 1) + getbit()
            if m_len == 0:
                m_len = 1
                while True:
                    m_len = (m_len << 1) + getbit()
                    if getbit():
                        break
                m_len += 2
            if m_off > 0xd00:
                m_len += 1
            s = len(out) - m_off
            if s < 0:
                raise ValueError("bad offset")
            for i in range(m_len + 1):
                out.append(out[s + i])
        return bytes(out), ip
    return decode

# 1) locate block-stream start + working variant via the FIRST block
start_lo, start_hi = 0x26100, 0x26400
found = None
for variant in ('le32', 'b8', 'be32'):
    dec = make_nrv2b(variant)
    for start in range(start_lo, start_hi):
        L = struct.unpack_from('>H', d, start)[0]
        if not (0x100 <= L <= 0x10000) or start + 2 + L > len(d):
            continue
        try:
            chunk, used = dec(d[start+2:start+2+L], 65536)
        except Exception:
            continue
        if chunk[:7] == b'imagefs':
            print(f"HIT variant={variant} start=0x{start:x} L={L} firstchunk={len(chunk)} head={chunk[:16].hex(' ')}")
            found = (variant, start)
            break
    if found:
        break

if not found:
    print("no variant/start validated the first block")
    raise SystemExit

variant, start = found
dec = make_nrv2b(variant)
out = bytearray(); p = start; nb = 0
while len(out) < IMAGEFS and p + 2 <= len(d):
    L = struct.unpack_from('>H', d, p)[0]
    if L == 0 or p + 2 + L > len(d):
        break
    chunk, _ = dec(d[p+2:p+2+L], 65536)
    out += chunk; nb += 1; p += 2 + L
print(f"blocks={nb} out={len(out):,} (want {IMAGEFS:,})  head={bytes(out[:16]).hex(' ')}")
if len(out) >= 1_000_000 and out[:7] == b'imagefs':
    open(P + '.unc', 'wb').write(out)
    print("wrote", P + '.unc')
