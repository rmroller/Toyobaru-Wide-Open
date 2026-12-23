#!/usr/bin/env python3
from pathlib import Path
import sys, re, gzip, lzma, zlib, bz2, io, os
BASE = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14"

bz = open(os.path.join(BASE, r'carved\NAVIHVOS\bzImage'), 'rb').read()
setup_sects = bz[0x1f1] or 4
pm_start = (setup_sects + 1) * 512
print(f"bzImage: {len(bz):,} bytes, setup_sects={setup_sects}, pm_start=0x{pm_start:x}")

MAGICS = {
    'gzip': b'\x1f\x8b\x08',
    'xz':   b'\xfd7zXZ\x00',
    'bzip2':b'BZh',
    'lzma': b'\x5d\x00\x00',
    'lz4':  b'\x02!L\x18',
    'lzop': b'\x89LZO',
    'zstd': b'\x28\xb5\x2f\xfd',
}

def find_all(hay, needle, start):
    out = []; i = start
    while True:
        j = hay.find(needle, i)
        if j < 0: break
        out.append(j); i = j + 1
    return out

MAGICS['lz4f'] = b'\x04"M\x18'  # lz4 frame

def decomp(name, blob):
    if name == 'gzip':
        return zlib.decompressobj(31).decompress(blob)
    if name == 'xz':
        return lzma.LZMADecompressor(format=lzma.FORMAT_XZ).decompress(blob)
    if name == 'lzma':
        return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(blob)
    if name == 'bzip2':
        return bz2.BZ2Decompressor().decompress(blob)
    if name == 'lz4f':
        import lz4.frame
        return lz4.frame.decompress(blob)
    if name == 'zstd':
        import zstandard
        return zstandard.ZstdDecompressor().decompressobj().decompress(blob)
    return b''

vmlinux = None
for name, mg in MAGICS.items():
    for off in find_all(bz, mg, pm_start)[:5]:
        try:
            d = decomp(name, bz[off:])
            if len(d) > 1_000_000:
                print(f"  decompressed via {name}@0x{off:x} -> {len(d):,} bytes")
                vmlinux = d; break
        except Exception:
            continue
    if vmlinux: break

if not vmlinux:
    print("!! could not decompress; scanning raw bzImage instead")
    vmlinux = bz

open(os.path.join(BASE, 'vmlinux.bin'), 'wb').write(vmlinux)

def strings(data, n=6):
    return re.findall(rb'[\x20-\x7e]{%d,}' % n, data)

S = strings(vmlinux)
def grep(pat, limit=15):
    rx = re.compile(pat.encode(), re.I)
    seen = []
    for s in S:
        if rx.search(s):
            t = s.decode('latin-1')
            if t not in seen:
                seen.append(t)
    return seen[:limit]

print("\n== kernel version ==")
for s in grep(r'Linux version', 3): print("  ", s[:140])

print("\n== built-in kernel cmdline / bootparam ==")
for s in grep(r'root=|rootfstype|rootwait|console=', 8): print("  ", s[:140])

print("\n== rootfs verification machinery (dm-verity / IMA / EVM / fs-verity) ==")
for key in [r'dm-verity', r'verity', r'\bIMA\b', r'ima_', r'integrity', r'fsverity|fs-verity',
            r'EVM', r'evm_', r'roothash', r'dm_verity', r'veritysetup']:
    hits = grep(key, 6)
    if hits:
        print(f"  [{key}] ->")
        for h in hits: print("      " + h[:120])

print("\n== module/kernel signing & secure boot ==")
for key in [r'module signature', r'PKCS#7|pkcs7', r'secure boot|secureboot',
            r'MODSIGN|module.sig', r'X\.509|x509', r'bootguard|boot guard']:
    hits = grep(key, 6)
    if hits:
        print(f"  [{key}] ->")
        for h in hits: print("      " + h[:120])

print("\n== embedded config (IKCONFIG) ? ==")
ik = vmlinux.find(b'IKCFG_ST')
print("  IKCFG_ST @", hex(ik) if ik >= 0 else "absent")
if ik >= 0:
    try:
        cfg = zlib.decompressobj(31).decompress(vmlinux[ik+8:])
        cfg = cfg.decode('latin-1')
        open(os.path.join(BASE, 'kernel_config.txt'), 'w').write(cfg)
        wanted = ['DM_VERITY', 'IMA', 'INTEGRITY', 'MODULE_SIG', 'FS_VERITY',
                  'INITRAMFS_SOURCE', 'BLK_DEV_INITRD', 'EVM', 'SECURITY']
        print("  -- selected config lines --")
        for line in cfg.splitlines():
            if any(w in line for w in wanted):
                print("     " + line)
    except Exception as e:
        print("  config decompress failed:", e)

print("\n== built-in initramfs? (cpio 070701 + TRAILER) ==")
c = vmlinux.find(b'070701')
tr = vmlinux.find(b'TRAILER!!!')
print("  cpio magic @", hex(c) if c >= 0 else "absent", " TRAILER @", hex(tr) if tr >= 0 else "absent")
