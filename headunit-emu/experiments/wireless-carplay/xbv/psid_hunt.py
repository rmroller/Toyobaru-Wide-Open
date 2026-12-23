"""Locate the firmware MIB/PSID descriptor table inside the merged shadow-RAM
image: cluster-search known PSID u16s (0x8021, 0x8023, 0x8042, 0x804d-0x8055,
0x80a1-0x80b2, 0x8000, 0x809d, 0xc000-0xc004) and hex-dump hot regions.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xbv_tool as X
from hcf_analyze import merge_ptdls, flatten, HCF_DIR, EVID

PSIDS = [0x8000, 0x8021, 0x8023, 0x8042, 0x804d, 0x804e, 0x804f, 0x8050, 0x8054,
         0x809d, 0x80a1, 0x80a2, 0x80a3, 0x80a4, 0x80a5, 0x80ad, 0x80b1, 0x80b2,
         0xc000, 0xc001, 0xc002, 0xc003, 0xc004, 0x801f, 0x803a, 0x806a]


def hexdump(buf, base, lo, hi, label=""):
    print(f"--- {label} [{lo:#x}-{hi:#x}] base {base:#x}")
    for a in range(lo, hi, 16):
        row = buf[a - base:a - base + 16]
        print("%08x  %-47s  %s" % (a, " ".join("%02x" % b for b in row),
                                   "".join(chr(b) if 32 <= b < 127 else "." for b in row)))


def main():
    blob = (HCF_DIR / "CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf").read_bytes()
    maps, _ = merge_ptdls(blob)
    flat, base = flatten(maps, 0x22)

    print("=== PSID u16 hit map (space 0x22) ===")
    hits = {}
    for ps in PSIDS:
        needle = struct.pack("<H", ps)
        offs = []
        i = flat.find(needle)
        while i != -1:
            offs.append(base + i)
            i = flat.find(needle, i + 1)
        hits[ps] = offs
        print(f"psid {ps:#06x}: {len(offs)} hits: {[hex(o) for o in offs[:24]]}")

    # cluster: windows of 64B containing >=2 distinct PSID hits
    print("\n=== clusters (>=2 PSIDs within 64B) ===")
    all_hits = sorted((o, ps) for ps, offs in hits.items() for o in offs)
    for i, (o, ps) in enumerate(all_hits):
        near = [(o2, ps2) for o2, ps2 in all_hits if 0 <= o2 - o <= 64]
        if len({p for _, p in near}) >= 2:
            print(f"@{o:#x}: " + ", ".join(f"{p:#06x}@{q:#x}" for q, p in near))

    print("\n=== hex around the 0x8042 cluster ===")
    hexdump(flat, base, 0x1a80, 0x2460, "0x8042 cluster")

    print("\n=== low data region (rates seen at 0xc39) ===")
    hexdump(flat, base, 0x0bc0, 0x0e00, "rates region")


if __name__ == "__main__":
    main()
