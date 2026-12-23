#!/usr/bin/env python3
"""Extract the 25 embedded MIDDraw bitmap descriptors to PNG.

RGBA8 is copied out raw; ETC2_RGBA8 is decoded with a port of the Ericsson
etcpack reference decoder (etcdec.cxx): ETC2 RGB block (individual /
differential / T / H / planar modes) + EAC 8-bit alpha block.
"""
import json
import struct
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[3]
BIN = REPO / "local-data/firmware/us/a14/extracted/qnx_fs/early/usr/bin/MIDDraw"
TASK = REPO / "local-data/graphics/cluster-textures"
OUT = TASK / "textures"
TABLE_VADDR = 0x2EF7B00
N_DESC = 25
FMT = {0: "RGBA8", 0x12: "ETC2_RGBA8"}

# Ground truth from middraw-rm-report.md section 1 (fmt, w, h, vaddr, bytes)
REPORT = {
    0: (0, 272, 480, 0x251D20, 522240), 1: (0, 272, 480, 0x2D1520, 522240),
    2: (0x12, 512, 256, 0x350D20, 131072), 3: (0, 69, 22, 0x370D20, 6080),
    4: (0x12, 512, 512, 0x3724E0, 262144), 5: (0, 272, 480, 0x3B24E0, 522240),
    6: (0x12, 1024, 2048, 0x431CE0, 2097152), 7: (0x12, 64, 128, 0x631CE0, 8192),
    8: (0x12, 256, 512, None, 131072), 9: (0, 71, 65, 0x653CE0, 18464),
    10: (0x12, 256, 512, None, 131072), 11: (0x12, 31, 226, 0x678500, 7296),
    12: (0, 44, 44, 0x67A180, 7744), 13: (0x12, 2048, 2048, 0x67BFC0, 4194304),
    14: (0, 44, 44, 0xA7BFC0, 7744), 15: (0x12, 512, 512, 0xA7DE00, 262144),
    16: (0x12, 1024, 2048, 0xABDE00, 2097152), 17: (0x12, 512, 64, 0xCBDE00, 32768),
    18: (0x12, 1024, 1024, 0xCC5E00, 1048576), 19: (0x12, 256, 256, 0xDC5E00, 65536),
    20: (0, 512, 1024, 0xDD5E00, 2097152), 21: (0x12, 512, 128, 0xFD5E00, 65664),
    22: (0, 512, 512, 0xFE5E80, 1048576), 23: (0, 67, 67, 0x10E5E80, 17984),
    24: (0x12, 256, 256, 0x10EA4C0, 23360),
}

# ---------------- ETC2 / EAC decoder (port of etcdec.cxx) ----------------

def gbh(w, size, pos):  # GETBITSHIGH: pos in 32..64 numbering of the high word
    return (w >> ((pos - 32) - size + 1)) & ((1 << size) - 1)

def gb(w, size, pos):   # GETBITS: pos in 0..31 numbering
    return (w >> (pos - size + 1)) & ((1 << size) - 1)

def clamp(v):
    return 0 if v < 0 else (255 if v > 255 else v)

def sext3(v):
    return v - 8 if v & 4 else v

def ex4(v):  # 4 -> 8 bit replication
    return (v << 4) | v

def ex5(v):
    return (v << 3) | (v >> 2)

def ex6(v):
    return (v << 2) | (v >> 4)

def ex7(v):
    return (v << 1) | (v >> 6)

DIST_T_H = [3, 6, 11, 16, 23, 32, 41, 64]
MODS = [[-8, -2, 2, 8], [-8, -2, 2, 8], [-17, -5, 5, 17], [-17, -5, 5, 17],
        [-29, -9, 9, 29], [-29, -9, 9, 29], [-42, -13, 13, 42], [-42, -13, 13, 42],
        [-60, -18, 18, 60], [-60, -18, 18, 60], [-80, -24, 24, 80], [-80, -24, 24, 80],
        [-106, -33, 33, 106], [-106, -33, 33, 106], [-183, -47, 47, 183], [-183, -47, 47, 183]]
UNSCRAMBLE = [2, 3, 1, 0]

ALPHA_BASE = [[-15, -9, -6, -3], [-13, -10, -7, -3], [-13, -8, -5, -2], [-13, -6, -4, -2],
              [-12, -8, -6, -3], [-11, -9, -7, -3], [-11, -8, -7, -4], [-11, -8, -5, -3],
              [-10, -8, -6, -2], [-10, -8, -5, -2], [-10, -8, -4, -2], [-10, -7, -5, -2],
              [-10, -7, -4, -3], [-10, -3, -2, -1], [-9, -8, -6, -4], [-9, -7, -5, -3]]

