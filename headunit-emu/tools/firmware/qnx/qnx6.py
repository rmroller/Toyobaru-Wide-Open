#!/usr/bin/env python3
"""Read-only QNX6 (qnx6fs) walker: list the tree and optionally extract files.
Layout for this image: superblock @0x2000, data-area base 0x3000, blocksize 4096.
Usage:
  python qnx6.py                 # print directory tree
  python qnx6.py <dst_dir>       # also extract every regular file into <dst_dir>
"""
from pathlib import Path
import sys, struct, os, stat

IMG = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14/carved/NAVIQRFS/QNX_rfs.img"
DST = sys.argv[1] if len(sys.argv) > 1 else None
BASE = 0x3000
BS = 4096
ROOT_INO = 1
PTRS = BS // 4  # pointers per indirect block

f = open(IMG, 'rb')
sb = (lambda o, n: (f.seek(0x2000 + o), f.read(n))[1])

def read_dev_block(blk):
    if blk == 0xffffffff:
        return b'\x00' * BS
    f.seek(BASE + blk * BS)
    return f.read(BS)

# --- superblock root node for the inode file ---
sbuf = sb(0, 0x200)
blocksize = struct.unpack_from('<I', sbuf, 48)[0]
assert blocksize == BS, blocksize

def parse_root_node(off):
    size = struct.unpack_from('<Q', sbuf, off)[0]
    ptr = list(struct.unpack_from('<16I', sbuf, off + 8))
    levels = sbuf[off + 72]
    return size, ptr, levels

inode_size, inode_ptr, inode_levels = parse_root_node(0x48)

def collect_data_blocks(ptrs, levels):
    """Flatten a qnx6 block tree (ptrs at given indirection level) to data block numbers."""
    out = []
    for p in ptrs:
        if p == 0xffffffff:
            continue
        if levels == 0:
            out.append(p)
        else:
            sub = struct.unpack_from('<%dI' % PTRS, read_dev_block(p), 0)
            out.extend(collect_data_blocks(sub, levels - 1))
    return out

# inode table = concatenation of its data blocks
inode_blocks = collect_data_blocks(inode_ptr, inode_levels)

def read_inode(n):
    idx = n - 1  # inode number N is stored at inode-file index N-1
    blk = inode_blocks[idx * 128 // BS]
    off = (idx * 128) % BS
    e = read_dev_block(blk)[off:off + 128]
    di_size = struct.unpack_from('<Q', e, 0)[0]
    uid, gid = struct.unpack_from('<II', e, 8)
    mtime = struct.unpack_from('<I', e, 20)[0]
    mode = struct.unpack_from('<H', e, 32)[0]
    bptr = list(struct.unpack_from('<16I', e, 36))
    filelevels = e[100]
    return dict(size=di_size, uid=uid, gid=gid, mtime=mtime, mode=mode,
                bptr=bptr, levels=filelevels)

def inode_data(ino):
    blks = collect_data_blocks(ino['bptr'], ino['levels'])
    data = b''.join(read_dev_block(b) for b in blks)
    return data[:ino['size']]

LONG = struct.unpack_from  # alias

def read_dir(ino):
    data = inode_data(ino)
    entries = []
    for i in range(0, len(data), 32):
        rec = data[i:i + 32]
        if len(rec) < 32:
            break
        de_ino = struct.unpack_from('<I', rec, 0)[0]
        de_size = rec[4]
        if de_ino == 0:
            continue
        if de_size == 0xff:
            # long filename: fname stored in longfile area; show marker
            name = '<long:%s>' % rec[5:8].hex()
        else:
            name = rec[5:5 + de_size].decode('latin-1', 'replace')
        if name in ('.', '..'):
            continue
        entries.append((name, de_ino))
    return entries

def typ(mode):
    m = mode & 0xF000
    return {0x4000: 'd', 0x8000: '-', 0xA000: 'l', 0x2000: 'c', 0x6000: 'b', 0x1000: 'p'}.get(m, '?')

count = {'dir': 0, 'file': 0, 'other': 0, 'bytes': 0}

def walk(ino_no, path, depth):
    ino = read_inode(ino_no)
    t = typ(ino['mode'])
    if t == 'd':
        for name, child in sorted(read_dir(ino)):
            cino = read_inode(child)
            ct = typ(cino['mode'])
            indent = '  ' * depth
            if ct == 'd':
                count['dir'] += 1
                print(f"{indent}{name}/")
                walk(child, path + '/' + name, depth + 1)
            elif ct == '-':
                count['file'] += 1; count['bytes'] += cino['size']
                print(f"{indent}{name}  ({cino['size']} bytes, mode {oct(cino['mode'])})")
                if DST and cino['size'] < 64 * 1024 * 1024:
                    dp = os.path.join(DST, path.strip('/'), name)
                    os.makedirs(os.path.dirname(dp), exist_ok=True)
                    open(dp, 'wb').write(inode_data(cino))
            elif ct == 'l':
                count['other'] += 1
                target = inode_data(cino).decode('latin-1', 'replace')
                print(f"{indent}{name} -> {target}")
            else:
                count['other'] += 1
                print(f"{indent}{name}  [{ct}]")

print(f"inode table: {len(inode_blocks)} blocks, levels={inode_levels}")
print("/")
walk(ROOT_INO, '', 1)
print(f"\nsummary: dirs={count['dir']} files={count['file']} other={count['other']} "
      f"total_file_bytes={count['bytes']:,}")
