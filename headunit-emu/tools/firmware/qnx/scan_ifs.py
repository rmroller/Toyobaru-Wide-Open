#!/usr/bin/env python3
from pathlib import Path
import re, os, hashlib
BASE = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14"
QDIR = os.path.join(BASE, 'extracted', 'qnx')

def strings(data, minlen=5):
    return re.findall(rb'[\x20-\x7e]{%d,}' % minlen, data)

def scan(path, tokens):
    data = open(path, 'rb').read()
    print(f"\n==== {os.path.basename(path)} ({len(data):,} bytes) ====")
    # QNX startup_header signature 0x00ff7eeb appears little-endian near start
    sig = data.find(b'\xeb\x7e\xff\x00')
    print(f"  startup_header sig 0x00ff7eeb @ {sig if sig>=0 else 'not found'}")
    print(f"  imagefs marker @ {data.find(b'imagefs')}")
    s = strings(data)
    joined = b'\n'.join(s)
    for t in tokens:
        hits = sorted(set(x.decode('latin-1') for x in s if t.lower() in x.lower()))
        if hits:
            print(f"  -- token '{t.decode()}' ({len(hits)} uniq):")
            for h in hits[:12]:
                print("      " + h[:110])

TOK = [b'QNX', b'Neutrino', b'procnto', b'version', b'build', b'Copyright',
       b'ssh', b'camera', b'rvc', b'CAN', b'vehicle', b'diag', b'TG1CM', b'login']
for fn in ['early.ifs', 'basefs.ifs', os.path.join('dos', 'FHI-sd.ifs')]:
    scan(os.path.join(QDIR, fn), TOK)
