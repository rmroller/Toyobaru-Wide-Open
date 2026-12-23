"""PLT-aware caller scan for csr_wifi_application (ET_EXEC, calls via PLT) — read-only.

usage: app_xrefs.py SYMBOL        callers of SYMBOL (through its PLT stub or direct)
       app_xrefs.py dis SYMBOL|0xADDR
"""
import io
import sys
from pathlib import Path

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_IMM
from elftools.elf.elffile import ELFFile

APP = Path(__file__).resolve().parents[3] / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"


class App:
    def __init__(self, path=APP):
        self.raw = Path(path).read_bytes()
        self.elf = ELFFile(io.BytesIO(self.raw))
        e = self.elf
        self.md = Cs(CS_ARCH_X86, CS_MODE_64)
        self.md.detail = True
        # dynsym: name -> va
        self.dynsym = {}
        st = e.get_section_by_name(".dynsym")
        for s in st.iter_symbols():
            if s.name:
                self.dynsym.setdefault(s.name, s["st_value"])
        # plt stubs: parse .plt.sec / .plt; map got->dynsym via .rela.plt
        self.plt = {}  # plt va -> name
        rela = e.get_section_by_name(".rela.plt")
        got_plt = e.get_section_by_name(".got.plt")
        # build got addr -> name
        self.got_name = {}
        if rela:
            for r in rela.iter_relocations():
                sym = st.get_symbol(r["r_info_sym"])
                if sym.name:
                    self.got_name[r["r_offset"]] = sym.name
        # .plt.sec stubs: each is 16 bytes: jmp *got(%rip); ...
        for secname in (".plt.sec", ".plt"):
            sec = e.get_section_by_name(secname)
            if not sec:
                continue
            data = sec.data()
            base = sec["sh_addr"]
            md = self.md
            for off in range(0, len(data), 16):
                for ins in md.disasm(data[off : off + 16], base + off, count=1):
                    if ins.mnemonic == "jmp" and ins.operands[0].type == 3:  # mem
                        tgt = ins.address + ins.size + ins.operands[0].mem.disp
                        nm = self.got_name.get(tgt)
                        if nm:
                            self.plt[ins.address] = nm
                    break
        # text
        self.text = e.get_section_by_name(".text")
        self.tdata = self.text.data()
        self.tbase = self.text["sh_addr"]

    def plt_targets(self, name):
        return {va for va, nm in self.plt.items() if nm == name} | ({self.dynsym[name]} if name in self.dynsym else set())

    def callers(self, name):
        tgts = self.plt_targets(name)
        for ins in self.md.disasm(self.tdata, self.tbase):
            if ins.mnemonic in ("call", "jmp") and ins.operands and ins.operands[0].type == X86_OP_IMM:
                if ins.operands[0].imm in tgts:
                    yield ins.address

    def dis(self, va, size=0x400):
        off = va - self.tbase
        for ins in self.md.disasm(self.tdata[off : off + size], va):
            note = ""
            if ins.operands and ins.operands[0].type == X86_OP_IMM and (ins.mnemonic == "call" or ins.mnemonic.startswith("j")):
                t = ins.operands[0].imm
                note = "  ; " + (self.plt.get(t) or next((n for n, v in self.dynsym.items() if v == t), hex(t)))
            print("  %#x: %-7s %s%s" % (ins.address, ins.mnemonic, ins.op_str, note))


def main():
    app = App()
    cmd = sys.argv[1]
    arg = sys.argv[2]
    if cmd == "callers":
        for site in app.callers(arg):
            print("%#x" % site)
    elif cmd == "plt":
        for va, nm in sorted(app.plt.items()):
            if arg.lower() in nm.lower():
                print("%#x %s" % (va, nm))
    elif cmd == "dis":
        va = int(arg, 0) if arg.startswith("0x") else app.dynsym[arg]
        size = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x400
        app.dis(va, size)


if __name__ == "__main__":
    main()
