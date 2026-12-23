"""hydra_core.ko hcf parser analysis + hcf patch file dissection (read-only).

Outputs to .agents/tasks/firmware-ap-enable/evidence/hydra_hcf.txt
"""
import bisect
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sapconfig_mib_disasm import Ko

ROOT = Path(__file__).resolve().parents[3]
HYDRA = ROOT / "local-files/local-data/wireless-plan-extract/rootfs/lib/modules/denso/hydra_core.ko"
PATCH = ROOT / "local-files/local-data/wireless-plan-extract/rootfs/lib/firmware/CSR_4422666C_subsys1_patch0_fw00002C39.hcf"
OUT = ROOT / ".agents/tasks/firmware-ap-enable/evidence/hydra_hcf.txt"

out = open(OUT, "w", encoding="utf-8")


def p(*a):
    print(*a)
    print(*a, file=out)


ko = Ko(HYDRA)

p("== hydra_core hcf/patch/config symbols ==")
cands = []
for n, (sh, v, sz) in sorted(ko.symbols.items()):
    if isinstance(sh, int) and ko.elf.get_section(sh).name == ".text" and sz:
        if re.search(r"hcf|patch|config|pskey|psthf|frmsup|firmware", n, re.I):
            p(f"{n} .text {v:#x} sz {sz:#x}")
            cands.append(n)

# find users of the patch filename format strings
p("\n== callers of functions referencing patch fmt strings ==")
fmt_off = None
for off, (rt, name, add, sec) in sorted(ko.relocs.items()):
    if sec == ".rodata.str1.1" and add in (0x3c70, 0x42a4, 0x42c0):
        i = bisect.bisect_right(ko.starts, off) - 1
        fn = ko.funcs.get(ko.starts[i], "?")
        p(f".text {off:#x} in {fn} refs str1.1:{add:#x}")

# hcf file dissection
p("\n== patch hcf file ==")
raw = PATCH.read_bytes()
p(f"len {len(raw)}")
for off in range(0, len(raw), 16):
    chunk = raw[off:off + 16]
    p("%08x  %-47s  %s" % (off, " ".join("%02x" % b for b in chunk),
                              "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)))

out.close()
print("DONE")
