"""Shared QNX x86-64 PIE helper for the qnx-re analysis scripts.

These stripped QNX Neutrino ELFs carry no section headers, so
get_section_by_name('.dynsym') returns nothing. Symbols are enumerated by
walking PT_DYNAMIC (DT_SYMTAB/DT_STRTAB/DT_GNU_HASH) directly.
"""
import struct
import sys

from capstone import CS_ARCH_X86, CS_MODE_64, Cs
from elftools.elf.elffile import ELFFile


class QnxElf:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as fh:
            self.data = fh.read()
        self.elf = ELFFile(open(path, "rb"))
        self.loads = [s for s in self.elf.iter_segments() if s["p_type"] == "PT_LOAD"]
        self.text = next((s for s in self.loads if s["p_flags"] & 0x1), self.loads[0])
        self.rw = next((s for s in self.loads if s["p_flags"] & 0x2), self.loads[-1])
        self._cs = Cs(CS_ARCH_X86, CS_MODE_64)
        self._cs.detail = False

    def seg_of(self, vaddr):
        for s in self.loads:
            lo = s["p_vaddr"]
            if lo <= vaddr < lo + s["p_memsz"]:
                return s
        return None

    def vaddr_to_off(self, vaddr):
        s = self.seg_of(vaddr)
        if s is None or vaddr - s["p_vaddr"] >= s["p_filesz"]:
            return None
        return s["p_offset"] + (vaddr - s["p_vaddr"])

    def off_to_vaddr(self, off):
        for s in self.loads:
            lo, sz = s["p_offset"], s["p_filesz"]
            if lo <= off < lo + sz:
                return s["p_vaddr"] + (off - lo)
        return None

    def read_va(self, vaddr, n):
        off = self.vaddr_to_off(vaddr)
        return None if off is None else self.data[off:off + n]

    @property
    def text_range(self):
        return self.text["p_vaddr"], self.text["p_vaddr"] + self.text["p_memsz"]

    def in_text(self, vaddr):
        lo, hi = self.text_range
        return lo <= vaddr < hi

    def dynsyms(self):
        """Yield (name, st_value) by walking PT_DYNAMIC manually."""
        dyn = next((s for s in self.elf.iter_segments() if s["p_type"] == "PT_DYNAMIC"), None)
        if dyn is None:
            return
        symtab = strtab = gnuhash = None
        syment = 24
        for t in dyn.iter_tags():
            tag = t.entry.d_tag
            if tag == "DT_SYMTAB":
                symtab = t.entry.d_val
            elif tag == "DT_STRTAB":
                strtab = t.entry.d_val
            elif tag == "DT_GNU_HASH":
                gnuhash = t.entry.d_val
            elif tag == "DT_SYMENT":
                syment = t.entry.d_val
        if symtab is None or strtab is None:
            return
        nsyms = self._gnu_hash_count(gnuhash) if gnuhash is not None else 0
        if not nsyms:
            # Fall back: read until the entry runs past the segment.
            nsyms = (self.seg_of(symtab)["p_vaddr"]
                     + self.seg_of(symtab)["p_filesz"] - symtab) // syment
        sym_off = self.vaddr_to_off(symtab)
        str_off = self.vaddr_to_off(strtab)
        for i in range(nsyms):
            base = sym_off + i * syment
            name_idx, = struct.unpack_from("<I", self.data, base)
            st_value, = struct.unpack_from("<Q", self.data, base + 8)
            end = self.data.index(b"\0", str_off + name_idx)
            name = self.data[str_off + name_idx:end].decode("latin1")
            yield name, st_value

    def _gnu_hash_count(self, gnuhash_va):
        off = self.vaddr_to_off(gnuhash_va)
        if off is None:
            return 0
        nbuckets, symoffset, bloom_size, _ = struct.unpack_from("<IIII", self.data, off)
        buckets_off = off + 16 + bloom_size * 8
        buckets = struct.unpack_from("<%dI" % nbuckets, self.data, buckets_off)
        last = max(buckets) if buckets else 0
        if last < symoffset:
            return symoffset
        chain_off = buckets_off + nbuckets * 4
        idx = last
        while True:
            h, = struct.unpack_from("<I", self.data, chain_off + (idx - symoffset) * 4)
            idx += 1
            if h & 1:
                break
        return idx

    def disasm(self, vaddr, n):
        off = self.vaddr_to_off(vaddr)
        if off is None:
            return []
        return list(self._cs.disasm(self.data[off:off + n], vaddr))

    def find_pointers(self, lo, hi):
        """Scan the RW segment for 8-byte LE pointers landing in [lo, hi)."""
        s = self.rw
        base_off, base_va, sz = s["p_offset"], s["p_vaddr"], s["p_filesz"]
        hits = []
        for i in range(0, sz - 7):
            ptr, = struct.unpack_from("<Q", self.data, base_off + i)
            if lo <= ptr < hi:
                hits.append((base_va + i, ptr))
        return hits


def _self_check(path):
    qe = QnxElf(path)
    print("segments:")
    for s in qe.loads:
        print("  LOAD vaddr=%#x filesz=%#x memsz=%#x off=%#x flags=%d"
              % (s["p_vaddr"], s["p_filesz"], s["p_memsz"], s["p_offset"], s["p_flags"]))
    lo, hi = qe.text_range
    print("text segment %#x..%#x" % (lo, hi))
    print("RW segment vaddr %#x" % qe.rw["p_vaddr"])
    print("dynamic-symbol count:", sum(1 for _ in qe.dynsyms()))


if __name__ == "__main__":
    _self_check(sys.argv[1])
