#!/usr/bin/env python3
from pathlib import Path
import zlib, hashlib, os, struct
BASE = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14"

def crc32(p):
    c = 0
    with open(p, 'rb') as f:
        for ch in iter(lambda: f.read(1 << 20), b''):
            c = zlib.crc32(ch, c)
    return c & 0xffffffff

def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for ch in iter(lambda: f.read(1 << 20), b''):
            h.update(ch)
    return h.hexdigest()

def parse_hashlist(p):
    d = open(p, 'rb').read()
    ver, cnt = struct.unpack_from('>HH', d, 0)
    esz = struct.unpack_from('>H', d, 4)[0]
    out = []
    for i in range(cnt):
        off = 16 + i * esz
        name = d[off:off+128].split(b'\x00')[0].decode('latin-1')
        chk = d[off+128:off+132].hex()
        out.append((name, chk))
    return ver, cnt, esz, out

print("== HASHLISTEX parse + CRC verify ==")
hl_map = {
    'NAVILRFS': (r'carved\NAVILRFS\HASHLISTEX.DAT', r'carved\NAVILRFS'),
    'NAVIQRFS': (r'carved\NAVIQRFS\HASHLISTEX.DAT', r'carved\NAVIQRFS'),
    'NAVIHVOS': (r'carved\NAVIHVOS\HASHLISTEX.DAT', r'carved\NAVIHVOS'),
}
for sec, (hlp, folder) in hl_map.items():
    ver, cnt, esz, entries = parse_hashlist(os.path.join(BASE, hlp))
    print(f"\n[{sec}] ver=0x{ver:04x} count={cnt} entrysize=0x{esz:x}")
    for name, chk in entries:
        fp = os.path.join(BASE, folder, name)
        if os.path.exists(fp):
            c = crc32(fp)
            be = f"{c:08x}"; le = struct.pack('<I', c).hex()
            match = 'CRC32-BE' if be == chk else ('CRC32-LE' if le == chk else 'no-match')
            print(f"   {name:<24} listed={chk}  crc32={be}  -> {match}")
        else:
            print(f"   {name:<24} listed={chk}  (file absent)")

print("\n== SHA-256 provenance (carved images + source pkg) ==")
for rel in [r'ALLUPD-NAVI.pkg', r'carved\NAVILRFS\Linux_rfs.img',
            r'carved\NAVIQRFS\QNX_rfs.img', r'carved\NAVIHVOS\hvImage_abl_emmc.img',
            r'carved\NAVIHVOS\bzImage']:
    p = os.path.join(BASE, rel)
    print(f"   {sha256(p)}  {rel}")
