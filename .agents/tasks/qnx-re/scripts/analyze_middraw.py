"""MIDDraw page dispatch, PPS field table and nav-image consumption, tied back
to the MeterCore MET ids that write each PPS field.

MIDDraw is 47 MB (mostly embedded textures), so only the byte ranges needed
are read: relocations, the code range DT_INIT..DT_FINI, and individual rows.
MeterCore is read from the same directory as MIDDraw.

Usage: analyze_middraw.py <MIDDraw> [out.json]
"""
import bisect
import collections
import json
import os
import re
import struct
import sys

from capstone import CS_ARCH_X86, CS_MODE_64, Cs
from elftools.elf.elffile import ELFFile

from qnxelf import QnxElf

SCENES = "AUDIO BASIC DMS EYESIGHT IND INFORM OPENING SET TBT1 TOP WARNING DIAG OPENING1".split()
PPS_ROW = 0x28  # {char* name; int type; char* def/getter; int* int_dst; char* str_dst}
IRQ_ROW = 104  # MIDDraw interrupt table: {int id; int scene; fn* draw; ...}
# MIDDraw function entry points named by the prior emu-cluster-1to1 static RE; each is re-checked below.
PAGE_SELECT, BASE_PAGES, IRQ_LOOKUP = 0x1584f4, 0x156561, 0x156b62
SCENE_LOAD, SCENE_INIT, TEX_LOAD = 0x163d12, (0x163b40, 0x163ba0), 0x164809
METERCOM_REPORT = 0x161b26
TBT_STOCK, TBT_AACP = 0x15eddf, 0x15f4f4
# MeterCore entry points: MET name chain, base_type selector, interrupt arbiter.
MC_NAME_CHAIN, MC_BASE_SELECT, MC_IRQ_ARBITER = 0x11096, 0xcf0d, 0xad6b
CODE = (0x154498, 0x23e02d)  # DT_INIT .. DT_FINI
CHUNK = 1 << 22
DISP = re.compile(r"\[r\w+ \+ (0x[0-9a-f]+)\]")
RIP = re.compile(r"\[rip ([+-]) (0x[0-9a-f]+)\]")
IMM = re.compile(r", (0x[0-9a-f]+|\d+)$")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{1,40}")


def rip_target(i):
    m = RIP.search(i.op_str)
    return i.address + i.size + (1 if m[1] == "+" else -1) * int(m[2], 16) if m else None


def fn_body(qe, va, limit=0x4000):
    out = []
    for i in qe.disasm(va, limit):
        out.append(i)
        if i.mnemonic == "ret":
            break
    return out


def relative_relocs(qe):
    dyn = {t.entry.d_tag: t.entry.d_val
           for t in next(s for s in qe.elf.iter_segments() if s["p_type"] == "PT_DYNAMIC").iter_tags()}
    raw = qe.read_va(dyn["DT_RELA"], dyn["DT_RELASZ"])
    return {o: a for o, info, a in struct.iter_unpack("<QQq", raw) if info & 0xffffffff == 8}


def cstr(qe, va):
    return (qe.read_va(va, 96) or b"").split(b"\0")[0].decode("latin1")


def switch_map(body):
    """`cmp eax, K; je T` where T starts with `mov byte ptr [slot], V` -> {slot: {K: V}}."""
    at = {i.address: i for i in body}
    out = collections.defaultdict(dict)
    for i, j in zip(body, body[1:]):
        if i.mnemonic == "cmp" and i.op_str.startswith("eax, ") and j.mnemonic == "je":
            t = at.get(int(j.op_str, 16))
            if t is not None and t.mnemonic == "mov" and t.op_str.startswith("byte ptr") and IMM.search(t.op_str):
                out[t.op_str.split(",")[0]][int(i.op_str[5:], 0)] = int(IMM.search(t.op_str)[1], 0)
    return out


