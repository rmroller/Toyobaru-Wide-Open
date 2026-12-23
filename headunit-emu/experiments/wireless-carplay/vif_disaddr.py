"""Disassemble the function containing a .text offset, with reloc annotations — read-only."""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vif_disasm

ko = vif_disasm.make_ko()
addr = int(sys.argv[1], 0)
import bisect

i = bisect.bisect_right(ko.starts, addr) - 1
name = ko.funcs[ko.starts[i]]
ko.dis(name)
