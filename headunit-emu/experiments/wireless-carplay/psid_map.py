"""Enumerate CsrWifi*Psid* dynamic symbols in csr_wifi_application and read their values.

The CSR SME defines PSIDs as global constants (CsrUint16/u32). If the exported symbol's
storage holds the constant, the value at the symbol's vaddr IS the PSID number.

usage: psid_map.py [FILTER]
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
    # vaddr -> file offset via PT_LOAD
    segs = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]

    def va2off(va):
        for s in segs:
            if s["p_vaddr"] <= va < s["p_vaddr"] + s["p_filesz"]:
                return s["p_offset"] + (va - s["p_vaddr"])
        return None

    ds = elf.get_section_by_name(".dynsym")
    filt = sys.argv[1].lower() if len(sys.argv) > 1 else "psid"
    rows = []
    for s in ds.iter_symbols():
        n = s.name
        if not n or filt not in n.lower():
            continue
        va, sz = s["st_value"], s["st_size"]
        shndx = s["st_shndx"]
        if shndx == "SHN_UNDEF" or not va:
            continue
        off = va2off(va)
        val = None
        if off is not None and off + min(sz or 4, 8) <= len(raw):
            if sz == 2:
                val = struct.unpack_from("<H", raw, off)[0]
            elif sz == 4:
                val = struct.unpack_from("<I", raw, off)[0]
            elif sz == 8:
                val = struct.unpack_from("<Q", raw, off)[0]
            else:
                val = raw[off:off + min(sz or 8, 16)].hex()
        rows.append((n, va, sz, s["st_info"]["type"], off, val))
    rows.sort(key=lambda r: r[0])
    for n, va, sz, ty, off, val in rows:
        vstr = ("=%#x" % val) if isinstance(val, int) else (f" hex:{val}" if val else "")
        ostr = "%#x" % off if off is not None else "-"
        print(f"{n:64s} va={va:#010x} sz={sz:<3} {ty:9s} off={ostr}{vstr}")
    print(f"# {len(rows)} symbols matched '{filt}'", file=sys.stderr)


if __name__ == "__main__":
    main()