def build_alpha_table():
    t = [[0] * 8 for _ in range(256)]
    for i in range(16, 32):
        for j in range(8):
            buf = ALPHA_BASE[i - 16][3 - j % 4]
            t[i][j] = buf if j < 4 else -buf - 1
    for i in range(256):
        mul, row = i // 16, 16 + i % 16
        for j in range(8):
            t[i][j] = t[row][j] * mul
    return t

ALPHA_TABLE = build_alpha_table()

def block_indices(p2):
    # per-pixel 2-bit index, pixel p = x*4+y (column-major): MSB at bit p+16, LSB at bit p
    return [(((p2 >> (p + 16)) & 1) << 1) | ((p2 >> p) & 1) for p in range(16)]

def diff_flip(p1, p2, differential):
    flip = gbh(p1, 1, 32)
    if differential:
        e1 = [gbh(p1, 5, 63), gbh(p1, 5, 55), gbh(p1, 5, 47)]
        d = [sext3(gbh(p1, 3, 58)), sext3(gbh(p1, 3, 50)), sext3(gbh(p1, 3, 42))]
        colors = [[ex5(v) for v in e1], [ex5(e1[k] + d[k]) for k in range(3)]]
    else:
        colors = [[ex4(gbh(p1, 4, 63)), ex4(gbh(p1, 4, 55)), ex4(gbh(p1, 4, 47))],
                  [ex4(gbh(p1, 4, 59)), ex4(gbh(p1, 4, 51)), ex4(gbh(p1, 4, 43))]]
    tables = [gbh(p1, 3, 39) << 1, gbh(p1, 3, 36) << 1]
    px = []
    for p, idx in enumerate(block_indices(p2)):
        x, y = p // 4, p % 4
        sub = 0 if (x < 2 if not flip else y < 2) else 1
        mod = MODS[tables[sub]][UNSCRAMBLE[idx]]
        px.append(tuple(clamp(colors[sub][k] + mod) for k in range(3)))
    return px

def t_mode(p1, p2):
    w1 = ((p1 >> 1) & ~1) | (p1 & 1)          # unstuff59bits
    w1 = (w1 & ~(3 << 25)) | (gbh(p1, 2, 60) << 25)
    w1 &= ~(0x1F << 27)
    c0 = [ex4(gbh(w1, 4, 58)), ex4(gbh(w1, 4, 54)), ex4(gbh(w1, 4, 50))]
    c1 = [ex4(gbh(w1, 4, 46)), ex4(gbh(w1, 4, 42)), ex4(gbh(w1, 4, 38))]
    d = DIST_T_H[gbh(w1, 3, 34)]
    pc = [c0, [clamp(c1[k] + d) for k in range(3)], c1, [clamp(c1[k] - d) for k in range(3)]]
    return [pc[i] for i in block_indices(p2)]

def h_mode(p1, p2):
    w1 = ((gbh(p1, 7, 62) << 19) | (gbh(p1, 2, 52) << 17)  # unstuff58bits
          | (gbh(p1, 16, 49) << 1) | gbh(p1, 1, 32))
    c0 = [ex4(gbh(w1, 4, 57)), ex4(gbh(w1, 4, 53)), ex4(gbh(w1, 4, 49))]
    c1 = [ex4(gbh(w1, 4, 45)), ex4(gbh(w1, 4, 41)), ex4(gbh(w1, 4, 37))]
    d = DIST_T_H[(gbh(w1, 2, 33) << 1) | (gbh(w1, 12, 57) >= gbh(w1, 12, 45))]
    pc = [[clamp(c0[k] + d) for k in range(3)], [clamp(c0[k] - d) for k in range(3)],
          [clamp(c1[k] + d) for k in range(3)], [clamp(c1[k] - d) for k in range(3)]]
    return [pc[i] for i in block_indices(p2)]

def planar_mode(p1, p2):
    O = [ex6(gbh(p1, 6, 62)), ex7((gbh(p1, 1, 56) << 6) | gbh(p1, 6, 54)),
         ex6((gbh(p1, 1, 48) << 5) | (gbh(p1, 2, 44) << 3) | gbh(p1, 3, 41))]
    H = [ex6((gbh(p1, 5, 38) << 1) | gbh(p1, 1, 32)), ex7(gb(p2, 7, 31)), ex6(gb(p2, 6, 24))]
    V = [ex6(gb(p2, 6, 25)), ex7(gb(p2, 7, 19)), ex6(gb(p2, 6, 12))]
    px = [None] * 16
    for y in range(4):
        for x in range(4):
            px[x * 4 + y] = tuple(
                clamp((x * (H[k] - O[k]) + y * (V[k] - O[k]) + 4 * O[k] + 2) >> 2)
                for k in range(3))
    return px

