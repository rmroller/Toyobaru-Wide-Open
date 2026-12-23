"""Unicorn-execute the built functional wiap shim's registration post (host-side).

Loads the compiled gr86_wiap_shim.so (gr86_wiap_shim_functional.c, active-call
design from fix-shim-sigsegv), applies its dynamic relocations, stubs its
libc/libdl/pthread imports, runs its .init_array constructor with canned
dlsym/dladdr answers (libwcm base, SD-task qid cell at 0x841c18 per
sd_invoke_trace.out.txt, CM-task qid cell at 0x841200 per
harden-shim-pre-redeploy/report.md), drives the recorded active-call thread,
then asserts:
- the constructor resolves the four registration symbols and the libwcm base;
- the active-call thread (recorded by the pthread_create stub, driven
  synchronously by this bench) posts exactly once: one 96-byte CsrPmemAlloc'd
  record passed directly to the real CsrBtCmSdsRegisterReqExtSend with the
  live CM-task qid as phandle, payload equal to the pinned 96-byte record with
  the channel byte at offset 0x26;
- a direct gr86_wiap_post_registration(channel) call posts again with the
  same shape (heap record, live CM qid) and only the channel byte differing;
- the interposed CsrBtCmSdsRegisterReqExtSend forwards every call to the real
  SDS send, stays one-shot on repeat stock registrations, and never reposts
  for the shim's own record.
Harness pattern from verify_csr_record.py. Updated for the heap-record/live-CM-qid
design; the pre-fix SD-message layout assertions were retired with the
stack-buffer defect (diagnose-shim-sigsegv/report.md).
"""
import hashlib
import io
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from elftools.elf.enums import ENUM_RELOC_TYPE_x64
from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64
from unicorn.x86_const import (UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDI,
                               UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RDX,
                               UC_X86_REG_RSP)

RECORD_SHA256 = "f80641f91a3a735e30da8f5567c78ab3700a865a08a3c2758f2df86ac2b171d6"
PAGE = 0x1000
STACK, RETURN = 0x40000000, 0xDEAD0000
HEAP, QIDVAR, SPPREC, OURREC, SCRATCH = (0x40050000, 0x40060000, 0x40070000,
                                         0x40080000, 0x40090000)
STUB_BASE = 0x50000000
LIBWCM_BASE = 0x3016800000
SD_QID = 0x42
CM_QID = 0x43

STOCK_SPP_RECORD = bytes.fromhex(
    "0900013503191101090004350c350319010035051900030800"
    "0900053503191002090009350835061911010901020901002500")


def wireless_iap_record(channel=3):
    # Accessory-side record embedded in the current shim (gr86_wiap_shim_functional.c):
    # FEAT-001 assembly with the UUID corrected to CARPLAY_EIR_ACCESSORY
    # ec884348-cd41-40a2-9727-575d50bf1fd3 (see findings-iap2-identification-layer.md;
    # verify_csr_record.py keeps the superseded phone-side variant for its own bench).
    uuid = bytes.fromhex("ec884348cd4140a29727575d50bf1fd3")
    name = b"Wireless iAP"
    return b"".join([
        b"\x09\x00\x01\x35\x11\x1c" + uuid,                 # ServiceClassIDList
        b"\x09\x00\x04\x35\x0c\x35\x03\x19\x01\x00\x35\x05\x19\x00\x03\x08" + bytes([channel]),
        b"\x09\x00\x05\x35\x03\x19\x10\x02",                # BrowseGroupList
        b"\x09\x00\x06\x35\x09\x09\x65\x6e\x09\x00\x6a\x09\x01\x00",  # LanguageBase
        b"\x09\x00\x08\x08\xff",                            # ServiceAvailability
        b"\x09\x00\x09\x35\x08\x35\x06\x19\x11\x01\x09\x01\x00",  # ProfileDescriptorList
        b"\x09\x01\x00\x25" + bytes([len(name)]) + name])   # ServiceName


