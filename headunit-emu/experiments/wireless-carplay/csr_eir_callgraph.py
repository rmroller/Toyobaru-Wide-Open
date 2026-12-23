"""Static call graph + disassembly of libwcm.so (read-only analysis).

usage: csr_eir_callgraph.py [--lib PATH] dis NAME | callers NAME | callees NAME | refs NAME | tree NAME [DEPTH]
Direct calls/jumps, PLT slots (resolved via .rela.plt) and data-pointer references
(.rela.dyn RELATIVE/64 relocs, e.g. dispatch tables) are all folded into one xref map.
"""
import bisect, struct, sys
from pathlib import Path
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_IMM, X86_OP_MEM, X86_REG_RIP
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LIB = ROOT / "local-files/local-data/wireless-plan-extract/rootfs-extras/usr/lib64/libwcm.so"


class Lib:
    def __init__(self, path=DEFAULT_LIB):
        self.raw = Path(path).read_bytes()
        import io
        self.elf = ELFFile(io.BytesIO(self.raw))
        e = self.elf
        self.text = e.get_section_by_name(".text")
        self.tbase, self.toff, self.tsize = self.text["sh_addr"], self.text["sh_offset"], self.text["sh_size"]
        self.tdata = self.raw[self.toff:self.toff + self.tsize]
        ds = e.get_section_by_name(".dynsym")
        self.funcs = {}
        for s in ds.iter_symbols():
            if s["st_shndx"] != "SHN_UNDEF" and s["st_value"] and s["st_info"]["type"] == "STT_FUNC":
                self.funcs.setdefault(s["st_value"], s.name)
        self.byname = {n: a for a, n in self.funcs.items()}
        self.starts = sorted(self.funcs)
        self.plt = {}
        plt = e.get_section_by_name(".plt")
        rela = e.get_section_by_name(".rela.plt")
        syms = e.get_section_by_name(".dynsym")
        got = {}
        for r in rela.iter_relocations():
            got[r["r_offset"]] = syms.get_symbol(r["r_info_sym"]).name
        self.gotname = got
        md = Cs(CS_ARCH_X86, CS_MODE_64)
        md.detail = True
        self.md = md
        pdata = plt.data()
        for ins in md.disasm(pdata, plt["sh_addr"]):
            if ins.mnemonic == "jmp" and ins.operands and ins.operands[0].type == X86_OP_MEM and ins.operands[0].mem.base == X86_REG_RIP:
                tgt = ins.address + ins.size + ins.operands[0].mem.disp
                if tgt in got:
                    self.plt[ins.address] = got[tgt]
        self._xrefs = None

    def vaddr_to_off(self, va):
        return self.toff + (va - self.tbase)

    def func_of(self, va):
        i = bisect.bisect_right(self.starts, va) - 1
        return self.starts[i] if i >= 0 else None

    def name_at(self, va):
        if va in self.funcs:
            return self.funcs[va]
        if va in self.plt:
            return "plt:" + self.plt[va]
        f = self.func_of(va)
        return f"{self.funcs[f]}+{va - f:#x}" if f is not None else hex(va)

    def resolve(self, name):
        if name in self.byname:
            return self.byname[name]
        return int(name, 0)

    def func_range(self, a):
        i = self.starts.index(a)
        end = self.starts[i + 1] if i + 1 < len(self.starts) else self.tbase + self.tsize
        ds = [s for s in self.elf.get_section_by_name(".dynsym").iter_symbols() if s["st_value"] == a]
        sz = max((s["st_size"] for s in ds), default=0)
        return a, min(end, a + sz) if sz else end

    def insns(self, a, b):
        o = a - self.tbase
        return list(self.md.disasm(self.tdata[o:b - self.tbase], a))

    def xrefs(self):
        """map target -> list of (source_va, kind)"""
        if self._xrefs is not None:
            return self._xrefs
        cache = Path(__file__).with_suffix(".xrefs.pkl")
        import hashlib, pickle
        key = hashlib.sha256(self.raw).hexdigest()
        if cache.exists():
            k, v = pickle.loads(cache.read_bytes())
            if k == key:
                self._xrefs = v
                return v
        x = {}
        tgt_ok = lambda t: t in self.funcs or t in self.plt
        for ins in self.md.disasm(self.tdata, self.tbase):
            m = ins.mnemonic
            if m in ("call", "jmp") or m.startswith("j"):
                if ins.operands and ins.operands[0].type == X86_OP_IMM:
                    t = ins.operands[0].imm
                    if tgt_ok(t):
                        x.setdefault(t, []).append((ins.address, "call" if m == "call" else "jmp"))
            for op in ins.operands:
                if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP and m in ("lea", "mov"):
                    t = ins.address + ins.size + op.mem.disp
                    if tgt_ok(t):
                        x.setdefault(t, []).append((ins.address, "ptr"))
        # PLT callers resolve to the exported function when the symbol is defined here
        for pa, nm in self.plt.items():
            if nm in self.byname:
                for s, k in list(x.get(pa, [])):
                    x.setdefault(self.byname[nm], []).append((s, k + "(plt)"))
        # data pointers (dispatch tables)
        dyn = self.elf.get_section_by_name(".rela.dyn")
        for r in dyn.iter_relocations():
            t = r["r_addend"] if r["r_info_type"] == 8 else None  # R_X86_64_RELATIVE
            if t is not None and t in self.funcs:
                x.setdefault(t, []).append((r["r_offset"], "data"))
        self._xrefs = x
        cache.write_bytes(pickle.dumps((key, x)))
        return x

    def callers(self, a):
        out = []
        for s, k in self.xrefs().get(a, []):
            out.append((s, k, self.name_at(s)))
        return sorted(set(out))

    def callees(self, a):
        s, e = self.func_range(a)
        out = []
        for ins in self.insns(s, e):
            if ins.operands and ins.operands[0].type == X86_OP_IMM and (ins.mnemonic == "call" or ins.mnemonic.startswith("j")):
                t = ins.operands[0].imm
                if t in self.funcs or t in self.plt:
                    nm = self.plt.get(t, self.funcs.get(t))
                    out.append((ins.address, ins.mnemonic, t, nm if t in self.funcs else "plt:" + nm))
            for op in ins.operands:
                if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP and ins.mnemonic == "lea":
                    t = ins.address + ins.size + op.mem.disp
                    if t in self.funcs:
                        out.append((ins.address, "ptr", t, self.funcs[t]))
        return out


