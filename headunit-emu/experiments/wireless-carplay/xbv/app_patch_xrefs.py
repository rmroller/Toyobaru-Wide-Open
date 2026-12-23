"""Find xrefs from csr_wifi_application .text to the embedded patches_* XBV arrays."""
import bisect
import io
from pathlib import Path

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_MEM, X86_REG_RIP
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[4]
APP = ROOT / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"

raw = APP.read_bytes()
elf = ELFFile(io.BytesIO(raw))
syms = {}
for secname in (".dynsym", ".symtab"):
    sec = elf.get_section_by_name(secname)
    if not sec:
        continue
    for s in sec.iter_symbols():
        if s.name and s["st_value"]:
            syms.setdefault(s.name, (s["st_value"], s["st_size"]))

targets = {n: v for n, v in syms.items() if "patches_" in n}
for n, (va, sz) in sorted(targets.items()):
    print(f"{n} va={va:#x} sz={sz:#x}")

sec = elf.get_section_by_name(".text")
tdata, tva = sec.data(), sec["sh_addr"]
name_at = {}
for n, (va, sz) in syms.items():
    if tva <= va < tva + len(tdata) and sz:
        name_at.setdefault(va, n)
starts = sorted(name_at)

md = Cs(CS_ARCH_X86, CS_MODE_64)
md.detail = True
for ins in md.disasm(tdata, tva):
    for op in ins.operands:
        if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP:
            tgt = ins.address + ins.size + op.mem.disp
            for n, (va, sz) in targets.items():
                if va <= tgt < va + sz:
                    i = bisect.bisect_right(starts, ins.address) - 1
                    fn = name_at.get(starts[i], "?") if i >= 0 else "?"
                    print("REF %s from %#x in %s: %s %s" % (n, ins.address, fn, ins.mnemonic, ins.op_str))

# also: who talks about softmac / shadow?
print("\n== softmac/shadow strings ==")
i = 0
while i < len(raw):
    if 32 <= raw[i] < 127:
        end = raw.find(b"\0", i)
        if end < 0:
            end = len(raw)
        s = raw[i:end]
        if 6 <= len(s) <= 100 and (b"softmac" in s.lower() or b"shadow" in s.lower()):
            print("@%#x: %s" % (i, s.decode("ascii", "replace")))
        i = end + 1
    else:
        i += 1
