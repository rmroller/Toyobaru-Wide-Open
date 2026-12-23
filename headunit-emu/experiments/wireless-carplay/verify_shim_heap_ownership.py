"""Unicorn bench for the corrected gr86_wiap_shim_functional.c active-call path (no hardware).

Loads the built shim .so and the real libwcm.so into one emulated address space, runs the shim's own
active_call_thread / gr86_wiap_post_registration machine code, then drives the real libwcm chain with the
record pointer the shim produced:
  ReqExtSend(0x11d) -> CM dispatch (frees the message only) -> EirExtract -> sds_register_req
  -> sds_fn_register_service (node + stored record pointer) -> SDS confirm -> EIR rebuild (HCI 0x0c52)
  -> confirm delivered to the shim's phandle -> sds_fn_unregister_service (frees record, then node).
Every CsrPmemAlloc/Free is tracked: double free, free of an unknown pointer and any read of freed memory fail the run.
A control run feeds the old defect (record in a dead thread stack, phandle 0x5701) and must be flagged.
Stubbed: libc calls the shim makes, fsm_16bit_run (SDS->CM confirm plumbing, driven by hand), the exception logger.
usage: verify_shim_heap_ownership.py [--shim PATH] [--build]
"""
import argparse
import io
import re
import struct
import subprocess
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ
from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_R9, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDI,
                               UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP)

from verify_csr_eir_trigger import CM_QID, DM_QID, HEAP_BASE, PAGE, Harness

ROOT = Path(__file__).resolve().parents[3]
SRC = Path(__file__).with_name("gr86_wiap_shim_functional.c")
DEFAULT_SHIM = ROOT / "local-files/local-data/build-fix-shim/gr86_wiap_shim_functional.so"
ZIG = ROOT / "local-files/local-data/tools/cross/ziglang/zig.exe"
SHIM_BASE, STUBS, DEAD_STACK = 0x50000000, 0x51000000, 0x42000000
LIBWCM_BASE = 0x3016800000
SD_QID, SETTLE_MS, OLD_PHANDLE = 0x0043, 5000, 0x5701
CM_QID_CELL, SD_QID_CELL = 0x3017041200, 0x3017041c18
REGISTER_ROUTINE = 0x3016b9e9d0  # allocs the 0x1a-byte SDS list node and stores the record pointer at node+0x12
FREED_FILL = 0xDD


class Tracked(Harness):
    """Harness whose allocator tracks live/freed blocks and flags memory-safety violations."""

    def __init__(self):
        self.live, self.freed, self.errors, self.frees = {}, {}, [], []
        self.alloc_null = False
        self.log, self.sleeps, self.events, self.exceptions = [], [], [], 0
        self.on_sleep = lambda n: None
        self.sds_send_args = []
        super().__init__()
        self.cpu.mem_map(DEAD_STACK, PAGE)
        self.cpu.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=HEAP_BASE, end=HEAP_BASE + 0x100000 - 1)
        self.cpu.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=DEAD_STACK, end=DEAD_STACK + PAGE - 1)

    def alloc(self, n):
        a = super().alloc(n)
        self.live[a] = n
        return a

    def release(self, ptr, who="CsrPmemFree"):
        if not ptr:
            return
        if ptr in self.live:
            n = self.live.pop(ptr)
            self.freed[ptr] = n
            self.cpu.mem_write(ptr, bytes([FREED_FILL]) * n)
            self.frees.append((ptr, n, who))
        elif ptr in self.freed:
            self.errors.append(f"double free {ptr:#x}")
        else:
            self.errors.append(f"free of unknown pointer {ptr:#x}")

    def mark_dead(self, base, size):
        self.cpu.mem_write(base, bytes([FREED_FILL]) * size)
        self.freed[base] = size

    def _on_read(self, uc, access, address, size, value, data):
        for base, n in self.freed.items():
            if base <= address < base + n:
                self.errors.append(f"read of freed memory {address:#x} (+{size}) rip={uc.reg_read(UC_X86_REG_RIP):#x}")
                return

    def _plt_hook(self, name):
        base_hook = super()._plt_hook(name)

        def ret(uc, value=0):
            r = struct.unpack("<Q", uc.mem_read(uc.reg_read(UC_X86_REG_RSP), 8))[0]
            uc.reg_write(UC_X86_REG_RSP, uc.reg_read(UC_X86_REG_RSP) + 8)
            uc.reg_write(UC_X86_REG_RAX, value & (2 ** 64 - 1))
            uc.reg_write(UC_X86_REG_RIP, r)

        def hook(uc, address, size, data):
            a0, a1, a2 = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
            if name == "CsrPmemAlloc":
                return ret(uc, self.alloc(a0))
            if name == "CsrPmemFree":
                self.release(a0)
                return ret(uc)
            if name == "sds_register_req":
                self.trace.append(name)
                return uc.reg_write(UC_X86_REG_RIP, self.byname[name])
            if name == "fsm_16bit_run":
                self.events.append(a2 & 0xffff)
                return ret(uc, 1)
            if name == "CsrStateEventExceptionWithInfo":
                self.exceptions += 1
                return ret(uc)
            if name == "CsrBtCmPutMessage":
                msg = a1
                self.appput = getattr(self, "appput", []) + [(a0 & 0xffff, struct.unpack("<H", bytes(uc.mem_read(msg, 2)))[0], msg)]
                return ret(uc)
            return base_hook(uc, address, size, data)
        return hook

    def u64(self, a):
        return struct.unpack("<Q", self.rd(a, 8))[0]

    def cstr(self, a):
        out = b""
        while self.rd(a + len(out), 1) != b"\0":
            out += self.rd(a + len(out), 1)
        return out.decode()