class ChunkedElf(QnxElf):
    """QnxElf that seeks per read instead of slurping the 47 MB file."""

    def __init__(self, path):
        self.path, self.data, self.fh = path, b"", open(path, "rb")
        self.elf = ELFFile(self.fh)
        self.loads = [s for s in self.elf.iter_segments() if s["p_type"] == "PT_LOAD"]
        self.text = next(s for s in self.loads if s["p_flags"] & 0x1)
        self.rw = next(s for s in self.loads if s["p_flags"] & 0x2)
        self._cs = Cs(CS_ARCH_X86, CS_MODE_64)

    def read_va(self, vaddr, n):
        off = self.vaddr_to_off(vaddr)
        if off is None:
            return None
        self.fh.seek(off)
        return self.fh.read(n)

    def disasm(self, vaddr, n):
        return list(self._cs.disasm(self.read_va(vaddr, n), vaddr))

    def count_bytes(self, needle):
        hits, prev = 0, b""
        self.fh.seek(0)
        while chunk := self.fh.read(CHUNK):
            buf = prev + chunk
            hits += buf.count(needle) - prev.count(needle)
            prev = buf[-len(needle) + 1:]
        return hits


# ---------------------------------------------------------------- MIDDraw

def pps_table(qe, rel):
    anchor = next(o for o, a in rel.items() if qe.in_text(a) and qe.read_va(a, 10) == b"base_type\0")

    def row(s):
        name = rel.get(s)
        if name is None or not qe.in_text(name):
            return None
        typ, = struct.unpack("<i", qe.read_va(s + 8, 4))
        return {"name": cstr(qe, name), "type": typ, "int_dst": rel.get(s + 0x18, 0), "str_dst": rel.get(s + 0x20, 0)}

    lo = anchor
    while row(lo - PPS_ROW):
        lo -= PPS_ROW
    rows, s = [], lo
    while (r := row(s)):
        rows.append(r)
        s += PPS_ROW
    return lo, rows


def lea_tables(qe, fn):
    return [t for i in fn_body(qe, fn) if i.mnemonic == "lea" and (t := rip_target(i)) and not qe.in_text(t)]


