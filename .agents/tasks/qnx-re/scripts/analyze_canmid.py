"""Analyze CANMID_UART (the 217KB CANMiddle ELF, not the shell wrapper):
verify community context (ApID CAN, ctx 2AAC, thread CANMID_UART), locate the
UART->CAN decode routine, and recover the switch-code -> outbound-id mapping
and MID page-navigation codes.
"""
import re
import sys

from qnxelf import QnxElf

CTX_TOKENS = [b"CANMID_UART", b"CAN", b"2AAC", b"CANMiddle", b"CanMid",
              b"UART", b"SWITCH", b"Switch", b"switch", b"MID", b"page",
              b"PAGE", b"NAVI", b"nav", b"DISP", b"meter", b"Meter"]

# Decode site (inbound frame -> CAN id build + +0x80 opcode classify) and the
# two branch targets reached from the +0x80 test/compare, plus the CANID log
# format and its neighbour string.
DECODE_SITE = (0x108c0, 0x109d0)
BRANCH_TARGETS = [(0x10cd0, 0x60), (0x10e60, 0x70)]
CANID_FMT_VADDR = 0x28e12


def strings(data, minlen=4):
    for m in re.finditer(rb"[ -~]{%d,}" % minlen, data):
        yield m.start(), m.group()


def _rip_target(ins):
    m = re.search(r"rip \+ (0x[0-9a-f]+)", ins.op_str)
    return ins.address + ins.size + int(m.group(1), 16) if m else None


def _str_at(qe, vaddr):
    off = qe.vaddr_to_off(vaddr)
    if off is None:
        return None
    end = qe.data.index(b"\0", off)
    s = qe.data[off:end]
    return s if 1 < len(s) < 60 and all(32 <= c < 127 for c in s) else None


def dump_disasm(qe, lo, hi):
    for ins in qe.disasm(lo, hi - lo):
        note = ""
        if ins.mnemonic == "lea" and "rip" in ins.op_str:
            t = _rip_target(ins)
            if t == CANID_FMT_VADDR:
                note = '  ; -> "[CANID:0x%x%02x]" format'
            else:
                s = _str_at(qe, t) if t is not None else None
                if s:
                    note = '  ; "%s"' % s.decode("latin1")
        print("  %#x: %-7s %s%s" % (ins.address, ins.mnemonic, ins.op_str, note))


def main(path):
    qe = QnxElf(path)
    data = qe.data
    lo, hi = qe.text_range
    print("CANMID_UART text %#x..%#x dynsyms=%d" % (lo, hi, sum(1 for _ in qe.dynsyms())))

    print("context tokens present:")
    allstr = data
    for tok in CTX_TOKENS:
        print("  %-12s count=%d" % (tok.decode(), allstr.count(tok)))

    print("switch / nav / page candidate strings:")
    seen = set()
    for off, s in strings(data):
        low = s.lower()
        if any(k in low for k in (b"switch", b"page", b"navi", b"nav",
                                  b"left", b"right", b"up", b"down",
                                  b"select", b"back", b"enter", b"disp",
                                  b"meter", b"mid", b"tbt", b"menu")):
            t = s.decode("latin1")
            if t not in seen and 3 < len(t) < 60:
                seen.add(t)
                va = qe.off_to_vaddr(off)
                print("  %#x  %s" % (va if va is not None else -1, t))
    if not seen:
        print("  [GAP] no switch/nav/page literal strings in this ELF")

    print("\nCANID log format and neighbour string:")
    for va in (CANID_FMT_VADDR, CANID_FMT_VADDR + 0x11):
        s = _str_at(qe, va)
        print("  %#x  %s" % (va, s.decode("latin1") if s else "?"))

    print("\ndecode site %#x..%#x (CAN id build + +0x80 opcode classify):"
          % DECODE_SITE)
    dump_disasm(qe, *DECODE_SITE)

    for lo, n in BRANCH_TARGETS:
        print("\nbranch target %#x (reached from the +0x80 test/compare):" % lo)
        dump_disasm(qe, lo, lo + n)


if __name__ == "__main__":
    main(sys.argv[1])
