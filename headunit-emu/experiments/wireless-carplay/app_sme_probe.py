"""csr_wifi_application probes for the VIF/ModeSet investigation — read-only, additive."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from csr_eir_callgraph import Lib

APP = Path(__file__).resolve().parents[3] / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"
L = Lib(APP)

cmd = sys.argv[1]
if cmd == "callers":
    name = sys.argv[2]
    for site, caller in L.callers(name):
        print("%#x in %s" % (site, caller))
elif cmd == "callees":
    name = sys.argv[2]
    for site, callee in L.callees(name):
        print("%#x -> %s" % (site, callee))
elif cmd == "dis":
    name = sys.argv[2]
    a = L.byname.get(name) if hasattr(L, "byname") else None
    if a is None:
        a = L.resolve(name)
    s, e = L.func_range(a)
    print("%s va=%#x size=%#x" % (name, s, e - s))
    for i in L.insns(s, e):
        note = ""
        if i.operands and i.operands[0].type == 1 and (i.mnemonic == "call" or i.mnemonic.startswith("j")):
            note = "  ; " + L.name_at(i.operands[0].imm)
        print("  %#x: %-7s %s%s" % (i.address, i.mnemonic, i.op_str, note))
