"""Scan .rela.text for references into a target section+offset range — read-only."""
import io
import sys
from pathlib import Path
from elftools.elf.elffile import ELFFile

KO = Path(__file__).resolve().parents[3] / "local-files/local-data/wireless-ap-bringup/unifi_sdio.ko"
raw = KO.read_bytes()
e = ELFFile(io.BytesIO(raw))
st = e.get_section_by_name(".symtab")
sec_name = sys.argv[1]
lo = int(sys.argv[2], 0)
hi = int(sys.argv[3], 0) if len(sys.argv) > 3 else lo

rela = e.get_section_by_name(".rela.text")
# build function map for context
text_ndx = next(i for i, s in enumerate(e.iter_sections()) if s.name == ".text")
funcs = sorted(
    (s["st_value"], s.name)
    for s in st.iter_symbols()
    if s["st_shndx"] == text_ndx and s["st_info"]["type"] == "STT_FUNC" and s["st_size"]
)
import bisect

def fn_at(off):
    i = bisect.bisect_right(funcs, (off, chr(0x10FFFF))) - 1
    return funcs[i][1] if i >= 0 else "?"

for r in rela.iter_relocations():
    sym = st.get_symbol(r["r_info_sym"])
    if sym.name:
        continue
    if sym["st_shndx"] in ("SHN_UNDEF", "SHN_ABS", "SHN_COMMON"):
        continue
    sn = e.get_section(sym["st_shndx"]).name
    if sn == sec_name and lo <= r["r_addend"] <= hi:
        print(".text off=%#x (in %s) -> %s+%#x" % (r["r_offset"], fn_at(r["r_offset"]), sn, r["r_addend"]))
