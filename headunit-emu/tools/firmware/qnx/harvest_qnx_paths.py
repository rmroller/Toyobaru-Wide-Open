#!/usr/bin/env python3
"""Harvest path-like literal strings from (LZO/UCL-compressed) QNX IFS images.
Directory regions are literal-heavy so most paths survive intact; fragments near
LZO match opcodes are expected. Not a byte-exact unpack -- use QNX `dumpifs` for that."""
from pathlib import Path
import re, os, sys
BASE = Path(__file__).resolve().parents[3] / "local-data/firmware/us/a14/extracted/qnx"
files = ['basefs.ifs', 'early.ifs', os.path.join('dos', 'FHI-sd.ifs')]

# plausible absolute/relative QNX unix paths
ROOTS = ('bin/', 'sbin/', 'usr/', 'lib/', 'etc/', 'dev/', 'var/', 'proc/', 'tmp/',
         'opt/', 'share/', 'scripts/', 'boot/', 'sys/', 'base/', 'data/')
rx = re.compile(rb'[A-Za-z0-9_][A-Za-z0-9_./+\-]{3,100}')

def harvest(path):
    data = open(path, 'rb').read()
    paths = set()
    for m in rx.finditer(data):
        s = m.group(0).decode('latin-1')
        if '/' in s and (s.startswith(ROOTS) or any('/'+r in s+'/' for r in ('bin','sbin','lib','etc','usr','dev','var','proc'))):
            if not s.endswith('/'):
                paths.add(s)
    return paths

allp = {}
for f in files:
    p = os.path.join(BASE, f)
    hs = harvest(p)
    allp[f] = hs
    print(f"\n==== {f}: {len(hs)} path-like strings ====")

# top-level directory histogram across basefs (the main OS)
from collections import Counter
base = allp['basefs.ifs']
top = Counter(s.split('/')[0] for s in base if not s.startswith('/'))
print("\n-- basefs top-level dirs (first path segment) --")
for k, v in top.most_common(25):
    print(f"   {k:<16} {v}")

def show(group, pats, limit=40):
    print(f"\n-- basefs: {group} --")
    hits = sorted(s for s in base if any(p in s for p in pats))
    for s in hits[:limit]:
        print("   " + s)

show("sshd / ssh / auth", ['ssh', 'sshd', 'auth', 'passwd', 'shadow', 'login', 'pam'])
show("proc/boot binaries & drivers", ['proc/boot/', 'devc-', 'io-', 'dev-', 'mm/', 'npm-'])
show("vehicle / CAN / camera / diag services", ['can', 'camera', 'vehicle', 'diag', 'repro', 'rvc'])
show("config / etc", ['etc/', '.cfg', '.conf', '.xml', 'config'])
