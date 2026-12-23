"""Relocating disassembler for unifi_sdio.ko (ET_REL) — read-only analysis.

usage: sapconfig_mib_disasm.py dis NAME | callers NAME | callees NAME | str PATTERN | xrefs NAME
Call/jump targets and RIP-relative data references are resolved through .rela.text so
annotations name the real symbols and .rodata strings.
"""
import io
import struct
import sys
from pathlib import Path

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_IMM, X86_OP_MEM, X86_REG_RIP
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KO = ROOT / "local-files/local-data/wireless-ap-bringup/unifi_sdio.ko"


class Ko:
    def __init__(self, path=DEFAULT_KO):
        self.raw = Path(path).read_bytes()
        self.elf = ELFFile(io.BytesIO(self.raw))
        e = self.elf
        self.text = e.get_section_by_name(".text")
        self.tdata = self.text.data()
        self.text_ndx = next(i for i, sec in enumerate(e.iter_sections()) if sec.name == ".text")
        self.symtab = e.get_section_by_name(".symtab")
        self.symbols = {}  # name -> (section, value, size)
        self.funcs = {}  # (offset in .text) -> name
        for s in self.symtab.iter_symbols():
            if not s.name:
                continue
            self.symbols.setdefault(s.name, (s["st_shndx"], s["st_value"], s["st_size"]))
            if s["st_shndx"] == self.text_ndx and s["st_info"]["type"] == "STT_FUNC" and s["st_size"]:
                self.funcs.setdefault(s["st_value"], s.name)
        self.byname = {n: v[1] for n, v in self.symbols.items() if v[0] == self.text_ndx}
        self.starts = sorted(self.funcs)
        # relocation map for .text: r_offset -> (kind, symbol_name, addend, sec_name)
        self.relocs = {}
        rela = e.get_section_by_name(".rela.text")
        for r in rela.iter_relocations():
            sym = self.symtab.get_symbol(r["r_info_sym"])
            sec = ""
            if sym["st_shndx"] not in ("SHN_UNDEF", "SHN_ABS", "SHN_COMMON"):
                sec = e.get_section(sym["st_shndx"]).name
            self.relocs[r["r_offset"]] = (r["r_info_type"], sym.name, r["r_addend"], sec)
        self.md = Cs(CS_ARCH_X86, CS_MODE_64)
        self.md.detail = True

    def read_string(self, sec_name, offset):
        data = self.elf.get_section_by_name(sec_name).data()
        if offset >= len(data):
            return None
        end = data.find(b"\0", offset)
        return data[offset:end if end >= 0 else len(data)].decode("ascii", "replace")

    def annotate(self, ins):
        """Return annotation for a call/jmp/rip-relative insn via relocation map."""
        notes = []
        for off in range(ins.address, ins.address + ins.size):
            r = self.relocs.get(off)
            if not r:
                continue
            rtype, name, addend, sec = r
            if name:
                notes.append(f"{name}+{addend:#x}" if addend else name)
            elif sec:
                s = self.read_string(sec, addend)
                if s is not None and all(32 <= c < 127 or c in (9, 10, 13) for c in s.encode()):
                    notes.append(f'{sec}:{addend:#x} "{s[:110]}"')
                else:
                    notes.append(f"{sec}+{addend:#x}")
        return "; ".join(notes)

    def func_range(self, addr):
        import bisect
        i = bisect.bisect_right(self.starts, addr) - 1
        start = self.starts[i]
        end = self.starts[i + 1] if i + 1 < len(self.starts) else self.text["sh_size"]
        sz = self.symbols.get(self.funcs[start], (0, 0, 0))[2]
        if sz:
            end = min(end, start + sz)
        return start, end

    def dis(self, name):
        addr = self.byname[name]
        s, e = self.func_range(addr)
        print(f"{name} text_off={s:#x} size={e - s:#x}")
        for ins in self.md.disasm(self.tdata[s:e], s):
            note = self.annotate(ins)
            print(f"  {ins.address:06x}: {ins.mnemonic:8} {ins.op_str:52} {note}")

    def callees(self, name):
        addr = self.byname[name]
        s, e = self.func_range(addr)
        for ins in self.md.disasm(self.tdata[s:e], s):
            if ins.mnemonic in ("call",) or ins.mnemonic.startswith("j"):
                note = self.annotate(ins)
                if note:
                    print(f"  {ins.address:06x}: {ins.mnemonic:5} {note}")

    def callers(self, name):
        for ins in self.md.disasm(self.tdata, 0):
            if ins.mnemonic == "call" or ins.mnemonic.startswith("j"):
                note = self.annotate(ins)
                base = note.split("+")[0].split(" ")[0]
                if base == name:
                    import bisect
                    i = bisect.bisect_right(self.starts, ins.address) - 1
                    caller = self.funcs.get(self.starts[i], "?") if i >= 0 else "?"
                    print(f"  {ins.address:06x} ({caller}): {ins.mnemonic} {note}")

    def strings(self, pattern):
        pattern = pattern.lower()
        for sec in self.elf.iter_sections():
            if not sec.name.startswith((".rodata", ".data")):
                continue
            data = sec.data()
            i = 0
            while i < len(data):
                if 32 <= data[i] < 127:
                    end = data.find(b"\0", i)
                    if end < 0:
                        end = len(data)
                    s = data[i:end]
                    if len(s) >= 4 and all(32 <= c < 127 for c in s):
                        if pattern in s.decode().lower():
                            print(f"  {sec.name}:{i:#x} {s.decode()[:130]}")
                    i = end + 1
                else:
                    i += 1


    def memrefs(self, disp, writes_only=False):
        """All .text instructions referencing [reg + disp]; optionally writes only."""
        import bisect
        disp = int(disp, 0)
        for ins in self.md.disasm(self.tdata, 0):
            ops = ins.operands
            for idx, op in enumerate(ops):
                if op.type != X86_OP_MEM or op.mem.disp != disp:
                    continue
                if writes_only and idx != 0:
                    continue
                i = bisect.bisect_right(self.starts, ins.address) - 1
                fn = self.funcs.get(self.starts[i], "?")
                w = "W" if idx == 0 else "R"
                print(f"  {ins.address:06x} [{w}] ({fn}): {ins.mnemonic} {ins.op_str}")

    def covered(self, disp):
        """Stores or address-takes whose mem operand range covers byte offset disp."""
        import bisect
        disp = int(disp, 0)
        width = {1: 1, 2: 2, 4: 4, 8: 8, 16: 16}
        for ins in self.md.disasm(self.tdata, 0):
            for idx, op in enumerate(ins.operands):
                if op.type != X86_OP_MEM:
                    continue
                lo, hi = op.mem.disp, op.mem.disp + width.get(op.size, 1)
                if lo <= disp < hi and (idx == 0 or ins.mnemonic == "lea"):
                    i = bisect.bisect_right(self.starts, ins.address) - 1
                    fn = self.funcs.get(self.starts[i], "?")
                    kind = "lea" if ins.mnemonic == "lea" else ("W" if idx == 0 else "R")
                    print(f"  {ins.address:06x} [{kind}] ({fn}): {ins.mnemonic} {ins.op_str}")

    def rodump(self, off, length):
        """Dump .rodata qwords with relocation resolution (jump tables, structs)."""
        import struct
        off, length = int(off, 0), int(length, 0)
        sec = self.elf.get_section_by_name(".rodata")
        data = sec.data()
        rela = self.elf.get_section_by_name(".rela.rodata")
        relocs = {r["r_offset"]: r for r in rela.iter_relocations()}
        for o in range(off, off + length, 8):
            r = relocs.get(o)
            if r:
                sym = self.symtab.get_symbol(r["r_info_sym"])
                nm = sym.name
                if not nm and sym["st_shndx"] not in ("SHN_UNDEF", "SHN_ABS", "SHN_COMMON"):
                    sn = self.elf.get_section(sym["st_shndx"]).name
                    s = self.read_string(sn, r["r_addend"])
                    nm = '%s:%#x "%s"' % (sn, r["r_addend"], s) if s else "%s+%#x" % (sn, r["r_addend"])
                elif nm and r["r_addend"]:
                    nm = "%s+%#x" % (nm, r["r_addend"])
                print("  %#x -> %s" % (o, nm))
            else:
                print("  %#x = %#x" % (o, struct.unpack_from("<Q", data, o)[0]))

    def xrefs(self, name):
        """Find call/jmp sites whose computed target is name (reloc-free local calls)."""
        import bisect
        target = self.byname[name]
        for ins in self.md.disasm(self.tdata, 0):
            if ins.mnemonic in ("call", "jmp") and ins.operands and ins.operands[0].type == X86_OP_IMM:
                if ins.operands[0].imm == target:
                    i = bisect.bisect_right(self.starts, ins.address) - 1
                    print(f"  {ins.address:#x} in {self.funcs.get(self.starts[i], '?')}")


def main():
    ko = Ko()
    cmd = sys.argv[1]
    arg = sys.argv[2]
    if cmd == "dis":
        ko.dis(arg)
    elif cmd == "callees":
        ko.callees(arg)
    elif cmd == "callers":
        ko.callers(arg)
    elif cmd == "xrefs":
        ko.xrefs(arg)
    elif cmd == "str":
        ko.strings(arg)
    elif cmd == "memrefs":
        ko.memrefs(arg)
    elif cmd == "memwr":
        ko.memrefs(arg, writes_only=True)
    elif cmd == "covered":
        ko.covered(arg)
    elif cmd == "rodump":
        ko.rodump(arg, sys.argv[3])


if __name__ == "__main__":
    main()
