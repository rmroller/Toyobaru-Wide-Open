"""Unicorn-execute libwcm's SDS-register -> EIR rebuild chain (read-only analysis harness).

Drives the real CM task code with the CM message types the shim already produces:
  0x11d (CsrBtCmSdsRegisterReqExtSend) -> CsrBtCmProfileProvider -> ServiceManagerProvider
  -> CsrBtCmSdsRegisterReqHandler (EirExtractServicesFromRecord) -> sds_register_req
  SDS confirm -> CsrBtCmSdsRegisterCfmHandler (EirAddServiceRecord)
  -> CsrBtCmEirUpdateManufacturerDataReqSend (0x3d) -> DmProvider -> EirUpdateManufacturerReqHandler
  -> EIR builder (0x3016b444b0) -> dm_hci_write_extended_inquiry_response_data (HCI 0x0c52).
Externals (allocator, mem*, scheduler put) are stubbed; everything else is the shipped code.
usage: verify_csr_eir_trigger.py [--uuid HEX32] [--name TEXT]   (default uuid = accessory ec884348-...)
"""
import argparse
import io
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64
from unicorn.x86_const import (UC_X86_REG_FS_BASE, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX,
                               UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP)

LIB = Path(__file__).resolve().parents[3] / "local-files/local-data/wireless-plan-extract/rootfs-extras/usr/lib64/libwcm.so"
PAGE = 0x1000
STACK, RETURN, SCRATCH = 0x40000000, 0xDEAD0000, 0x40100000
HEAP_BASE = 0x41000000
CM_QID, DM_QID = 0x0042, 0x0004


def sds_record(uuid_hex):
    uuid = bytes.fromhex(uuid_hex)
    return b"".join([
        b"\x09\x00\x01\x35\x11\x1c" + uuid,
        b"\x09\x00\x04\x35\x0c\x35\x03\x19\x01\x00\x35\x05\x19\x00\x03\x08\x03",
        b"\x09\x00\x05\x35\x03\x19\x10\x02",
        b"\x09\x01\x00\x25\x0cWireless iAP"])


def h_name(h, a):
    best = max((v for v in h.names if v <= a), default=0)
    return f"{h.names.get(best)}+{a - best:#x}"


