"""Disassemble hydra_core.ko filename/server functions (evidence for R2 report)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sapconfig_mib_disasm import Ko

ROOT = Path(__file__).resolve().parents[4]
KO_PATH = ROOT / "local-files/local-data/wireless-plan-extract/rootfs/lib/modules/denso/hydra_core.ko"

ko = Ko(KO_PATH)
for fn in ("get_patch_file_name_by_index", "hydra_file_patch_open",
           "get_config_file_name_by_index", "hydra_file_config_open",
           "hydra_file_server_thread", "hydra_file_read"):
    if fn in ko.byname:
        ko.dis(fn)
        print("=" * 100)
    else:
        print(f"MISSING: {fn}")

print("## format strings")
for pat in ("subsys", "CSR_", "%08X", "firmware"):
    print(f"-- str {pat!r}")
    ko.strings(pat)
