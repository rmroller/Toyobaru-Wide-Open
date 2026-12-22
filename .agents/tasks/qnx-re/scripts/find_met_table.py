"""Locate MeterCore's MET dispatch table empirically.

The community offset 0x327760 is outside this binary (max vaddr ~0x22d578).
The real table is a contiguous run of 16-byte records
    {int32 data_id; int32 pad; void* handler}
in the RW segment whose handler field points into the text segment
(0x0..0x25c34). This binary's table lives at vaddr 0x227760 (one hex digit off
the community value), 110 entries, data_id 5..117, terminated by a record whose
data_id is out of range / handler is 0.
"""
import struct
import sys

from qnxelf import QnxElf

REC = 16
MIN_RUN = 80
MAX_ID = 200


def find_table(qe):
    """Return [(vaddr, data_id, handler), ...] for the longest valid run."""
    s = qe.rw
    base_off, base_va, sz = s["p_offset"], s["p_vaddr"], s["p_filesz"]
    tlo, thi = qe.text_range
    best = []
    i = 0
    while i + REC <= sz:
        run = []
        j = i
        while j + REC <= sz:
            did, _pad = struct.unpack_from("<ii", qe.data, base_off + j)
            handler, = struct.unpack_from("<Q", qe.data, base_off + j + 8)
            if 0 < did < MAX_ID and tlo < handler < thi:
                run.append((base_va + j, did, handler))
                j += REC
            else:
                break
        if len(run) > len(best):
            best = run
        i += 8
    return best if len(best) >= MIN_RUN else []


def main(path):
    qe = QnxElf(path)
    table = find_table(qe)
    if not table:
        print("no MET table run found")
        return
    start_va = table[0][0]
    ids = sorted(r[1] for r in table)
    print("MET table vaddr=%#x fileoff=%#x entries=%d id_range=%d..%d"
          % (start_va, qe.vaddr_to_off(start_va), len(table), ids[0], ids[-1]))
    print("first:", "%#x id=%d -> %#x" % table[0])
    print("last: ", "%#x id=%d -> %#x" % table[-1])


if __name__ == "__main__":
    main(sys.argv[1])