class ShimImage:
    """The built shim .so mapped at SHIM_BASE with libc imports redirected to Python stubs."""

    def __init__(self, h, path):
        self.h = h
        elf = ELFFile(io.BytesIO(Path(path).read_bytes()))
        syms = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols() if s.name}
        self.sym = {k: SHIM_BASE + v for k, v in syms.items()}
        spans = sorted(((s.header.p_vaddr & ~(PAGE - 1), (s.header.p_vaddr + s.header.p_memsz + PAGE - 1) & ~(PAGE - 1))
                        for s in elf.iter_segments() if s.header.p_type == "PT_LOAD"))
        merged = []
        for lo, hi in spans:
            if merged and lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
            else:
                merged.append((lo, hi))
        for lo, hi in merged:
            h.cpu.mem_map(SHIM_BASE + lo, hi - lo)
        for s in elf.iter_segments():
            if s.header.p_type == "PT_LOAD":
                h.cpu.mem_write(SHIM_BASE + s.header.p_vaddr, s.data())
        h.cpu.mem_map(STUBS, PAGE)
        dynsym = elf.get_section_by_name(".dynsym")
        self.stub_names = {}
        for r in elf.get_section_by_name(".rela.dyn").iter_relocations():
            if r["r_info_type"] == 8:
                h.cpu.mem_write(SHIM_BASE + r["r_offset"], struct.pack("<Q", SHIM_BASE + r["r_addend"]))
        for i, r in enumerate(elf.get_section_by_name(".rela.plt").iter_relocations()):
            self._stub(i, dynsym.get_symbol(r["r_info_sym"]).name, SHIM_BASE + r["r_offset"])
        self.sds_send_stub = self._stub(0x20, "real_sds_send", self.sym["real_sds_send"])
        self.pmem_alloc_stub = self._stub(0x21, "real_pmem_alloc", self.sym["real_pmem_alloc"])
        h.cpu.mem_write(self.sym["libwcm_base"], struct.pack("<Q", LIBWCM_BASE))
        h.cpu.hook_add(UC_HOOK_CODE, self._log_hook, begin=self.sym["shim_log"], end=self.sym["shim_log"])

    def _stub(self, i, name, slot):
        addr = STUBS + 0x10 * i
        self.h.cpu.mem_write(slot, struct.pack("<Q", addr))
        self.h.cpu.hook_add(UC_HOOK_CODE, self._stub_hook(name), begin=addr, end=addr)
        return addr

    def _ret(self, uc, value=0):
        r = struct.unpack("<Q", uc.mem_read(uc.reg_read(UC_X86_REG_RSP), 8))[0]
        uc.reg_write(UC_X86_REG_RSP, uc.reg_read(UC_X86_REG_RSP) + 8)
        uc.reg_write(UC_X86_REG_RAX, value & (2 ** 64 - 1))
        uc.reg_write(UC_X86_REG_RIP, r)

    def _log_hook(self, uc, address, size, data):
        self.h.log.append(self.h.cstr(uc.reg_read(UC_X86_REG_RDI)))
        self._ret(uc)

    def _stub_hook(self, name):
        h = self.h

        def hook(uc, address, size, data):
            regs = [uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX,
                                             UC_X86_REG_R8, UC_X86_REG_R9)]
            if name == "real_pmem_alloc":
                return self._ret(uc, 0 if h.alloc_null else h.alloc(regs[0]))
            if name == "real_sds_send":
                h.sds_send_args.append((regs[0] & 0xffff, regs[1], regs[2] & 0xffff, regs[3] & 0xffffffff))
                h.events.append(("sds_send", len(h.sleeps)))
                return self._ret(uc)
            if name == "nanosleep":
                sec, nsec = struct.unpack("<qq", h.rd(regs[0], 16))
                h.sleeps.append(sec * 1000 + nsec // 1000000)
                h.on_sleep(len(h.sleeps))
                return self._ret(uc)
            if name == "snprintf":
                fmt = h.cstr(regs[2])
                rsp = uc.reg_read(UC_X86_REG_RSP)
                varargs = regs[3:] + [struct.unpack("<Q", h.rd(rsp + 8 + 8 * i, 8))[0] for i in range(4)]
                args, it = [], iter(varargs)
                for spec in re.findall(r"%[-0-9.]*[a-z]", fmt):
                    v = next(it)
                    args.append(h.cstr(v) if spec.endswith("s") else v & 0xffffffff)
                text = (fmt.replace("%u", "%d") % tuple(args)).encode()[:regs[1] - 1] + b"\0"
                uc.mem_write(regs[0], text)
                return self._ret(uc, len(text) - 1)
            raise AssertionError("unexpected shim import " + name)
        return hook


def sds_state(h):
    return {"list": h.ptr_cell(0x3016b9f85c, 7, 0x4a2415), "counter": h.ptr_cell(0x3016b9ea23, 7, 0x4a2fa6)}


def setup_cm(h, name=b"GR86\0"):
    f = h.byname
    h.cpu.mem_write(h.ptr_cell(0x3016b44eaf, 7, 0x4fc34a), struct.pack("<H", CM_QID))
    h.cpu.mem_write(h.ptr_cell(0x3016b6b22c, 7, 0x4d5635), struct.pack("<H", DM_QID))
    h.cpu.mem_write(h.u64(SD_QID_CELL), struct.pack("<H", SD_QID))
    cm = h.alloc(0x1000)
    h.cpu.mem_write(cm, bytes(0x1000))
    h.call(f["CsrBtCmEirInitData"], rdi=cm)
    eir = h.u64(cm + 0x118)
    assert eir, "CsrBtCmEirInitData must allocate the EIR store"
    h.cpu.mem_write(eir + 0x28, struct.pack("<Q", h.put(name)))
    h.call(f["CsrBtCmEirUpdateName"], rdi=cm)
    st = sds_state(h)
    h.cpu.mem_write(st["counter"] + 0x14, struct.pack("<I", 0x10000))
    h.call(REGISTER_ROUTINE, rdi=0x40, rsi=h.alloc(0x40))  # the SDP server's own record, list head
    h.sched.clear()
    return cm, eir, st


def dispatch_cm(h, cm, msg):
    """CsrBtCmHandler event 0x104: ProfileProvider(cm) then CsrPmemFree(message)."""
    h.cpu.mem_write(cm, struct.pack("<Q", msg))
    h.call(h.byname["CsrBtCmProfileProvider"], rdi=cm)
    h.release(msg)


def node_of(h, st, handle):
    n = h.u64(st["list"] + 8)
    while n:
        if h.call(h.byname["store_service_record_handle"], rdi=n + 0xe) == handle:
            return n
        n = h.u64(n)
    return 0


def run_chain(h, cm, eir, st, record, length, phandle, uuid, results, strict=True):
    f = h.byname
    base_puts = len(h.sched)
    h.call(f["CsrBtCmSdsRegisterReqExtSend"], rdi=phandle, rsi=record, rdx=length, rcx=0)
    cm_put = [(q, e, m) for q, e, m in h.sched[base_puts:] if e == 0x104]
    results.append(("ReqExtSend queues 0x11d to the live CM qid", len(cm_put) == 1 and cm_put[0][0] == CM_QID))
    h.sched.clear()
    dispatch_cm(h, cm, cm_put[0][2])
    sds_put = [m for q, e, m in h.sched if e == 7]
    results.append(("CM dispatch -> sds_register_req queued 0x800 msg", len(sds_put) == 1))
    if not strict:
        return None
    sds_msg = sds_put[0]
    results.append(("SDS message carries the shim's record pointer and length",
                    h.u64(sds_msg + 8) == record and struct.unpack("<H", h.rd(sds_msg + 6, 2))[0] == length))
    h.sched.clear()
    h.call(f["sds_fn_register_service"], rdi=0, rsi=sds_msg)
    h.release(sds_msg)
    counter = struct.unpack("<I", h.rd(st["counter"] + 0x14, 4))[0]
    handle = counter - 1
    node = node_of(h, st, handle)
    results.append(("SDS list node stores exactly the shim's record pointer (node+0x12)",
                    node != 0 and h.u64(node + 0x12) == record))
    results.append(("record still live after both async hops", record in h.live))

    cfm = h.alloc(0x20)
    h.cpu.mem_write(cfm + 8, struct.pack("<I", handle))
    h.cpu.mem_write(cfm + 0xc, struct.pack("<H", 0))
    h.cpu.mem_write(cm, struct.pack("<Q", cfm))
    h.appput = []
    h.call(f["CsrBtCmSdsRegisterCfmHandler"], rdi=cm)
    h.release(cfm)
    # appput[1] is the CM's own internal 0x247 self-message (CsrBtCmServiceManagerLocalQueueHandler), unrelated to the phandle
    results.append(("SDS confirm goes to the shim's phandle == live CM qid, not 0x5701",
                    h.appput[0][:2] == (phandle, 0x8107) and phandle == CM_QID != OLD_PHANDLE))
    um = [m for q, e, m in h.sched if e == 0x104]
    results.append(("EirAddServiceRecord posted the 0x3d EIR update", bool(um) and struct.unpack("<H", h.rd(um[0], 2))[0] == 0x3d))
    h.sched.clear()
    dispatch_cm(h, cm, um[0])
    hci = [m for q, e, m in h.sched if e == 4]
    assert hci, "no HCI write issued"
    m = hci[-1]
    opcode = struct.unpack("<H", h.rd(m, 2))[0]
    chunks = [h.u64(m + 8 + 8 * i) for i in range(8)]
    eirdata = b"".join(h.rd(c, 32) for c in chunks if c)
    results.append(("HCI 0x0c52 EIR write carries the accessory UUID", opcode == 0x0c52 and bytes.fromhex(uuid)[::-1] in eirdata))
    print("    EIR[240]:", eirdata.hex())

    exc_before = h.exceptions
    dispatch_cm(h, cm, h.appput[0][2])  # the confirm now sits in the CM's own queue
    results.append(("confirm landing in the CM queue is logged as unexpected and freed, no fault", h.exceptions == exc_before + 1))
    results.append(("record still live before unregister", record in h.live))

    h.frees.clear()
    unreg = h.alloc(0x10)
    h.cpu.mem_write(unreg + 4, struct.pack("<I", handle))
    h.call(f["sds_fn_unregister_service"], rdi=0, rsi=unreg)
    freed = [(p, w) for p, n, w in h.frees]
    results.append(("unregister frees the record pointer first, then the node, once each",
                    [p for p, _ in freed] == [record, node]))
    h.call(f["sds_fn_unregister_service"], rdi=0, rsi=unreg)
    results.append(("second unregister of the same handle frees nothing", len(h.frees) == 2))
    h.release(unreg)
    return handle


def fixed_run(shim_path):
    h = Tracked()
    shim = ShimImage(h, shim_path)
    results = []
    cm, eir, st = setup_cm(h)
    record_global = h.rd(shim.sym["wireless_iap_record"], 96)
    sd_cell, cm_cell = h.u64(SD_QID_CELL), h.u64(CM_QID_CELL)
    post = shim.sym["gr86_wiap_post_registration"]

    h.cpu.mem_write(cm_cell, struct.pack("<H", 0))
    results.append(("post_registration returns -1 while the CM qid is 0", h.call(post, rdi=3) & 0xffffffff == 0xffffffff and not h.sds_send_args))
    h.cpu.mem_write(cm_cell, struct.pack("<H", CM_QID))
    h.alloc_null = True
    results.append(("post_registration returns -1 when CsrPmemAlloc returns NULL", h.call(post, rdi=3) & 0xffffffff == 0xffffffff and not h.sds_send_args))
    h.alloc_null = False

    h.cpu.mem_write(sd_cell, struct.pack("<H", 0))
    h.cpu.mem_write(cm_cell, struct.pack("<H", 0))
    h.on_sleep = lambda n: (h.cpu.mem_write(cm_cell, struct.pack("<H", CM_QID)) if n == 2 else None,
                            h.cpu.mem_write(sd_cell, struct.pack("<H", SD_QID)) if n == 4 else None)
    h.call(shim.sym["active_call_thread"])
    print("  shim log:", *h.log, sep="\n    ")
    results.append(("poll loop sleeps 250 ms until both qids are live, then settles 5000 ms",
                    h.sleeps == [250] * 4 + [SETTLE_MS]))
    results.append(("READY line logs sd_qid, cm_qid and settle_ms",
                    any(l == f"GR86_WIAP_SHIM_READY attempt=3 channel=3 sd_qid={SD_QID:#x} cm_qid={CM_QID:#x} settle_ms={SETTLE_MS}" for l in h.log)))
    results.append(("POST happens after the settle sleep, exactly once", h.events == [("sds_send", 5)]))
    (phandle, record, length, flags), = h.sds_send_args
    results.append(("real ReqExtSend called with the live CM qid as phandle", phandle == CM_QID and phandle != OLD_PHANDLE))
    results.append(("record is a live tracked CsrPmemAlloc block of 96 bytes",
                    h.live.get(record) == 96 and length == 96 and flags == 0))
    expect = bytearray(record_global)
    expect[0x26] = 3
    results.append(("heap record = global record with channel patched; global record untouched",
                    h.rd(record, 96) == bytes(expect) and h.rd(shim.sym["wireless_iap_record"], 96) == record_global))
    uuid = bytes(expect[6:22]).hex()
    results.append(("record carries the accessory UUID ec884348-...", uuid == "ec884348cd4140a29727575d50bf1fd3"))
    run_chain(h, cm, eir, st, record, length, phandle, uuid, results)
    results.append(("no double free / unknown free / use-after-free anywhere in the chain", not h.errors))
    for e in h.errors:
        print("   ERROR", e)
    return results


def control_run():
    """Old defect: record in a dead thread stack, synthetic phandle. The detector must flag it."""
    h = Tracked()
    results = []
    cm, eir, st = setup_cm(h)
    rec = DEAD_STACK + 0x800
    h.cpu.mem_write(rec, bytes(range(96)))
    h.mark_dead(DEAD_STACK, PAGE)
    try:
        run_chain(h, cm, eir, st, rec, 96, OLD_PHANDLE, "00" * 16, results, strict=False)
    except Exception as exc:
        print("   control run faulted as expected:", type(exc).__name__)
    results.append(("control: dead-stack record is flagged as a read of freed memory", any("freed memory" in e for e in h.errors)))
    results.append(("control: phandle 0x5701 is not a live qid", OLD_PHANDLE not in (CM_QID, SD_QID, DM_QID)))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shim", default=str(DEFAULT_SHIM))
    ap.add_argument("--build", action="store_true", help="rebuild the shim with zig cc first")
    args = ap.parse_args()
    if args.build or not Path(args.shim).exists():
        Path(args.shim).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(ZIG), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2", "-fPIC", "-shared", "-fno-stack-protector",
                        "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs", str(SRC), "-o", args.shim, "-ldl", "-lpthread"], check=True)
    print("== corrected shim ==")
    results = fixed_run(args.shim)
    print("== control (original defect) ==")
    results += control_run()
    bad = 0
    for name, ok in results:
        print(("PASS " if ok else "FAIL ") + name)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} checks passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