def analyze_middraw(path):
    qe = ChunkedElf(path)
    rel = relative_relocs(qe)
    print("== MIDDraw %s" % path)
    print("segments:", ", ".join("vaddr=%#x filesz=%#x memsz=%#x" % (s["p_vaddr"], s["p_filesz"], s["p_memsz"]) for s in qe.loads))
    print("R_X86_64_RELATIVE relocs:", len(rel))

    lo, rows = pps_table(qe, rel)
    by = {r["name"]: r for r in rows}
    irq_body = fn_body(qe, PAGE_SELECT)
    irq_disp = collections.Counter(int(m[1], 16) for i in irq_body if (m := DISP.search(i.op_str)) and i.mnemonic == "mov")
    state = by["interrupt_id"]["int_dst"] - 0xa70
    print("\n[PPS] /pps/pps_meter field table: %d rows at %#x, types %s (0=int, 1=string)"
          % (len(rows), lo, dict(collections.Counter(r["type"] for r in rows))))
    print("[PPS] state struct base %#x: interrupt_id dst - 0xa70; page selector %#x reads ctx+0xa70 %dx"
          % (state, PAGE_SELECT, irq_disp[0xa70]))
    disp_name = {}
    for r in rows:
        for d in (r["int_dst"], r["str_dst"]):
            if d and 0 <= d - state < 0x4000:
                disp_name[d - state] = r["name"]
    key = ["base_type", "interrupt_id", "display_num", "met_ign", "powermode_type", "screen_status", "navi_condition",
           "navi_guide_state", "navi_guide_icon", "navi_guide_type", "navi_update_flag", "navi_dist_unit",
           "navi_imagepath", "aa_navi_guide_status", "cp_navi_guide_status", "audiosource", "volume_value"]
    for k in key:
        r = by[k]
        print("  %-22s %s ctx+%#x" % (k, "str" if r["type"] else "int", (r["int_dst"] or r["str_dst"]) - state))

    base_tab = lea_tables(qe, BASE_PAGES)[0]
    base_pages = []
    for n in range(3):
        bt, scene = struct.unpack("<ii", qe.read_va(base_tab + n * 32, 8))
        base_pages.append({"base_type": bt, "scene": SCENES[scene], "draw": hex(rel.get(base_tab + n * 32 + 8, 0))})
    print("\n[base_type] table %#x (3 x 32-byte rows, walked by %#x):" % (base_tab, BASE_PAGES))
    for p in base_pages:
        print("  base_type %(base_type)d -> scene %(scene)s draw %(draw)s" % p)

    irq_tab = lea_tables(qe, IRQ_LOOKUP)[0]
    interrupts = []
    for n in range(16):
        va = irq_tab + n * IRQ_ROW
        iid, scene = struct.unpack("<ii", qe.read_va(va, 8))
        interrupts.append({"interrupt_id": iid, "scene": SCENES[scene], "draw": hex(rel.get(va + 8, 0)), "row": hex(va)})
        if iid == -1:
            break
    print("\n[interrupt_id] table %#x (%d-byte rows, looked up by %#x):" % (irq_tab, IRQ_ROW, IRQ_LOOKUP))
    for r in interrupts:
        print("  id %(interrupt_id)4d -> scene %(scene)s draw %(draw)s (row %(row)s)" % r)

    init = qe.disasm(SCENE_INIT[0], SCENE_INIT[1] - SCENE_INIT[0])
    loads = [int(IMM.search(p.op_str)[1], 0) for p, i in zip(init, init[1:])
             if i.mnemonic == "call" and i.op_str == hex(SCENE_LOAD) and p.op_str.startswith("edi,")]
    print("\n[scenes] init loads via %#x: %s" % (SCENE_LOAD, [SCENES[s] for s in loads]))

    rep = fn_body(qe, METERCOM_REPORT)
    dcmd = next((int(IMM.search(i.op_str)[1], 0) for i in rep if i.mnemonic == "mov" and i.op_str.startswith("esi, 0xc008")), None)
    slots = switch_map(rep)
    report = {slot: {str(k): v for k, v in m.items()} for slot, m in slots.items()}
    print("\n[MeterCom] %#x: devctl(%#x, 0xf0-byte buffer) reports the drawn page to the meter ECU:" % (METERCOM_REPORT, dcmd))
    for slot, m in slots.items():
        print("  %s <- %s" % (slot, {k: v for k, v in sorted(m.items())}))

    tbt = {}
    for fn in (TBT_STOCK, TBT_AACP):
        body = fn_body(qe, fn)
        reads = []
        for n, i in enumerate(body):
            m = DISP.search(i.op_str)
            if m and i.mnemonic in ("mov", "cmp") and int(m[1], 16) in disp_name:
                cmp = next((int(IMM.search(j.op_str)[1], 0) for j in body[n:n + 3]
                            if j.mnemonic == "cmp" and IMM.search(j.op_str)), None)
                reads.append((hex(i.address), disp_name[int(m[1], 16)], cmp))
        tex = [int(IMM.search(p.op_str)[1], 0) for n, i in enumerate(body)
               if i.mnemonic == "call" and i.op_str == hex(TEX_LOAD)
               for p in body[max(0, n - 3):n] if p.mnemonic == "mov" and p.op_str.startswith("esi,")]
        tbt[hex(fn)] = {"reads": reads, "texture_ids": tex}
        print("\n[TBT1] %#x field reads (addr, field, next cmp):" % fn)
        seen = set()
        for a, f, c in reads:
            if (f, c) not in seen:
                seen.add((f, c))
                print("  %s %-38s %s" % (a, f, "" if c is None else "cmp %d" % c))
        print("  texture loads %#x(scene, texid, path): texid %s" % (TEX_LOAD, tex))

    path_disp = by["navi_imagepath"]["str_dst"] - state
    ins = [(i.address, i.mnemonic, i.op_str) for i in qe.disasm(CODE[0], CODE[1] - CODE[0])]
    # MIDDraw keeps frame pointers, so `push rbp; mov rbp, rsp` marks function starts.
    starts = [a for (a, m, o), nxt in zip(ins, ins[1:]) if (m, o) == ("push", "rbp") and nxt[1:] == ("mov", "rbp, rsp")]
    readers = sorted({hex(starts[bisect.bisect_right(starts, a) - 1]) for a, m, o in ins
                      if "+ %#x]" % path_disp in o and a >= starts[0]})
    navi_image_hits = qe.count_bytes(b"naviImage")
    print("\n[naviImage] MIDDraw contains 'naviImage' %d times (chunked scan); navi_imagepath = ctx+%#x "
          "is read inside functions starting at %s" % (navi_image_hits, path_disp, readers))
    return {"pps_rows": len(rows), "state": hex(state), "base_pages": base_pages, "interrupts": interrupts,
            "scene_loads": [SCENES[s] for s in loads], "metercom_report": {"dcmd": hex(dcmd or 0), "slots": report},
            "tbt": tbt, "navi_imagepath_ctx": hex(path_disp), "naviImage_string_hits": navi_image_hits}


