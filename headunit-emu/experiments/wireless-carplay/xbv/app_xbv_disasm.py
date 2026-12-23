"""Disassemble csr_wifi_application XbvChunk* readers (ET_EXEC x86-64, base 0x400000)
and list Xbv-related symbols/strings. Evidence for the R2 report.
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
BASE = 0x400000  # va = file_off + 0x400000 per prior report (ET_EXEC)

# dynsym map
syms = {}
for secname in (".dynsym", ".symtab"):
    sec = elf.get_section_by_name(secname)
    if not sec:
        continue
    for s in sec.iter_symbols():
        if s.name and s["st_value"]:
            syms.setdefault(s.name, (s["st_value"], s["st_size"]))

print(f"== {len(syms)} symbols ==")
xbv = sorted(n for n in syms if "Xbv" in n or "xbv" in n.lower())
for n in xbv:
    print(f"  {n} va={syms[n][0]:#x} sz={syms[n][1]:#x}")

# strings search for FAST / chunk fourccs near XBV handling
md = Cs(CS_ARCH_X86, CS_MODE_64)


def va2off(va):
    return va - BASE


def dis(name, max_bytes=0x400):
    va, sz = syms[name]
    sz = sz or max_bytes
    off = va - BASE
    print(f"\n== {name} va {va:#x} sz {sz:#x} off {off:#x} ==")
    body = raw[off:off + min(sz, max_bytes)]
    print(f"  bytes: {body[:16].hex(' ')}")
    for ins in md.disasm(body, va):
        print(f"  {ins.address:06x}: {ins.mnemonic:8} {ins.op_str}")


if __name__ == "__main__":
    names = [n for n in xbv if "Read" in n]
    for n in names:
        dis(n)
    print("\n== strings mentioning FAST/XBV1 ==")
    i = 0
    while i < len(raw):
        if 32 <= raw[i] < 127:
            end = raw.find(b"\0", i)
            if end < 0:
                end = len(raw)
            s = raw[i:end]
            if 4 <= len(s) <= 80 and (b"FAST" in s or b"XBV" in s or b"PTDL" in s or b"FWDL" in s):
                print(f"  @{i:#x}: {s.decode('ascii', 'replace')}")
            i = end + 1
        else:
            i += 1