class ShimBench:
    def __init__(self, module):
        elf = ELFFile(io.BytesIO(Path(module).read_bytes()))
        dynsym = elf.get_section_by_name(".dynsym")
        self.byname = {s.name: s for s in dynsym.iter_symbols() if s.name}
        cpu = Uc(UC_ARCH_X86, UC_MODE_64)
        self.cpu = cpu
        loads = [seg for seg in elf.iter_segments() if seg.header.p_type == "PT_LOAD"]
        self.base = min(seg.header.p_vaddr for seg in loads) & ~(PAGE - 1)
        end = max(seg.header.p_vaddr + seg.header.p_memsz for seg in loads)
        for lo in range(self.base, (end + PAGE - 1) & ~(PAGE - 1), PAGE):
            cpu.mem_map(lo, PAGE)
        for seg in loads:
            cpu.mem_write(seg.header.p_vaddr, seg.data())
        extras = [STACK - PAGE, HEAP, QIDVAR, SPPREC, OURREC, SCRATCH, STUB_BASE,
                  LIBWCM_BASE + 0x841000, LIBWCM_BASE + 0x850000]
        if self.base != 0:
            extras.append(0)  # fs:[0x28] stack-guard reads if the build has a protector
        for addr in extras:
            cpu.mem_map(addr, PAGE)

        self.calls = {"dlsym": [], "sd_put": [], "sds": [], "pmem": [], "pthread": []}
        self.heap = [HEAP]
        canned = {"CsrBtSdRegisterServiceRecordReqSave": STUB_BASE + 0x100,
                  "CsrBtCmSdsRegisterReqExtSend": STUB_BASE + 0x110,
                  "CsrBtSdMessagePut": STUB_BASE + 0x120,
                  "CsrPmemAlloc": STUB_BASE + 0x130}
        self.stub_addr = {}
        order = []

        def cstr(addr):
            data = bytearray()
            while True:
                byte = bytes(cpu.mem_read(addr, 1))
                if byte == b"\0":
                    return data.decode()
                data += byte
                addr += 1

        def ret_to_caller(result=0):
            ret = struct.unpack("<Q", cpu.mem_read(cpu.reg_read(UC_X86_REG_RSP), 8))[0]
            cpu.reg_write(UC_X86_REG_RSP, cpu.reg_read(UC_X86_REG_RSP) + 8)
            cpu.reg_write(UC_X86_REG_RAX, result & ((1 << 64) - 1))
            cpu.reg_write(UC_X86_REG_RIP, ret)

        def make_stub(name):
            addr = STUB_BASE + 0x200 + 0x10 * len(order)
            order.append(name)

            def handler(uc, address, size, _):
                rdi = uc.reg_read(UC_X86_REG_RDI)
                rsi = uc.reg_read(UC_X86_REG_RSI)
                result = 0
                if name == "dlsym":
                    sym = cstr(rsi)
                    self.calls["dlsym"].append(sym)
                    result = canned.get(sym, 0)
                elif name == "dladdr":
                    uc.mem_write(rsi, struct.pack("<QQQQ", 0, LIBWCM_BASE, 0, rdi))
                    result = 1
                elif name in ("fopen", "fgets", "fclose", "fprintf", "snprintf", "openlog",
                              "syslog", "closelog"):
                    result = 0
                elif name == "getpid":
                    result = 1234
                elif name == "strcspn":
                    result = 0
                elif name == "pthread_create":
                    # Record the thread for the bench driver; Unicorn cannot
                    # nest emu_start inside a hook, so the routine runs later
                    # via self.call. rdi=pthread_t*, rdx=start_routine, rcx=arg.
                    self.calls["pthread"].append((uc.reg_read(UC_X86_REG_RDX),
                                                  uc.reg_read(UC_X86_REG_RCX)))
                    uc.mem_write(rdi, struct.pack("<Q", 1))
                    result = 0
                elif name == "pthread_detach":
                    result = 0
                elif name == "nanosleep":
                    result = 0
                elif name == "memcmp":
                    n = uc.reg_read(UC_X86_REG_RDX)
                    a = bytes(uc.mem_read(rdi, n))
                    b = bytes(uc.mem_read(rsi, n))
                    result = (a > b) - (a < b)
                elif name == "memcpy":
                    n = uc.reg_read(UC_X86_REG_RDX)
                    uc.mem_write(rdi, bytes(uc.mem_read(rsi, n)))
                    result = rdi
                elif name == "memset":
                    n = uc.reg_read(UC_X86_REG_RDX)
                    uc.mem_write(rdi, bytes([rsi & 0xff]) * n)
                    result = rdi
                elif name == "__stack_chk_fail":
                    raise AssertionError("stack check failed in shim")
                else:
                    raise AssertionError("unexpected shim import called: " + name)
                ret_to_caller(result)
            return addr, handler

        def stub_for(name):
            if name not in self.stub_addr:
                addr, handler = make_stub(name)
                self.stub_addr[name] = addr
                cpu.hook_add(UC_HOOK_CODE, handler, begin=addr, end=addr)
            return self.stub_addr[name]

        # Real-behavior canned targets (resolved through dlsym by the shim).
        def sds_handler(uc, address, size, _):
            self.calls["sds"].append(tuple(uc.reg_read(r) for r in
                                           (UC_X86_REG_RDI, UC_X86_REG_RSI,
                                            UC_X86_REG_RDX, UC_X86_REG_RCX)))
            ret_to_caller(0)

        def sd_put_handler(uc, address, size, _):
            self.calls["sd_put"].append((uc.reg_read(UC_X86_REG_RDI),
                                         uc.reg_read(UC_X86_REG_RSI)))
            ret_to_caller(0)

        def pmem_handler(uc, address, size, _):
            size = uc.reg_read(UC_X86_REG_RDI)
            result = self.heap[0]
            self.heap[0] += (size + 15) & ~15
            uc.mem_write(result, bytes(size))
            self.calls["pmem"].append(size)
            ret_to_caller(result)

        for sym, addr in canned.items():
            self.stub_addr[sym] = addr
        cpu.hook_add(UC_HOOK_CODE, sds_handler, begin=STUB_BASE + 0x110, end=STUB_BASE + 0x110)
        cpu.hook_add(UC_HOOK_CODE, sd_put_handler, begin=STUB_BASE + 0x120, end=STUB_BASE + 0x120)
        cpu.hook_add(UC_HOOK_CODE, pmem_handler, begin=STUB_BASE + 0x130, end=STUB_BASE + 0x130)

        rel_relative = ENUM_RELOC_TYPE_x64["R_X86_64_RELATIVE"]
        rel_globdat = ENUM_RELOC_TYPE_x64["R_X86_64_GLOB_DAT"]
        rel_jump = ENUM_RELOC_TYPE_x64["R_X86_64_JUMP_SLOT"]
        for section in (elf.get_section_by_name(".rela.dyn"), elf.get_section_by_name(".rela.plt")):
            if section is None:
                continue
            for rel in section.iter_relocations():
                rtype = rel["r_info_type"]
                offset = rel["r_offset"]
                if rtype == rel_relative:
                    cpu.mem_write(offset, struct.pack("<Q", self.base + rel["r_addend"]))
                elif rtype in (rel_globdat, rel_jump):
                    sym = list(dynsym.iter_symbols())[rel["r_info_sym"]].name
                    own = self.byname.get(sym)
                    if own is not None and own["st_shndx"] != "SHN_UNDEF" and own["st_value"]:
                        # Exported shim function called through its own PLT.
                        cpu.mem_write(offset, struct.pack("<Q", own["st_value"]))
                    elif sym in ("stderr", "stdout", "__stack_chk_guard"):
                        cpu.mem_write(offset, struct.pack("<Q", SCRATCH))
                    else:
                        cpu.mem_write(offset, struct.pack("<Q", stub_for(sym)))
                else:
                    raise AssertionError("unhandled reloc type %d" % rtype)

        # Read .init_array from the relocated emulator image (the file slots
        # are zero; the targets live in the RELATIVE relocs applied above).
        init = elf.get_section_by_name(".init_array")
        self.constructors = []
        if init is not None:
            data = bytes(cpu.mem_read(init["sh_addr"], init["sh_size"]))
            self.constructors = [value for value in
                                 struct.unpack("<%dQ" % (len(data) // 8), data) if value]

    def call(self, func, rdi=0, rsi=0, rdx=0, rcx=0):
        cpu = self.cpu
        cpu.mem_write(STACK - 8, struct.pack("<Q", RETURN))
        cpu.reg_write(UC_X86_REG_RSP, STACK - 8)
        for reg, value in ((UC_X86_REG_RDI, rdi), (UC_X86_REG_RSI, rsi),
                           (UC_X86_REG_RDX, rdx), (UC_X86_REG_RCX, rcx)):
            cpu.reg_write(reg, value)
        cpu.emu_start(func, RETURN, count=20000)
        if cpu.reg_read(UC_X86_REG_RIP) != RETURN:
            raise AssertionError("shim function at 0x%x did not return" % func)
        return cpu.reg_read(UC_X86_REG_RAX)

    def run(self):
        cpu = self.cpu
        # SD-task qid cell: *(u16*)*(libwcm_base + 0x841c18) == 0x42, inside the bound.
        cpu.mem_write(LIBWCM_BASE + 0x841c18, struct.pack("<Q", LIBWCM_BASE + 0x850000))
        cpu.mem_write(LIBWCM_BASE + 0x850000, struct.pack("<H", SD_QID))
        # CM-task qid cell: *(u16*)*(libwcm_base + 0x841200) == 0x43, same pattern.
        cpu.mem_write(LIBWCM_BASE + 0x841200, struct.pack("<Q", LIBWCM_BASE + 0x850100))
        cpu.mem_write(LIBWCM_BASE + 0x850100, struct.pack("<H", CM_QID))

        for ctor in self.constructors:
            self.call(ctor)
        for sym in ("CsrBtSdRegisterServiceRecordReqSave", "CsrBtCmSdsRegisterReqExtSend",
                    "CsrBtSdMessagePut", "CsrPmemAlloc"):
            assert sym in self.calls["dlsym"], "constructor did not resolve " + sym

        record = wireless_iap_record()
        assert hashlib.sha256(record).hexdigest() == RECORD_SHA256

        def check_post(channel, qid=CM_QID):
            (pqid, prec, plen, pflags), = self.calls["sds"]
            assert pqid == qid, "post went to qid 0x%x, expected 0x%x" % (pqid, qid)
            assert plen == len(record) and pflags == 0
            assert self.calls["pmem"] == [len(record)]
            data = bytes(cpu.mem_read(prec, len(record)))
            expected = bytearray(record)
            expected[0x26] = channel  # RFCOMM channel offset in the 96-byte record
            assert data == bytes(expected)
            if channel == 3:
                assert hashlib.sha256(data).hexdigest() == RECORD_SHA256

        # Constructor spawned exactly one active-call thread: drive it. It polls
        # (stubbed nanosleep), sees both qids live, settles, then posts once with
        # the fallback channel 3 (no SPP observed yet) via the live CM qid.
        (thread_fn, thread_arg), = self.calls["pthread"]
        self.call(thread_fn, rdi=thread_arg)
        check_post(3)
        self.calls["sds"], self.calls["pmem"] = [], []

        # Direct post with the traced channel: payload equals the pinned record.
        result = self.call(self.byname["gr86_wiap_post_registration"]["st_value"], rdi=3)
        assert result == 0
        check_post(3)
        self.calls["sds"], self.calls["pmem"] = [], []

        # Direct post with the alternative channel: only the channel byte changes.
        result = self.call(self.byname["gr86_wiap_post_registration"]["st_value"], rdi=2)
        assert result == 0
        check_post(2)
        self.calls["sds"], self.calls["pmem"] = [], []

        # Interposed SDS send on the stock SerialPort record: channel observed and
        # logged, but the active thread already won the one-shot CAS, so no repost;
        # the call forwards to the real SDS send with the caller's arguments.
        spp = bytearray(STOCK_SPP_RECORD)
        spp[0x18] = 3
        cpu.mem_write(SPPREC, bytes(spp))
        interpose = self.byname["CsrBtCmSdsRegisterReqExtSend"]["st_value"]
        self.call(interpose, rdi=0x100, rsi=SPPREC, rdx=len(spp), rcx=0)
        assert self.calls["sds"] == [(0x100, SPPREC, len(spp), 0)]
        assert self.calls["pmem"] == []
        self.calls["sds"] = []

        # Repeat stock registration: still no repost, forward only.
        self.call(interpose, rdi=0x100, rsi=SPPREC, rdx=len(spp), rcx=0)
        assert self.calls["sds"] == [(0x100, SPPREC, len(spp), 0)] and self.calls["pmem"] == []
        self.calls["sds"] = []

        # The shim's own record forwarded by the SD idle handler: no repost.
        cpu.mem_write(OURREC, record)
        self.call(interpose, rdi=SD_QID, rsi=OURREC, rdx=len(record), rcx=0)
        assert self.calls["sds"] == [(SD_QID, OURREC, len(record), 0)] and self.calls["pmem"] == []

        return [
            "shim registration verified: constructor resolved "
            "CsrBtSdRegisterServiceRecordReqSave/CsrBtCmSdsRegisterReqExtSend/"
            "CsrBtSdMessagePut/CsrPmemAlloc and the libwcm base (dlsym/dladdr)",
            "shim registration verified: active-call thread posts one 96-byte "
            "CsrPmemAlloc'd record via the real CsrBtCmSdsRegisterReqExtSend with the "
            "live CM-task qid 0x%x as phandle; payload = record sha256 %s with the "
            "channel at +0x26 (3 == pinned, 2 patched)"
            % (CM_QID, RECORD_SHA256.upper()),
            "shim registration verified: interposed SDS send forwards every call to the "
            "real CsrBtCmSdsRegisterReqExtSend, stays one-shot after the active post on "
            "repeat stock registrations, ignores its own record",
        ]