def main():
    a = sys.argv[1:]
    lib = DEFAULT_LIB
    if a and a[0] == "--lib":
        lib, a = a[1], a[2:]
    L = Lib(lib)
    cmd, name = a[0], a[1]
    ad = L.resolve(name)
    if cmd == "dis":
        s, e = L.func_range(ad)
        print(f"{L.name_at(s)} va={s:#x} file_off={L.vaddr_to_off(s):#x} size={e - s}")
        for i in L.insns(s, e):
            note = ""
            if i.operands and i.operands[0].type == X86_OP_IMM and (i.mnemonic == "call" or i.mnemonic.startswith("j")):
                note = "  ; " + L.name_at(i.operands[0].imm)
            print(f"  {i.address:#x}: {i.mnemonic:6} {i.op_str}{note}")
    elif cmd == "callers":
        for s, k, n in L.callers(ad):
            print(f"{s:#x} {k:10} {n}")
    elif cmd == "callees":
        for s, m, t, n in L.callees(ad):
            print(f"{s:#x} {m:5} -> {t:#x} {n}")
    elif cmd == "tree":
        depth = int(a[2]) if len(a) > 2 else 3
        seen = set()

        def walk(f, d, ind):
            print("  " * ind + L.name_at(f))
            if d == 0 or f in seen or f not in L.funcs:
                return
            seen.add(f)
            for _, _, t, n in L.callees(f):
                tt = L.byname.get(n[4:], t) if n.startswith("plt:") else t
                walk(tt, d - 1, ind + 1)
        walk(ad, depth, 0)


if __name__ == "__main__":
    main()
