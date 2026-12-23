#!/usr/bin/env python3
"""Minimal QNX IFS (image filesystem) lister/extractor, à la `dumpifs`.
Parses the 'imagefs' image_header + image_dirent chain (QNX sys/image.h).
Usage: python dumpifs.py <ifs-file> [extract_dir]"""
import sys, struct, os, stat

path = sys.argv[1]
dst = sys.argv[2] if len(sys.argv) > 2 else None
data = open(path, 'rb').read()
print(f"== {os.path.basename(path)} ({len(data):,} bytes) ==")

def u16(o): return struct.unpack_from('<H', data, o)[0]
def u32(o): return struct.unpack_from('<I', data, o)[0]
def cstr(o):
    e = data.find(b'\x00', o)
    return data[o:e].decode('latin-1', 'replace'), e + 1

base = data.find(b'imagefs')
while base >= 0:
    flags = data[base + 7]
    image_size = u32(base + 8)
    hdr_size = u32(base + 12)
    dir_offset = u32(base + 16)
    chain_paddr = u32(base + 40)
    mountpoint, _ = cstr(base + 88)
    print(f"\nimagefs @0x{base:x} flags=0x{flags:02x} image_size={image_size:,} "
          f"hdr_size={hdr_size} dir_offset={dir_offset} mount='{mountpoint}' chain=0x{chain_paddr:x}")

    p = base + dir_offset
    end = base + hdr_size
    nfile = ndir = nlnk = noth = 0
    while p < end:
        dsize = u16(p)
        if dsize == 0:
            p += 4
            continue
        ino = u32(p + 4)
        mode = u32(p + 8)
        gid = u32(p + 12); uid = u32(p + 16); mtime = u32(p + 20)
        fmt = mode & 0xF000
        rec = data[p:p + dsize]
        if fmt == 0x8000:   # regular file
            foff = u32(p + 24); fsz = u32(p + 28)
            name, _ = cstr(p + 32)
            nfile += 1
            print(f"  -rwx {name:<48} {fsz:>9,}  @0x{base+foff:x} ino={ino & 0x0fffffff}")
            if dst:
                outp = os.path.join(dst, name.lstrip('/'))
                os.makedirs(os.path.dirname(outp), exist_ok=True)
                open(outp, 'wb').write(data[base + foff: base + foff + fsz])
        elif fmt == 0x4000:  # dir
            name, _ = cstr(p + 24)
            ndir += 1
            print(f"  dir  {name}")
        elif fmt == 0xA000:  # symlink
            sym_off = u16(p + 24); sym_sz = u16(p + 26)
            name, nend = cstr(p + 28)
            target, _ = cstr(nend)
            nlnk += 1
            print(f"  link {name} -> {target}")
        else:
            name, _ = cstr(p + 24) if dsize > 24 else ('?', 0)
            noth += 1
            print(f"  ({oct(fmt)}) {name}")
        p += dsize
    print(f"  -> files={nfile} dirs={ndir} links={nlnk} other={noth}")
    base = data.find(b'imagefs', base + 7) if chain_paddr else -1
