"""Dump the full MET data_id -> handler map and disassemble high-value handlers.

Emits scripts/out/met_table.json: the 110 on-table ids (5..117) found at
vaddr 0x227760 plus the 4 off-table ids (1..4 = SEND_CSTM_UNIT / XMODE_SW /
ISS_SW / VDC_SW) for 114 entries total. For each high-value handler it records
the first string literal the handler loads (via RIP-relative lea), which names
the SEND_* command / struct the handler consumes.
"""
import json
import os
import re
import struct
import sys

from qnxelf import QnxElf
from find_met_table import find_table

OUT = os.path.join(os.path.dirname(__file__), "out", "met_table.json")

# Off-table ids: the name string table at ~0x1b270 lists them descending
# (VDC_SW=4, ISS_SW=3, XMODE_SW=2, CSTM_UNIT=1). Handlers are resolved below.
OFF_TABLE_NAMES = {1: "SEND_CSTM_UNIT", 2: "SEND_XMODE_SW",
                   3: "SEND_ISS_SW", 4: "SEND_VDC_SW"}

# data_ids worth a disassembly pass (nav/TBT, audio/volume, switch/display, and
# the formerly anonymous handlers called out in the plan).
HIGH_VALUE = [19, 20, 22, 41, 42, 43, 44, 45, 76, 99, 100, 115, 116]


_RIP = re.compile(r"\[rip ([+\-]) 0x([0-9a-f]+)\]")
_CALL = re.compile(r"^0x([0-9a-f]+)$")


def _lea_strings(qe, vaddr, max_bytes, calls):
    """Collect lea-loaded strings in one function body; record call targets."""
    out = []
    for insn in qe.disasm(vaddr, max_bytes):
        if insn.mnemonic == "ret":
            break
        if insn.mnemonic == "call":
            m = _CALL.match(insn.op_str)
            if m:
                calls.append(int(m.group(1), 16))
            continue
        if insn.mnemonic != "lea" or "rip" not in insn.op_str:
            continue
        m = _RIP.search(insn.op_str)
        if not m:
            continue
        disp = int(m.group(2), 16)
        tgt = insn.address + insn.size + (disp if m.group(1) == "+" else -disp)
        off = qe.vaddr_to_off(tgt)
        if off is None:
            continue
        end = qe.data.find(b"\0", off, off + 80)
        if end < 0:
            continue
        s = qe.data[off:end]
        if len(s) >= 3 and all(32 <= b < 127 for b in s):
            out.append(s.decode("latin1"))
    return out


def rip_string_refs(qe, vaddr, max_bytes=400):
    """String literals the handler loads, following one level of local calls.

    Thin dispatch handlers reference their SEND_* name inside a callee, so we
    descend one level into text-local call targets to surface it.
    """
    calls = []
    out = list(_lea_strings(qe, vaddr, max_bytes, calls))
    for c in dict.fromkeys(calls):
        if qe.in_text(c):
            out += _lea_strings(qe, c, max_bytes, [])
    # de-dupe, keep SEND_/intena/mml style names first
    seen, uniq = set(), []
    for s in out:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def find_off_table_handlers(qe):
    """Best-effort: locate handlers for off-table ids 1..4 by the SEND_* string.

    These ids are not in the contiguous table; their handlers reference the
    SEND_<name> string directly. We scan text for a lea of each name and walk
    back to the enclosing function start is non-trivial statically, so we only
    report the string vaddr as evidence and leave the handler vaddr as a GAP.
    """
    res = {}
    for did, name in OFF_TABLE_NAMES.items():
        off = qe.data.find(name.encode() + b"\0")
        va = qe.off_to_vaddr(off) if off >= 0 else None
        res[did] = {"name": name, "string_vaddr": va}
    return res


def main(path):
    qe = QnxElf(path)
    table = find_table(qe)
    if not table:
        raise SystemExit("MET table not found")

    entries = []
    for va, did, handler in table:
        entries.append({"data_id": did, "handler_vaddr": handler,
                        "table_vaddr": va, "off_table": False})

    off = find_off_table_handlers(qe)
    for did in sorted(off):
        entries.append({"data_id": did, "handler_vaddr": None,
                        "name": off[did]["name"],
                        "name_string_vaddr": off[did]["string_vaddr"],
                        "off_table": True,
                        "note": "off-table id; handler not in contiguous table [GAP]"})

    by_id = {e["data_id"]: e for e in entries}
    handlers = {}
    for did in HIGH_VALUE:
        e = by_id.get(did)
        if not e or e.get("handler_vaddr") is None:
            continue
        handlers[did] = {"handler_vaddr": e["handler_vaddr"],
                         "string_refs": rip_string_refs(qe, e["handler_vaddr"])}

    result = {
        "binary": os.path.basename(path),
        "table_vaddr": table[0][0],
        "table_fileoff": qe.vaddr_to_off(table[0][0]),
        "record_size": 16,
        "record_layout": "{int32 data_id; int32 pad; void* handler}",
        "on_table_count": len(table),
        "off_table_count": len(off),
        "total": len(entries),
        "entries": entries,
        "high_value_handlers": handlers,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        json.dump(result, fh, indent=2)
    print("wrote %s: %d entries (%d on-table + %d off-table)"
          % (OUT, len(entries), len(table), len(off)))
    print("table vaddr=%#x fileoff=%#x" % (table[0][0], qe.vaddr_to_off(table[0][0])))
    for did in HIGH_VALUE:
        if did in handlers:
            print("  id %-4d -> %#x  refs=%s"
                  % (did, handlers[did]["handler_vaddr"],
                     handlers[did]["string_refs"][:4]))


if __name__ == "__main__":
    main(sys.argv[1])
