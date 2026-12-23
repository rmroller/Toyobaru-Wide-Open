"""Disassemble csr app ptest download loop + PTDL ctor + transports (read-only)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from csr_eir_callgraph import Lib

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"
OUT = ROOT / ".agents/tasks/firmware-ap-enable/evidence/csrapp_disasm2.txt"

ADDRS = [
    (0x5A573A, "download_loop (called by DownloadFirmware)"),
    (0x5D5664, "XbvChunkPtdl ctor"),
    (0x5D53AE, "XbvChunkFwdl ctor"),
    (0x5A494C, "pre_download (called by LoadFirmware before DownloadFirmware)"),
    (0x5A45EE, "GetPtTransStream"),
    (0x5A4312, "GetTransports"),
    (0x5A7D06, "CSRC9xxxSetup"),
    (0x5A7110, "PtReadVerify"),
    (0x5A72B4, "PtWriteVerify"),
    (0x5A7454, "PtReadBlockVerify"),
    (0x5A75E8, "PtWriteBlockVerify"),
    (0x5902FC, "CsrWifiPtestFwLoadReqHandler"),
    (0x590186, "CsrWifiPtestFwLoadFileReqHandler"),
    (0x5A4132, "RunCommand(u16,u32*)"),
    (0x5A6A30, "WaitForChip"),
    (0x5A4E82, "SetStartAddresses"),
]

out = open(OUT, "w", encoding="utf-8")
L = Lib(APP)
for a, label in ADDRS:
    try:
        s, e = L.func_range(a)
    except ValueError:
        print(f"### {label} @{a:#x} NOT A FUNC START", file=out)
        continue
    print(f"### {label} va={s:#x} size={e - s:#x}", file=out)
    for i in L.insns(s, e):
        note = ""
        if i.operands and i.operands[0].type == 1 and (i.mnemonic == "call" or i.mnemonic.startswith("j")):
            note = "  ; " + L.name_at(i.operands[0].imm)
        print(f"  {i.address:#x}: {i.mnemonic:6} {i.op_str}{note}", file=out)
    print("", file=out)
out.close()
print("DONE")
