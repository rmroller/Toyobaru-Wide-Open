#!/usr/bin/env python3
import sys, struct, os
path = sys.argv[1]
d = open(path, 'rb').read()
def u16(o): return struct.unpack_from('<H', d, o)[0]
def u32(o): return struct.unpack_from('<I', d, o)[0]
# find startup signature 0x00ff7eeb
off = d.find(b'\xeb\x7e\xff\x00')
print(f"{os.path.basename(path)} size={len(d):,}  startup_header @0x{off:x}")
b = off
version = u16(b+4); flags1 = d[b+6]; flags2 = d[b+7]
header_size = u16(b+8); machine = u16(b+10)
startup_vaddr = u32(b+0x0c); paddr_bias = u32(b+0x10); image_paddr = u32(b+0x14)
ram_paddr = u32(b+0x18); ram_size = u32(b+0x1c)
startup_size = u32(b+0x20); stored_size = u32(b+0x24)
imagefs_paddr = u32(b+0x28); imagefs_size = u32(b+0x2c)
preboot_size = u16(b+0x30)
comp = (flags1 >> 2) & 0x7
comp_name = {0:'none',1:'zlib',2:'lzo',3:'ucl'}.get(comp, f'?{comp}')
print(f" version=0x{version:x} flags1=0x{flags1:02x}(bigendian={bool(flags1&2)} compress={comp_name}) "
      f"flags2=0x{flags2:02x}")
print(f" header_size={header_size} machine=0x{machine:x} preboot_size={preboot_size}")
print(f" image_paddr=0x{image_paddr:x} paddr_bias=0x{paddr_bias:x}")
print(f" startup_size={startup_size:,} stored_size={stored_size:,}")
print(f" imagefs_paddr=0x{imagefs_paddr:x} imagefs_size(uncompressed)={imagefs_size:,}")
# file offset of imagefs (uncompressed case): imagefs_paddr - image_paddr + off
foff = imagefs_paddr - image_paddr + off
print(f" => imagefs file offset (if uncompressed) = 0x{foff:x}")
print(f"    bytes there: {d[foff:foff+16].hex(' ')}  ({d[foff:foff+8]!r})")
# stored vs uncompressed
print(f" stored_size {stored_size:,} vs file {len(d):,} vs (startup+imagefs) {startup_size+imagefs_size:,}")
