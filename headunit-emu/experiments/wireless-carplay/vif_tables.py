"""Find all relocation references (tables) to a symbol in unifi_sdio.ko — read-only."""
import io
import sys
from pathlib import Path
from elftools.elf.elffile import ELFFile

KO = Path(__file__).resolve().parents[3] / "local-files/local-data/wireless-ap-bringup/unifi_sdio.ko"
raw = KO.read_bytes()
e = ELFFile(io.BytesIO(raw))
st = e.get_section_by_name(".symtab")
secs = list(e.iter_sections())

target = sys.argv[1]
for sec in secs:
    if not sec.name.startswith(".rela"):
        continue
    target_sec = sec.name[5:]
    for r in sec.iter_relocations():
        sym = st.get_symbol(r["r_info_sym"])
        if sym.name == target:
            print("%s off=%#x addend=%#x (in section %s)" % (sec.name, r["r_offset"], r["r_addend"], target_sec))
