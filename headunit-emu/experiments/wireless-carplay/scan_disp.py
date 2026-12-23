"""Scan unifi_sdio.ko .text for every instruction mentioning a displacement (any mnemonic).

usage: scan_disp.py HEXDISP [HEXDISP ...]
Catches forms capstone-disp scans miss: `add reg, 0x8b0`, `lea`, pushes, etc.
"""
import bisect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sapconfig_mib_disasm import Ko


def main():
    ko = Ko()
    disps = [int(a, 0) for a in sys.argv[1:]]
    pats = {d: (f"{d:#x}",) for d in disps}
    for ins in ko.md.disasm(ko.tdata, 0):
        for d, pats_ in pats.items():
            if any(p in ins.op_str for p in pats_):
                i = bisect.bisect_right(ko.starts, ins.address) - 1
                fn = ko.funcs.get(ko.starts[i], "?")
                print(f"{d:#x} {ins.address:06x} ({fn}): {ins.mnemonic} {ins.op_str}")


if __name__ == "__main__":
    main()
