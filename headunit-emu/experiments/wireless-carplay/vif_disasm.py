"""VIF / packet-scheduler investigation helpers for unifi_sdio.ko — read-only, additive.

usage:
  vif_disasm.py strings            # locate the 'disassociate VIF' string + VIF symbols
  vif_disasm.py dis NAME           # disassemble a function (reuses sapconfig_mib_disasm.Ko)
  vif_disasm.py str PATTERN        # string search
  (any other sapconfig_mib_disasm command also works via re-export)
"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sapconfig_mib_disasm as base

KO_PATH = Path(__file__).resolve().parents[3] / "local-files/local-data/wireless-ap-bringup/unifi_sdio.ko"


def make_ko():
    return base.Ko(KO_PATH)


def strings_and_symbols(ko):
    e = ko.elf
    for sec in e.iter_sections():
        if not sec.name.startswith((".rodata", ".data")):
            continue
        d = sec.data()
        for needle in (b"disassociate VIF", b"packet scheduler", b"VifModeSet"):
            i = d.find(needle)
            while i >= 0:
                start = d.rfind(b"\0", 0, i) + 1
                end = d.find(b"\0", i)
                print("STR", sec.name, hex(start), repr(d[start:end]))
                i = d.find(needle, i + 1)
    for s in ko.symtab.iter_symbols():
        n = s.name
        if any(k in n.lower() for k in ("vif", "packetsched", "packet_sched", "schedmessage")):
            shndx = s["st_shndx"]
            sec = "" if shndx in ("SHN_UNDEF", "SHN_ABS", "SHN_COMMON") else e.get_section(shndx).name
            print("SYM %-12s %#08x sz=%#x %s" % (sec, s["st_value"], s["st_size"], n))


def main():
    ko = make_ko()
    cmd = sys.argv[1]
    if cmd == "strings":
        strings_and_symbols(ko)
        return
    arg = sys.argv[2]
    if cmd == "dis":
        ko.dis(arg)
    elif cmd == "callees":
        ko.callees(arg)
    elif cmd == "callers":
        ko.callers(arg)
    elif cmd == "xrefs":
        ko.xrefs(arg)
    elif cmd == "str":
        ko.strings(arg)
    elif cmd == "memrefs":
        ko.memrefs(arg)
    elif cmd == "memwr":
        ko.memrefs(arg, writes_only=True)
    elif cmd == "covered":
        ko.covered(arg)
    elif cmd == "rodump":
        ko.rodump(arg, sys.argv[3])


if __name__ == "__main__":
    main()
