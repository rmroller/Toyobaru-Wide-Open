"""Disassemble key csr_wifi_application functions to evidence/csrapp_disasm.txt (read-only)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from csr_eir_callgraph import Lib

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"
OUT = ROOT / ".agents/tasks/firmware-ap-enable/evidence/csrapp_disasm.txt"

NAMES = [
    "_Z25unitest_download_firmwareR7XbvFile",
    "_ZN21CUniTestEnginePtestFw16DownloadFirmwareER7XbvFile",
    "_ZN21CUniTestEnginePtestFw12LoadFirmwareEPKc",
    "_ZN21CUniTestEnginePtestFw12LoadFirmwareEjPKh",
    "_ZN21CUniTestEnginePtestFw24CSRC9xxxLoadPtestViaPtapEv",
    "_ZN12XbvChunkPtdl4ReadERPKhRjj",
    "_ZN12XbvChunkFwdl4ReadERPKhRjj",
    "_ZN12XbvChunkVmeq4ReadERPKhRj",
    "_ZN12XbvChunkSltp4ReadERPKhRj",
    "_ZN12XbvChunkFwid4ReadERPKhRj",
    "CsrWifiPtestFwLoadFileReqHandler",
    "CsrWifiPtestFwLoadReqHandler",
    "_ZN21CUniTestEnginePtestFw17SetStartAddressesEv",
    "_ZN21CUniTestEnginePtestFw13CSRC9xxxSetupEttttt",
]

out = open(OUT, "w", encoding="utf-8")
L = Lib(APP)
for name in NAMES:
    a = L.byname.get(name)
    if a is None:
        print(f"### {name} NOT FOUND", file=out)
        continue
    s, e = L.func_range(a)
    print(f"### {name} va={s:#x} size={e - s:#x}", file=out)
    for i in L.insns(s, e):
        note = ""
        if i.operands and i.operands[0].type == 1 and (i.mnemonic == "call" or i.mnemonic.startswith("j")):
            note = "  ; " + L.name_at(i.operands[0].imm)
        print(f"  {i.address:#x}: {i.mnemonic:6} {i.op_str}{note}", file=out)
    print("", file=out)
out.close()
print("DONE")
