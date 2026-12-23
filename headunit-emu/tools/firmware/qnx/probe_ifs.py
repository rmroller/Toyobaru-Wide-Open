#!/usr/bin/env python3
import sys, struct, os
path = sys.argv[1]
data = open(path, 'rb').read()
print(f"{os.path.basename(path)} size={len(data):,}")
# startup_header at 0 ?
sig0 = struct.unpack_from('<I', data, 0)[0]
print(f"startup sig@0 = 0x{sig0:08x}")
i = 0
while True:
    j = data.find(b'imagefs', i)
    if j < 0: break
    flags = data[j+7]
    image_size, hdr_size, dir_offset = struct.unpack_from('<III', data, j+8)
    chain = struct.unpack_from('<I', data, j+40)[0]
    plausible = (0 < hdr_size < len(data)) and (0 < dir_offset < hdr_size) and (0 < image_size < 200_000_000)
    print(f" @0x{j:08x} flags=0x{flags:02x} image_size={image_size:<12,} "
          f"hdr_size={hdr_size:<8} dir_offset={dir_offset:<8} chain=0x{chain:x} "
          f"{'<== PLAUSIBLE' if plausible else ''}")
    i = j + 7