def decode_rgb_block(blk):
    p1, p2 = struct.unpack(">II", blk)
    if gbh(p1, 1, 33):  # diff bit set: check for ETC2 T/H/planar overflow modes
        e1 = [gbh(p1, 5, 63), gbh(p1, 5, 55), gbh(p1, 5, 47)]
        d = [sext3(gbh(p1, 3, 58)), sext3(gbh(p1, 3, 50)), sext3(gbh(p1, 3, 42))]
        r, g, b = (e1[k] + d[k] for k in range(3))
        if not 0 <= r <= 31:
            return t_mode(p1, p2), "T"
        if not 0 <= g <= 31:
            return h_mode(p1, p2), "H"
        if not 0 <= b <= 31:
            return planar_mode(p1, p2), "planar"
        return diff_flip(p1, p2, True), "differential"
    return diff_flip(p1, p2, False), "individual"

def decode_alpha_block(blk):
    base, tab = blk[0], blk[1]
    bits = int.from_bytes(blk[2:8], "big")
    alpha = [0] * 16
    for p in range(16):  # column-major read order, 3 bits MSB-first per pixel
        idx = (bits >> (45 - p * 3)) & 7
        alpha[p] = clamp(base + ALPHA_TABLE[tab][idx])
    return alpha

def decode_etc2(data, w, h):
    bw, bh = (w + 3) // 4, (h + 3) // 4
    pw, ph = bw * 4, bh * 4
    img = bytearray(pw * ph * 4)
    modes = {}
    for by in range(bh):
        for bx in range(bw):
            off = (by * bw + bx) * 16
            alpha = decode_alpha_block(data[off:off + 8])
            rgb, mode = decode_rgb_block(data[off + 8:off + 16])
            modes[mode] = modes.get(mode, 0) + 1
            for p in range(16):
                x, y = bx * 4 + p // 4, by * 4 + p % 4
                o = (y * pw + x) * 4
                img[o:o + 4] = bytes((*rgb[p], alpha[p]))
    return img, pw, ph, modes

# ---------------- ELF / descriptor handling ----------------

def load_segments(data):
    phoff = struct.unpack_from("<Q", data, 0x20)[0]
    phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    segs = []
    for i in range(phnum):
        p_type, _, p_off, p_vaddr, _, p_filesz, _, _ = struct.unpack_from(
            "<IIQQQQQQ", data, phoff + i * phentsize)
        if p_type == 1:
            segs.append((p_vaddr, p_off, p_filesz))
    return segs

def v2o(segs, vaddr):
    for vaddr0, off0, filesz in segs:
        if vaddr0 <= vaddr < vaddr0 + filesz:
            return off0 + (vaddr - vaddr0)
    raise ValueError(f"vaddr {vaddr:#x} not in any PT_LOAD")

def main():
    data = BIN.read_bytes()
    segs = load_segments(data)
    OUT.mkdir(parents=True, exist_ok=True)
    stats, anomalies = [], []
    for i in range(N_DESC):
        e = v2o(segs, TABLE_VADDR + i * 0x80)
        w, h = struct.unpack_from("<II", data, e + 4)
        fmt, mips = data[e + 0xC], data[e + 0xD]
        ptr = struct.unpack_from("<Q", data, e + 0x10)[0]
        expected = w * h * 4 if fmt == 0 else ((w + 3) // 4) * ((h + 3) // 4) * 16
        rep = REPORT[i]
        errs = []
        if (fmt, w, h) != rep[:3] or (rep[3] is not None and ptr != rep[3]):
            errs.append("descriptor mismatch vs report")
        if expected != rep[4]:
            errs.append(f"report bytes {rep[4]} != format*size {expected}")
        if mips != 1:
            errs.append(f"mips={mips}")
        if errs:
            anomalies.append((i, errs))
        px = v2o(segs, ptr)
        name = f"tex_{i:02d}_{w}x{h}_{FMT.get(fmt, hex(fmt))}.png"
        entry = {"index": i, "format": FMT.get(fmt, hex(fmt)), "size": [w, h],
                 "vaddr": hex(ptr), "expected_bytes": expected, "report_bytes": rep[4],
                 "png": name}
        if fmt == 0:
            Image.frombytes("RGBA", (w, h), data[px:px + expected]).save(OUT / name)
            entry["png_dims"] = [w, h]
        else:
            raw, pw, ph, modes = decode_etc2(data[px:px + expected], w, h)
            Image.frombytes("RGBA", (pw, ph), bytes(raw)).save(OUT / name)
            entry.update(png_dims=[pw, ph], block_modes=modes)
        stats.append(entry)
        print(f"[{i:2d}] {FMT.get(fmt, hex(fmt)):10s} {w:4d}x{h:<4d} @{ptr:#x} -> {name}"
              + (f"  modes={modes}" if fmt != 0 else ""))
    (TASK / "stats.json").write_text(json.dumps(stats, indent=1))
    if anomalies:
        print("\nANOMALIES:")
        for i, errs in anomalies:
            print(f"  tex {i}: {'; '.join(errs)}")
    else:
        print("\nAll 25 descriptors match the report; no anomalies.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
