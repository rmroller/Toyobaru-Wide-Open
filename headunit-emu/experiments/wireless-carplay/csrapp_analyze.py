"""csr_wifi_application analysis batch (read-only):
1. Psid registry array bounds + referencing functions
2. SupportedModeCombinations (0x8042) consumers
3. Ptest/XBV download symbols + disassembly of DownloadFirmware
4. TE socket AP handler symbols

Outputs to .agents/tasks/firmware-ap-enable/evidence/csrapp.txt
"""
import bisect
import re
import struct
import sys
from pathlib import Path

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_MEM, X86_REG_RIP, X86_OP_IMM
from elftools.elf.elffile import ELFFile
import io

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"
OUT = ROOT / ".agents/tasks/firmware-ap-enable/evidence/csrapp.txt"

out = open(OUT, "w", encoding="utf-8")


def p(*a):
    print(*a, file=out)


raw = APP.read_bytes()
elf = ELFFile(io.BytesIO(raw))
segs = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]


def va2off(va):
    for s in segs:
        if s["p_vaddr"] <= va < s["p_vaddr"] + s["p_filesz"]:
            return s["p_offset"] + (va - s["p_vaddr"])
    return None


def off2va(off):
    for s in segs:
        if s["p_offset"] <= off < s["p_offset"] + s["p_filesz"]:
            return s["p_vaddr"] + (off - s["p_offset"])
    return None


ds = elf.get_section_by_name(".dynsym")
funcs = {}
byname = {}
objaddr = {}
for s in ds.iter_symbols():
    if s["st_shndx"] == "SHN_UNDEF" or not s["st_value"]:
        continue
    if s["st_info"]["type"] == "STT_FUNC":
        funcs.setdefault(s["st_value"], s.name)
        byname[s.name] = s["st_value"]
    elif s["st_info"]["type"] == "STT_OBJECT":
        objaddr[s.name] = s["st_value"]
starts = sorted(funcs)

text = elf.get_section_by_name(".text")
tb, to, ts = text["sh_addr"], text["sh_offset"], text["sh_size"]
td = raw[to:to + ts]
md = Cs(CS_ARCH_X86, CS_MODE_64)
md.detail = True


def fname(va):
    i = bisect.bisect_right(starts, va) - 1
    if i >= 0:
        return f"{funcs[starts[i]]}+{va - starts[i]:#x}"
    return hex(va)


# ---- 1. registry array bounds: scan for the array of {ptr, u64} pairs around 0x693c60
p("== registry array region ==")
first = None
last = None
va = 0x693000
while va < 0x695000:
    off = va2off(va)
    v = struct.unpack_from("<Q", raw, off)[0]
    base = 0x694af0  # first Psid object va (CsrWifiSmePsidMacAddress)
    if 0x694af0 <= v <= 0x695710:
        if first is None:
            first = va
        last = va
    va += 8
p(f"registry ptr entries from {first:#x} to {last:#x}")

# ---- 2. code references to the registry array and to SupportedModeCombinations entry (0x693c60)
p("\n== code refs to registry range / SMC entry ==")
reg_lo, reg_hi = (first or 0), (last or 0)
smc_entry = 0x693c60
hits = []
for ins in md.disasm(td, tb):
    for op in ins.operands:
        if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP:
            t = ins.address + ins.size + op.mem.disp
            if t == smc_entry or (reg_lo <= t <= reg_hi and t % 8 == 0):
                hits.append((ins.address, t, ins.mnemonic, ins.op_str))
for a, t, m, o in hits[:60]:
    p(f"  {a:#x} [{fname(a)}]: {m} {o}  -> {t:#x}")

# ---- 3. ptest/xbv/download symbols
p("\n== ptest/xbv/download/ptest symbols ==")
for n, a in sorted(byname.items()):
    if re.search(r"xbv|ptestfw|downloadfirmware|ptdl|pt_download|dlfw|fwdownload", n, re.I):
        p(f"  {n} @ {a:#x}")
p("\n== objects with xbv/ptest names ==")
for n, a in sorted(objaddr.items()):
    if re.search(r"xbv|ptest|firmware", n, re.I):
        p(f"  {n} @ {a:#x}")

# ---- 4. TE AP symbols
p("\n== TE socket / AP handler symbols (sample) ==")
for n, a in sorted(byname.items()):
    if re.search(r"TeWfa(StartAp|ApConfigCommit|ApSetSecurity|Ap)|Sock|TeCommand|TeParse", n):
        p(f"  {n} @ {a:#x}")

out.close()
print("DONE")
