#!/usr/bin/env python3
"""Carve/fingerprint ALLUPD-NAVI.pkg (Denso/ADIT GR86 head-unit update container).

Format (reverse-engineered, big-endian), per HANDOFF section 6:
  header_len   u32 @ 0x00
  sec_count    u32 @ 0x58
  sec_off_tbl  u32[sec_count] @ 0x5C   (absolute offsets to each section header)
Per section header:
  name         cstr @ +0x04
  version      cstr @ +0x28
  entry_count  u32  @ +0x48
  entries      @ +0x4C, stride 0x98
Per entry:
  name         cstr @ +0x04 (<=0x80)
  type         u32  @ +0x84
  size         u64  @ +0x88
  offset       u64  @ +0x90   (absolute within file)

Usage:
  python parsepkg.py <pkg>            # print TOC + fingerprint only
  python parsepkg.py <pkg> <outdir>   # also carve each entry into <outdir>/<section>/<name>
"""
import sys, os, struct, math, collections

def u32(b, o): return struct.unpack_from(">I", b, o)[0]
def u64(b, o): return struct.unpack_from(">Q", b, o)[0]
def cstr(b, o, m=0x80):
    end = b.find(b"\x00", o, o + m)
    if end < 0: end = o + m
    return b[o:end].decode("latin-1", "replace")

MAGICS = [
    (b"\x53\xEF", 0x438, "ext (superblock magic @0x438)"),  # ext2/3/4 magic at 1080 within fs
    (b"QFS\x00", 0, "QNX?"),
    (b"\x22\x11\x19\x68", 0x2000, "QNX6 superblock @0x2000"),
    (b"\xEB", 0, "bzImage/boot?"),
    (b"\x1F\x8B", 0, "gzip"),
    (b"\x7FELF", 0, "ELF"),
    (b"PK\x03\x04", 0, "zip"),
    (b"\x28\xB5\x2F\xFD", 0, "zstd"),
    (b"BZh", 0, "bzip2"),
    (b"\xFD7zXZ", 0, "xz"),
]

def entropy(buf):
    if not buf: return 0.0
    c = collections.Counter(buf); n = len(buf); e = 0.0
    for v in c.values():
        p = v / n; e -= p * math.log2(p)
    return e

def fingerprint(f, off, size):
    f.seek(off); head = f.read(min(size, 0x2100))
    tags = []
    for magic, at, name in MAGICS:
        if len(head) >= at + len(magic) and head[at:at+len(magic)] == magic:
            tags.append(name)
    ent = entropy(head[:4096])
    return tags, ent, head[:16].hex(" ")

def main():
    if len(sys.argv) < 2:
        print(__doc__); return
    path = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else None
    fsz = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr = f.read(0x4000)
        header_len = u32(hdr, 0x00)
        sec_count = u32(hdr, 0x58)
        print(f"file            : {path}  ({fsz:,} bytes)")
        print(f"header_len @0x00: {header_len} (0x{header_len:x})")
        print(f"sec_count  @0x58: {sec_count}")
        if sec_count == 0 or sec_count > 64:
            print("!! sec_count implausible; dumping first 0x80 bytes for inspection:")
            print(hdr[:0x80].hex(" "))
        sec_offs = [u32(hdr, 0x5C + 4*i) for i in range(sec_count)]
        print(f"section offsets : {[hex(x) for x in sec_offs]}")
        total_entries = 0
        for si, so in enumerate(sec_offs):
            f.seek(so); sh = f.read(0x50)
            sname = cstr(sh, 0x04, 0x24)
            sver = cstr(sh, 0x28, 0x20)
            ecount = u32(sh, 0x48)
            print(f"\n== section {si}: {sname!r} ver={sver!r} entries={ecount} @0x{so:x}")
            f.seek(so + 0x4C); etbl = f.read(ecount * 0x98)
            for ei in range(ecount):
                eo = ei * 0x98
                ename = cstr(etbl, eo + 0x04, 0x80)
                etype = u32(etbl, eo + 0x84)
                esize = u64(etbl, eo + 0x88)
                eoff  = u64(etbl, eo + 0x90)
                valid = 0 <= eoff <= fsz and eoff + esize <= fsz
                tags, ent, h16 = ("", 0.0, "") if not valid else fingerprint(f, eoff, esize)
                print(f"   [{si}.{ei:02d}] {ename:<28} type={etype:<3} "
                      f"size={esize:>12,} off=0x{eoff:012x} ent={ent:4.2f} "
                      f"{','.join(tags) if tags else ''} {('' if valid else '!!BADRANGE')}  {h16}")
                total_entries += 1
                if outdir and valid and esize > 0:
                    dst_dir = os.path.join(outdir, sname)
                    os.makedirs(dst_dir, exist_ok=True)
                    dst = os.path.join(dst_dir, ename if ename else f"entry_{si}_{ei}")
                    with open(dst, "wb") as out:
                        f.seek(eoff); remaining = esize
                        while remaining:
                            chunk = f.read(min(1 << 20, remaining))
                            if not chunk: break
                            out.write(chunk); remaining -= len(chunk)
        print(f"\ntotal entries: {total_entries}")

if __name__ == "__main__":
    main()
