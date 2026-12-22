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


def strings(data, minlen=4):
    for m in re.finditer(rb"[ -~]{%d,}" % minlen, data):
        yield m.start(), m.group()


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


if __name__ == "__main__":
    main(sys.argv[1])
