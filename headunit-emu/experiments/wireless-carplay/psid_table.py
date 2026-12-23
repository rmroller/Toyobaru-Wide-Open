"""Decode the 16-byte CsrWifi*Psid* constant structures in csr_wifi_application into a
name -> PSID-number table. Struct layout (validated against anchors 0x8021/0x8023 and
known value sizes):
  u16 psid | u8 dataType | u8 access | u32 flagsOrElem | u32 minLen | u32 maxLen

usage: psid_table.py [csv]
"""
import io
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"


def main():
    raw = APP.read_bytes()
    elf = ELFFile(io.BytesIO(raw))
    segs = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]

    def va2off(va):
        for s in segs:
            if s["p_vaddr"] <= va < s["p_vaddr"] + s["p_filesz"]:
                return s["p_offset"] + (va - s["p_vaddr"])
        return None

    ds = elf.get_section_by_name(".dynsym")
    rows = []
    for s in ds.iter_symbols():
        n = s.name
        if "Psid" not in n or s["st_info"]["type"] != "STT_OBJECT" or s["st_size"] != 16:
            continue
        off = va2off(s["st_value"])
        psid, dtype, access, flags, mn, mx = struct.unpack_from("<HBBIII", raw, off)
        rows.append((psid, n, dtype, access, flags, mn, mx, s["st_value"], off))
    rows.sort()
    csv = len(sys.argv) > 1 and sys.argv[1] == "csv"
    for psid, n, dtype, access, flags, mn, mx, va, off in rows:
        if csv:
            print(f"0x{psid:04x},{n},{dtype},{access:#x},{flags:#x},{mn},{mx},{va:#x},{off:#x}")
        else:
            print(f"0x{psid:04x} {n:58s} type={dtype:<3} acc={access:#04x} flg={flags:#010x} min={mn:<5} max={mx:#x}")
    print(f"# {len(rows)} Psid objects", file=sys.stderr)


if __name__ == "__main__":
    main()
