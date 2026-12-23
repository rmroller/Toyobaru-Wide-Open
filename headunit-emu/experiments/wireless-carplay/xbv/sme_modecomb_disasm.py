"""Disassemble the SME SupportedModeCombinations validator family in
csr_wifi_application (x86-64) to recover exact 0x8042 grammar semantics.
"""
import io
import sys
from pathlib import Path

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[4]
APP = ROOT / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"

raw = APP.read_bytes()
elf = ELFFile(io.BytesIO(raw))
BASE = 0x400000

FUNCS = {
    "CsrWifiPrivateIsModeCombinationMibEntryValid": 0x57758B,
    "CsrWifiPrivateIsModeCombinationValid": 0x577711,
    "h1_0x576ece": 0x576ECE,
    "h2_0x576f51": 0x576F51,
    "h3_0x576fd2": 0x576FD2,
    "h4_0x5770aa": 0x5770AA,
    "h5_0x57713d": 0x57713D,
    "h6_0x577204": 0x577204,
    "CsrWifiSmeCheckSupportedModeRestrictions": 0x4FCC46,
}

md = Cs(CS_ARCH_X86, CS_MODE_64)
names = {v: k for k, v in FUNCS.items()}
starts = sorted(FUNCS.values())

import bisect


def fname(va):
    i = bisect.bisect_right(starts, va) - 1
    return names.get(starts[i], hex(starts[i])) if i >= 0 else hex(va)


for name, va in FUNCS.items():
    i = starts.index(va)
    end = starts[i + 1] if i + 1 < len(starts) else va + 0x400
    end = min(end, va + 0x400)
    off = va - BASE
    print(f"\n== {name} va {va:#x} ==")
    for ins in md.disasm(raw[off:off + (end - va)], va):
        note = ""
        if ins.mnemonic == "call":
            try:
                tgt = int(ins.op_str.split()[-1], 16)
                note = "; " + fname(tgt)
            except ValueError:
                pass
        print(f"  {ins.address:06x}: {ins.mnemonic:8} {ins.op_str:42} {note}")
