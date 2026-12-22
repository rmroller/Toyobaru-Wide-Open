"""Analyze devc-uartmid: confirm HDLC framing constants and the RX (switch)
direction classification against THIS ELF.

uartmid_peer.py (TX/boot decoder) cites: framing at 0x2dd0/0x27a0, receive
checks at 0x2910/0x2af0; flag 0x7e, escape 0x7d, addr 0xff, ctrl 0x03,
poly 0x8408, residue 0xF0B8, EXFM route 0x90. This confirms each against the
binary and disassembles the RX path to show how inbound route/opcode bytes are
classified (EXFM vs switch).
"""
import sys

from qnxelf import QnxElf

CITED_FUNCS = {0x2dd0: "framing A", 0x27a0: "framing B",
               0x2910: "recv check A", 0x2af0: "recv check B"}
CONSTS = {"flag 0x7e": 0x7e, "escape 0x7d": 0x7d, "addr 0xff": 0xff,
          "ctrl 0x03": 0x03, "poly 0x8408": 0x8408, "residue 0xf0b8": 0xf0b8,
          "EXFM route 0x90": 0x90}


import re

_IMM = re.compile(r"0x[0-9a-f]+")


def _all_insns(qe):
    """Linear-sweep disassembly, resyncing one byte past gaps capstone rejects."""
    lo, hi = qe.text_range
    va = lo
    while va < hi:
        got = qe.disasm(va, hi - va)
        if not got:
            va += 1
            continue
        for insn in got:
            yield insn
        va = got[-1].address + got[-1].size
        if got[-1].address + got[-1].size == va and len(got) == 0:
            va += 1


def const_present(qe, val):
    """Count occurrences of an immediate anywhere in a text instruction."""
    hits = 0
    for insn in _all_insns(qe):
        for tok in _IMM.findall(insn.op_str):
            if int(tok, 16) == val:
                hits += 1
    return hits


def dump(qe, va, n, label):
    print("---- %s @ %#x" % (label, va))
    for insn in qe.disasm(va, n):
        print("  %#x  %-7s %s" % (insn.address, insn.mnemonic, insn.op_str))
        if insn.mnemonic == "ret":
            break


def main(path):
    qe = QnxElf(path)
    lo, hi = qe.text_range
    print("devc-uartmid text %#x..%#x dynsyms=%d"
          % (lo, hi, sum(1 for _ in qe.dynsyms())))
    print("HDLC constant presence (immediate occurrences in text):")
    for name, val in CONSTS.items():
        print("  %-18s %#x  occurrences=%d" % (name, val, const_present(qe, val)))
    print("cited function entry bytes:")
    for va, label in CITED_FUNCS.items():
        if qe.vaddr_to_off(va) is None:
            print("  %s @ %#x  [GAP] outside text" % (label, va))
            continue
        dump(qe, va, 64, label)


if __name__ == "__main__":
    main(sys.argv[1])