class Harness:
    def __init__(self):
        raw = LIB.read_bytes()
        self.elf = ELFFile(io.BytesIO(raw))
        ds = list(self.elf.get_section_by_name(".dynsym").iter_symbols())
        self.byname = {s.name: s["st_value"] for s in ds if s.name and s["st_shndx"] != "SHN_UNDEF"}
        self.names = {v: k for k, v in self.byname.items()}
        plt, rela = self.elf.get_section_by_name(".plt"), self.elf.get_section_by_name(".rela.plt")
        self.pltmap = {plt["sh_addr"] + 0x10 + i * 0x10: ds[r["r_info_sym"]].name
                       for i, r in enumerate(rela.iter_relocations())}
        self.cpu = Uc(UC_ARCH_X86, UC_MODE_64)
        spans = sorted(((s.header.p_vaddr & ~(PAGE - 1),
                         (s.header.p_vaddr + s.header.p_memsz + PAGE - 1) & ~(PAGE - 1))
                        for s in self.elf.iter_segments() if s.header.p_type == "PT_LOAD"))
        merged = []
        for lo, hi in spans:
            if merged and lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
            else:
                merged.append((lo, hi))
        for lo, hi in merged:
            self.cpu.mem_map(lo, hi - lo)
        for s in self.elf.iter_segments():
            if s.header.p_type == "PT_LOAD":
                self.cpu.mem_write(s.header.p_vaddr, s.data())
        self.cpu.mem_map(STACK - 0x10000, 0x10000)
        self.cpu.mem_map(SCRATCH, 0x100000)
        self.cpu.mem_map(HEAP_BASE, 0x100000)
        self.cpu.mem_map(RETURN, PAGE)
        self.heap = HEAP_BASE
        self.sched, self.sds, self.trace = [], [], []
        for addr, name in self.pltmap.items():
            self.cpu.hook_add(UC_HOOK_CODE, self._plt_hook(name), begin=addr, end=addr)
        self.cpu.reg_write(UC_X86_REG_FS_BASE, SCRATCH + 0x80000)  # stack-protector canary at fs:0x28

    def alloc(self, n):
        a = self.heap
        self.heap += (n + 15) & ~15
        return a

    def put(self, data):
        a = self.alloc(len(data) + 1)
        self.cpu.mem_write(a, bytes(data))
        return a

    def _plt_hook(self, name):
        cpu = self.cpu

        def ret(uc, value=0):
            r = struct.unpack("<Q", uc.mem_read(uc.reg_read(UC_X86_REG_RSP), 8))[0]
            uc.reg_write(UC_X86_REG_RSP, uc.reg_read(UC_X86_REG_RSP) + 8)
            uc.reg_write(UC_X86_REG_RAX, value & (2 ** 64 - 1))
            uc.reg_write(UC_X86_REG_RIP, r)

        def hook(uc, address, size, _):
            a = [uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX)]
            if name == "CsrPmemAlloc":
                return ret(uc, self.alloc(a[0]))
            if name == "CsrPmemFree":
                return ret(uc)
            if name == "CsrMemCpy":
                uc.mem_write(a[0], bytes(uc.mem_read(a[1], a[2]))) if a[2] else None
                return ret(uc, a[0])
            if name == "CsrMemSet":
                uc.mem_write(a[0], bytes([a[1] & 0xff]) * a[2]) if a[2] else None
                return ret(uc, a[0])
            if name == "CsrMemCmp":
                x, y = bytes(uc.mem_read(a[0], a[2])), bytes(uc.mem_read(a[1], a[2]))
                return ret(uc, (x > y) - (x < y))
            if name == "CsrStrLen":
                n = 0
                while a[0] and uc.mem_read(a[0] + n, 1)[0]:
                    n += 1
                return ret(uc, n)
            if name == "CsrSchedMessagePut":
                self.sched.append((a[0] & 0xffff, a[1] & 0xffff, a[2]))
                return ret(uc)
            if name == "CsrCmnListIterateAllowRemove" or name == "CsrSchedTimerSet":
                return ret(uc)
            if name == "CsrBtCmPutMessage":  # confirm to the requesting application queue
                self.appput = getattr(self, "appput", []) + [(a[0] & 0xffff, struct.unpack("<H", bytes(uc.mem_read(a[1], 2)))[0])]
                return ret(uc)
            if name == "sds_register_req":
                self.sds.append(a)
                return ret(uc)
            if name == "CsrBtCmSmLockQueue" or name == "CsrBtCmDmLockQueue":
                self.trace.append(name)
                return ret(uc)
            if name in self.byname:
                self.trace.append(name)
                return uc.reg_write(UC_X86_REG_RIP, self.byname[name])
            raise AssertionError("unexpected external " + name)
        return hook

    def call(self, func, rdi=0, rsi=0, rdx=0, rcx=0, count=200000):
        c = self.cpu
        c.mem_write(STACK - 8, struct.pack("<Q", RETURN))
        c.reg_write(UC_X86_REG_RSP, STACK - 8)
        for r, v in zip((UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX), (rdi, rsi, rdx, rcx)):
            c.reg_write(r, v)
        try:
            c.emu_start(func, RETURN, count=count)
        except Exception:
            print("emulation fault at", hex(c.reg_read(UC_X86_REG_RIP)), h_name(self, c.reg_read(UC_X86_REG_RIP)))
            raise
        assert c.reg_read(UC_X86_REG_RIP) == RETURN, hex(c.reg_read(UC_X86_REG_RIP))
        return c.reg_read(UC_X86_REG_RAX)

    def rd(self, a, n):
        return bytes(self.cpu.mem_read(a, n))

    def ptr_cell(self, insn_addr, insn_len, disp):
        return struct.unpack("<Q", self.rd(insn_addr + insn_len + disp, 8))[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uuid", default="ec884348cd4140a29727575d50bf1fd3")
    ap.add_argument("--name", default="GR86")
    args = ap.parse_args()
    h = Harness()
    f = h.byname
    # queue-id variables the code dereferences through GOT cells
    cm_qid_var = h.ptr_cell(0x3016b44eaf, 7, 0x4fc34a)
    dm_qid_var = h.ptr_cell(0x3016b6b22c, 7, 0x4d5635)
    h.cpu.mem_write(cm_qid_var, struct.pack("<H", CM_QID))
    h.cpu.mem_write(dm_qid_var, struct.pack("<H", DM_QID))
    print(f"[cm qid var {cm_qid_var:#x}] [dm qid var {dm_qid_var:#x}]")

    cm = h.alloc(0x1000)
    h.cpu.mem_write(cm, bytes(0x1000))
    h.call(f["CsrBtCmEirInitData"], rdi=cm)
    eir = struct.unpack("<Q", h.rd(cm + 0x118, 8))[0]
    assert eir, "CsrBtCmEirInitData must allocate the EIR store"
    name = args.name.encode() + b"\0"
    h.cpu.mem_write(eir + 0x28, struct.pack("<Q", h.put(name)))
    h.call(f["CsrBtCmEirUpdateName"], rdi=cm)  # moves pending name into live slot, then rebuilds EIR once
    print("EirUpdateName rebuild HCI puts:", [(hex(q), hex(e)) for q, e, _ in h.sched])
    base_puts = len(h.sched)

    record = sds_record(args.uuid)
    rec = h.put(record)
    msg = h.alloc(0x20)
    h.cpu.mem_write(msg, struct.pack("<HH", 0x11d, 0x42) + bytes(4) + struct.pack("<Q", rec) +
                    struct.pack("<HH", len(record), 0))
    h.cpu.mem_write(cm, struct.pack("<Q", msg))
    h.trace.clear()
    h.call(f["CsrBtCmProfileProvider"], rdi=cm)
    print("[1] after type 0x11d dispatch: trace", h.trace, "sds_register_req calls", len(h.sds))
    print("    pending UUID buffer len", struct.unpack("<H", h.rd(eir + 0x30, 2))[0], "flag[0x40]", h.rd(eir + 0x40, 1)[0],
          "HCI puts since", len(h.sched) - base_puts)
    assert len(h.sched) == base_puts, "registration request alone must not write EIR"

    cfm = h.alloc(0x20)
    h.cpu.mem_write(cfm, struct.pack("<HH", 0x8107, 0) + struct.pack("<I", 0x10001) + struct.pack("<H", 0) + bytes(0x10))
    h.cpu.mem_write(cfm + 8, struct.pack("<IH", 0x10001, 0))
    h.cpu.mem_write(cfm + 8, struct.pack("<I", 0x10001) + struct.pack("<H", 0))
    cfm_msg = h.alloc(0x20)
    h.cpu.mem_write(cfm_msg + 8, struct.pack("<I", 0x10001))
    h.cpu.mem_write(cfm_msg + 0xc, struct.pack("<H", 0))
    h.cpu.mem_write(cm, struct.pack("<Q", cfm_msg))
    h.sched.clear()
    h.trace.clear()
    h.call(f["CsrBtCmSdsRegisterCfmHandler"], rdi=cm)
    print("[2] after SDS register cfm (status 0): trace", h.trace, "cfm to app:", [(hex(q), hex(t)) for q, t in getattr(h, "appput", [])])
    print("    scheduler puts (qid,event,msg):", [(hex(q), hex(e), hex(m)) for q, e, m in h.sched])
    um = [m for q, e, m in h.sched if e == 0x104]
    assert um, "EirAddServiceRecord should have posted the 0x3d update"
    mtype = struct.unpack("<H", h.rd(um[0], 2))[0]
    print(f"    posted CM message type {mtype:#x} (expected 0x3d)")

    h.sched.clear()
    h.cpu.mem_write(cm, struct.pack("<Q", um[0]))
    h.call(f["CsrBtCmProfileProvider"], rdi=cm)
    print("[3] after 0x3d dispatch: scheduler puts (qid,event,msg):", [(hex(q), hex(e), hex(m)) for q, e, m in h.sched])
    hci = [m for q, e, m in h.sched if e == 4]
    assert hci, "no HCI write issued"
    m = hci[-1]
    opcode, fec = struct.unpack("<H", h.rd(m, 2))[0], h.rd(m + 4, 1)[0]
    chunks = [struct.unpack("<Q", h.rd(m + 8 + 8 * i, 8))[0] for i in range(8)]
    eirdata = b"".join(h.rd(c, 32) for c in chunks if c)
    print(f"    HCI opcode {opcode:#06x} fec={fec} EIR[240]:")
    print("   ", eirdata.hex())
    i = 0
    while i < len(eirdata) and eirdata[i]:
        n, t = eirdata[i], eirdata[i + 1]
        print(f"      len={n} type={t:#04x} data={eirdata[i + 2:i + 1 + n].hex()}")
        i += n + 1
    want = bytes.fromhex(args.uuid)[::-1]
    print("    uuid (little-endian) present in over-the-air EIR:", want in eirdata)


if __name__ == "__main__":
    main()
