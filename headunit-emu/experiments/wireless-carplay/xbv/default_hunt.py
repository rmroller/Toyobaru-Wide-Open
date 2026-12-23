"""Run the production 0x8042 validators (unicorn) over every grammar candidate
found in the merged subsys2 shadow image. Any candidate that passes
MibEntryValid is a plausible in-image SupportedModeCombinations table;
its AP verdict tells us whether the image default grants AP.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xbv_tool as X
from hcf_analyze import merge_ptdls, flatten, grammar_candidates, HCF_DIR, EVID
from modecomb_emu import check

blob = (HCF_DIR / "CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf").read_bytes()
maps, _ = merge_ptdls(blob)

CASES = [(0, 0x0), (1, 0x1)]
hits = []
seen = set()
for space in sorted(maps):
    flat, base = flatten(maps, space)
    for addr, ln, cand in grammar_candidates(flat, base):
        if cand in seen:
            continue
        seen.add(cand)
        try:
            res = check(cand, CASES)
        except Exception:
            continue
        if res["MibEntryValid"] == 1:
            hits.append((space, addr, cand, res))

print(f"{len(hits)} candidates pass MibEntryValid")
for space, addr, cand, res in hits:
    print(f"space {space:#04x} @{addr:#07x} {cand.hex(' ')}  ->  "
          + "  ".join(f"{k}={v}" for k, v in res.items() if k.startswith(("comb", "typectx(type=1"))))