# ---------------------------------------------------------------- MeterCore

def metercore_map(path):
    qe = QnxElf(path)
    rel = relative_relocs(qe)

    def is_name(a):
        return qe.in_text(a) and NAME.fullmatch(cstr(qe, a))

    # One 517-row run of {name; type; accessor-or-global; ...} rows covers the PPS encoder and uart_recv names.
    slot = next(o for o, a in rel.items() if qe.in_text(a) and cstr(qe, a) == "navi_imagepath")
    while rel.get(slot - PPS_ROW) and is_name(rel[slot - PPS_ROW]):
        slot -= PPS_ROW
    field_of, getter_of, nrows, lo = collections.defaultdict(set), collections.defaultdict(set), 0, slot
    while rel.get(slot) and is_name(rel[slot]):
        name, acc = cstr(qe, rel[slot]), rel.get(slot + 0x10, 0)
        if acc and qe.in_text(acc):
            getter_of[acc].add(name)
            acc = next((t for i in qe.disasm(acc, 40) if (t := rip_target(i)) and not qe.in_text(t)), 0)
        if acc:
            field_of[acc].add(name)
        slot, nrows = slot + PPS_ROW, nrows + 1
    names_at = {g: "/".join(sorted(n)) for g, n in field_of.items()}

    chain = fn_body(qe, MC_NAME_CHAIN)
    met_name = {}
    for i, j in zip(chain, chain[1:]):
        if i.mnemonic == "cmp" and i.op_str.startswith("eax, ") and j.mnemonic == "je":
            t = next((t for k in qe.disasm(int(j.op_str, 16), 40) if (t := rip_target(k)) and qe.in_text(t)), None)
            if t:
                met_name[int(i.op_str[5:], 0)] = cstr(qe, t)

    def writes(fn, depth, seen):
        """Globals stored to (or lea'd as a copy destination) by fn and its callees."""
        if fn in seen:
            return set()
        seen.add(fn)
        out = set()
        for i in fn_body(qe, fn, 0x1000):
            t = rip_target(i)
            if t and not qe.in_text(t) and ("[rip" in i.op_str.split(",")[0] or i.mnemonic == "lea"):
                out.add(t)
            if i.mnemonic == "call" and i.op_str.startswith("0x") and depth:
                out |= writes(int(i.op_str, 16), depth - 1, seen)
        return out

    def reads(fn):
        body = fn_body(qe, fn, 0x80)
        callees = [int(i.op_str, 16) for i in body if i.mnemonic == "call" and i.op_str.startswith("0x")]
        return {t for f in [fn] + callees for i in fn_body(qe, f, 0x80) if (t := rip_target(i)) and not qe.in_text(t)}

    from find_met_table import find_table
    met, wrote = {}, {}
    for _, data_id, handler in find_table(qe):
        wrote[data_id] = writes(handler, 2, set())
        fields = sorted({n for g in writes(handler, 1, set()) for n in field_of.get(g, ())})
        met[data_id] = {"name": met_name.get(data_id), "handler": hex(handler), "pps_fields": fields}
    writers = collections.Counter(g for w in wrote.values() for g in w)

    sel = fn_body(qe, MC_BASE_SELECT)
    base_struct = next(t for i in sel if i.mnemonic == "lea" and (t := rip_target(i)))
    keys = [int(m[1], 16) for i in sel if i.mnemonic == "movzx" and (m := DISP.search(i.op_str))][:2]
    tab = next(t for i in fn_body(qe, 0xcdb8) if i.mnemonic == "lea" and (t := rip_target(i)))
    base_rows = []
    for n in range(5):
        k1, k2, bt = struct.unpack("<iii", qe.read_va(tab + n * 24, 12))
        base_rows.append({"mml_transition_disp": k1, "recv_byte_0x187": "any" if k2 == 0x100 else k2,
                          "base_type": bt, "on_enter": hex(rel.get(tab + n * 24 + 0x10, 0))})

    arb = fn_body(qe, MC_IRQ_ARBITER)
    irq_tab = next(t for i in arb if i.mnemonic == "lea" and (t := rip_target(i))) - 8
    irq_rows = []
    for n in range(4):
        va = irq_tab + n * 64
        iid, hold_ms = struct.unpack("<ii", qe.read_va(va, 8))
        gates = []
        for d in (8, 0x10):
            g = rel.get(va + d, 0)
            # A gate is either a PPS getter itself or an AND of getters it calls.
            called = [int(i.op_str, 16) for i in fn_body(qe, g, 0x80) if i.mnemonic == "call" and i.op_str.startswith("0x")]
            named = ["/".join(sorted(getter_of[f])) for f in [g] + called if f in getter_of]
            gates.append({"fn": hex(g), "getters": named or [hex(f) for f in called]})
        # Shared dirty-flag words are written by most handlers; only state with few writers identifies the MET id.
        state = {t for t in reads(rel.get(va + 8, 0)) if 0 < writers[t] <= 4}
        gates[0]["met_ids"] = sorted(i for i, w in wrote.items() if w & state)
        irq_rows.append({"interrupt_id": iid, "auto_clear_ms": hold_ms, "request": gates[0], "enable": gates[1]})
    return {"encoder_rows": nrows, "encoder_lo": hex(lo), "met": met,
            "base_select": {"struct": hex(base_struct), "keys": [(hex(k), names_at.get(base_struct + k, "(unnamed)")) for k in keys],
                            "table": hex(tab), "rows": base_rows},
            "interrupt_arbiter": {"table": hex(irq_tab), "rows": irq_rows}}


