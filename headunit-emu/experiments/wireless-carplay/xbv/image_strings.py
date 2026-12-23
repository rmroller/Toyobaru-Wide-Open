"""Dump all strings from the merged subsys2 shadow image (per address space)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xbv_tool as X
from hcf_analyze import merge_ptdls, flatten, HCF_DIR, EVID

blob = (HCF_DIR / "CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf").read_bytes()
maps, _ = merge_ptdls(blob)

for space in sorted(maps):
    flat, base = flatten(maps, space)
    out = EVID / f"image_strings_space{space:02x}.txt"
    with open(out, "w", encoding="utf-8", errors="replace") as f:
        i = 0
        while i < len(flat):
            if 32 <= flat[i] < 127:
                j = flat.find(b"\0", i)
                if j < 0:
                    j = len(flat)
                s = flat[i:j]
                if len(s) >= 5:
                    f.write("%#08x: %s\n" % (base + i, s.decode("ascii", "replace")))
                i = j + 1
            else:
                i += 1
    print(out, "written")
