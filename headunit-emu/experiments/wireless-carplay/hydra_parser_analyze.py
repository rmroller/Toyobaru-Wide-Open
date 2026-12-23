"""hydra_core.ko: dump all text symbols + disassemble the patch/config file pipeline.

Outputs to .agents/tasks/firmware-ap-enable/evidence/hydra_parser.txt
"""
import bisect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sapconfig_mib_disasm import Ko

ROOT = Path(__file__).resolve().parents[3]
HYDRA = ROOT / "local-files/local-data/wireless-plan-extract/rootfs/lib/modules/denso/hydra_core.ko"
OUT = ROOT / ".agents/tasks/firmware-ap-enable/evidence/hydra_parser.txt"

out = open(OUT, "w", encoding="utf-8")


def p(*a):
    print(*a, file=out)


ko = Ko(HYDRA)

p("== all .text symbols ==")
for a in ko.starts:
    n = ko.funcs[a]
    p(f"{a:#08x} {n}")

p("\n== callers of hydra_file_patch_open / hydra_file_config_open ==")
for tname in ("hydra_file_patch_open", "hydra_file_config_open"):
    t = ko.byname.get(tname)
    p(f"-- {tname} @{t:#x}")
    for off, (rt, name, add, sec) in sorted(ko.relocs.items()):
        if name == tname or (name == ".text" and add + 4 == t):
            i = bisect.bisect_right(ko.starts, off) - 1
            p(f"   .text {off:#x} in {ko.funcs.get(ko.starts[i], '?')}")

p("\n== dis hydra_file_patch_open ==")
s, e = ko.func_range(ko.byname["hydra_file_patch_open"])
for ins in ko.md.disasm(ko.tdata[s:e], s):
    note = ko.annotate(ins)
    p(f"  {ins.address:06x}: {ins.mnemonic:8} {ins.op_str:52} {note}")

p("\n== dis hydra_file_config_open ==")
s, e = ko.func_range(ko.byname["hydra_file_config_open"])
for ins in ko.md.disasm(ko.tdata[s:e], s):
    note = ko.annotate(ins)
    p(f"  {ins.address:06x}: {ins.mnemonic:8} {ins.op_str:52} {note}")

out.close()
print("DONE")