def print_metercore(mc):
    print("\n== MeterCore: %d named PPS/uart_recv rows from %s; MET name chain %#x names %d ids"
          % (mc["encoder_rows"], mc["encoder_lo"], MC_NAME_CHAIN, sum(1 for v in mc["met"].values() if v["name"])))
    print("[MET -> PPS] handler writes (depth 1), nav/TBT/audio/volume/phone subset:")
    for i, v in sorted(mc["met"].items()):
        if v["name"] and re.search(r"NAVI|GUIDANCE|ROAD|DISTANCE|VEHICLE_POSITION|TBT|VOLUME|MODEMEDIATOR|TELEPHONE|VR_|BTAUDIO_TRACK|FM_|AM_", v["name"]):
            print("  %3d %-36s %s %s" % (i, v["name"], v["handler"], v["pps_fields"]))
    bs = mc["base_select"]
    print("\n[base_type source] %#x: base_type chosen from uart_recv struct %s bytes %s via table %s:"
          % (MC_BASE_SELECT, bs["struct"], bs["keys"], bs["table"]))
    for r in bs["rows"]:
        print("  mml_transition_disp=%(mml_transition_disp)d byte0x187=%(recv_byte_0x187)s -> base_type %(base_type)d on_enter=%(on_enter)s" % r)
    ia = mc["interrupt_arbiter"]
    print("\n[interrupt_id source] %#x: priority-ordered arbiter table %s:" % (MC_IRQ_ARBITER, ia["table"]))
    for r in ia["rows"]:
        print("  id %d request %s %s set by MET %s; enable %s %s; auto_clear_ms=%d" % (
            r["interrupt_id"], r["request"]["fn"], r["request"]["getters"], r["request"]["met_ids"],
            r["enable"]["fn"], r["enable"]["getters"], r["auto_clear_ms"]))


def main(path, out=None):
    md = analyze_middraw(path)
    mc = metercore_map(os.path.join(os.path.dirname(path), "MeterCore"))
    print_metercore(mc)
    if out:
        with open(out, "w") as fh:
            json.dump({"middraw": md, "metercore": mc}, fh, indent=1)
        print("\nwrote", out)


if __name__ == "__main__":
    main(*sys.argv[1:3])
