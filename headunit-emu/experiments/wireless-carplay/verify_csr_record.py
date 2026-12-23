"""Unicorn-execute libwcm's CSR SD registration chain with the FEAT-001 record bytes.

Runs the real libwcm.so handlers (CsrBtSdRegisterServiceRecordReqIdleState /
...ReqSave) and the CsrBtSdMessagePut queue post under Unicorn with the PLT
externals stubbed, feeding the 96-byte "Wireless iAP" record assembled in
FEAT-001 item 2 (sha256-pinned, re-parsed via wcm_records.try_record). Asserts
the record is embedded verbatim (CsrMemDup copy into SD task state + forward to
CsrBtCmSdsRegisterReqExtSend), the busy path defers via CsrMessageQueuePush, and
the queue post targets type 0x11e. Entry points and message layout per
local-data/wireless-plan-extract/sd_invoke_trace.out.txt; harness pattern from
verify_csr_ap_config.py.
"""
import contextlib
import hashlib
import io
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64
from unicorn.x86_const import (UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDI,
                               UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSI,
                               UC_X86_REG_RSP)

LIBWCM_SHA256 = "66a79069db2eadada3e5646a5fba23eff1d34a8472cad85bbaa02968f6822b9c"
RECORD_SHA256 = "4c18a2769c430eeb53675320d619ddd4573cd5e978e15213e67eb44f106940b8"
EXTRACT = Path(__file__).resolve().parents[3] / "local-files/local-data/wireless-plan-extract"
PAGE = 0x1000
STACK, RETURN = 0x40000000, 0xDEAD0000
STATE, MSG, RECORD, QIDVAR, HEAP = 0x40010000, 0x40020000, 0x40030000, 0x40040000, 0x40050000
QID_SLOT = 0x3017041c18  # qid-pointer cell read @0x3016bdbba3 (sd_invoke_trace.out.txt)
APP_HANDLE = 0x1007


def wireless_iap_record(channel=3):
    # FEAT-001 item 2 assembly (spp_channel_trace.py), factory template semantics.
    uuid = bytes.fromhex("2d8d2466e14d451c88bc7301abea291a")
    name = b"Wireless iAP"
    record = b"".join([
        b"\x09\x00\x01\x35\x11\x1c" + uuid,                 # ServiceClassIDList
        b"\x09\x00\x04\x35\x0c\x35\x03\x19\x01\x00\x35\x05\x19\x00\x03\x08" + bytes([channel]),
        b"\x09\x00\x05\x35\x03\x19\x10\x02",                # BrowseGroupList
        b"\x09\x00\x06\x35\x09\x09\x65\x6e\x09\x00\x6a\x09\x01\x00",  # LanguageBase
        b"\x09\x00\x08\x08\xff",                            # ServiceAvailability
        b"\x09\x00\x09\x35\x08\x35\x06\x19\x11\x01\x09\x01\x00",  # ProfileDescriptorList
        b"\x09\x01\x00\x25" + bytes([len(name)]) + name])   # ServiceName
    assert hashlib.sha256(record).hexdigest() == RECORD_SHA256
    return record


def check_record_format(record):
    sys.path.insert(0, str(EXTRACT))
    with contextlib.redirect_stdout(io.StringIO()):
        import wcm_records
    wcm_records.data = record
    parsed = wcm_records.try_record(0)
    assert parsed and "uuid128(2d8d2466-e14d-451c-88bc-7301abea291a)" in parsed[0][1]
    assert "u8=0x03" in parsed[1][1] and "text('Wireless iAP')" in parsed[-1][1]


def verify_registration_chain(module):
    if hashlib.sha256(module).hexdigest() != LIBWCM_SHA256:
        raise ValueError("unknown libwcm.so build")
    record = wireless_iap_record()
    check_record_format(record)
    elf = ELFFile(io.BytesIO(module))
    dynsym = elf.get_section_by_name(".dynsym")
    dsyms = list(dynsym.iter_symbols())
    byname = {s.name: s for s in dsyms if s.name}
    plt = elf.get_section_by_name(".plt")
    rela = elf.get_section_by_name(".rela.plt")
    pltmap = {plt.header.sh_addr + 0x10 + i * 0x10: dsyms[r["r_info_sym"]].name
              for i, r in enumerate(rela.iter_relocations())}

    cpu = Uc(UC_ARCH_X86, UC_MODE_64)
    spans = []
    for seg in elf.iter_segments():
        if seg.header.p_type == "PT_LOAD":
            lo = seg.header.p_vaddr & ~(PAGE - 1)
            hi = (seg.header.p_vaddr + seg.header.p_memsz + PAGE - 1) & ~(PAGE - 1)
            spans.append((lo, hi))
    spans.sort()
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    base, end = merged[0][0], merged[-1][1]
    for lo, hi in merged:
        cpu.mem_map(lo, hi - lo)
    for seg in elf.iter_segments():
        if seg.header.p_type == "PT_LOAD":
            cpu.mem_write(seg.header.p_vaddr, seg.data())
    for addr in (STACK - PAGE, STATE, MSG, RECORD, QIDVAR, HEAP):
        cpu.mem_map(addr, PAGE)

    seen = {"dup": [], "queue": [], "sched": [], "sds": [], "sdpq": [], "free": [],
            "go2idle": [], "busy": [0]}
    heap = [HEAP]

    def make_stub(name):
        def handler(uc, address, size, _):
            rdi, rsi, rdx, rcx = (uc.reg_read(reg) for reg in
                                  (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX))
            result = 0
            if name == "CsrMemDup":
                result = heap[0]
                heap[0] += (rsi + 15) & ~15
                data = bytes(uc.mem_read(rdi, rsi))
                uc.mem_write(result, data)
                seen["dup"].append((rdi, rsi, result, data))
            elif name == "CsrPmemAlloc":
                result = heap[0]
                heap[0] += (rdi + 15) & ~15
                uc.mem_write(result, bytes(rdi))
            elif name == "CsrPmemFree":
                seen["free"].append(rdi)
            elif name == "CsrBtCmSdsRegisterReqExtSend":
                seen["sds"].append((rdi, rsi, rdx, rcx))
            elif name == "CsrBtSdSdpQueueHandler":
                seen["sdpq"].append((rsi, rdx, rcx))
                result = seen["busy"][0]
            elif name == "CsrMessageQueuePush":
                seen["queue"].append((rdi, rsi, rdx))
            elif name == "CsrSchedMessagePut":
                seen["sched"].append((rdi, rsi, rdx))
            elif name == "CsrBtSdUtilGo2Idle":
                seen["go2idle"].append(rdi)
            else:
                raise AssertionError("unexpected external on the registration path: " + name)
            ret = struct.unpack("<Q", uc.mem_read(uc.reg_read(UC_X86_REG_RSP), 8))[0]
            uc.reg_write(UC_X86_REG_RSP, uc.reg_read(UC_X86_REG_RSP) + 8)
            uc.reg_write(UC_X86_REG_RAX, result & ((1 << 64) - 1))
            uc.reg_write(UC_X86_REG_RIP, ret)
        return handler

    stubbed = ("CsrMemDup", "CsrPmemAlloc", "CsrPmemFree", "CsrBtCmSdsRegisterReqExtSend",
               "CsrBtSdSdpQueueHandler", "CsrMessageQueuePush", "CsrSchedMessagePut",
               "CsrBtSdUtilGo2Idle")

    def redirect(name):  # internal libwcm function called through its own PLT: tail-jump to it
        target = byname[name]["st_value"]

        def handler(uc, address, size, _):
            uc.reg_write(UC_X86_REG_RIP, target)
        return handler

    for addr, name in pltmap.items():
        if name in stubbed:
            cpu.hook_add(UC_HOOK_CODE, make_stub(name), begin=addr, end=addr)
        elif name in byname and byname[name]["st_value"]:
            cpu.hook_add(UC_HOOK_CODE, redirect(name), begin=addr, end=addr)

    def call(func, rdi=0, rsi=0):
        cpu.mem_write(STACK - 8, struct.pack("<Q", RETURN))
        cpu.reg_write(UC_X86_REG_RSP, STACK - 8)
        cpu.reg_write(UC_X86_REG_RDI, rdi)
        cpu.reg_write(UC_X86_REG_RSI, rsi)
        cpu.emu_start(func, RETURN, count=10000)
        if cpu.reg_read(UC_X86_REG_RIP) != RETURN:
            raise AssertionError("libwcm handler at 0x%x did not return" % func)

    def fresh_state():
        for key in ("dup", "queue", "sched", "sds", "sdpq", "free", "go2idle"):
            seen[key] = []
        cpu.mem_write(MSG, struct.pack("<HH", 1, APP_HANDLE) + bytes(4) +
                      struct.pack("<H", len(record)) + bytes(6) + struct.pack("<Q", RECORD))
        cpu.mem_write(STATE, struct.pack("<Q", MSG) + bytes(0x100))

    cpu.mem_write(RECORD, record)
    qid_ptr = struct.unpack("<Q", cpu.mem_read(QID_SLOT, 8))[0]
    if not base <= qid_ptr < end:
        qid_ptr = QIDVAR
        cpu.mem_write(QID_SLOT, struct.pack("<Q", QIDVAR))
    cpu.mem_write(qid_ptr, struct.pack("<H", 0x42))

    # Idle path: the record is embedded verbatim in SD task state and forwarded to CM SDS.
    fresh_state()
    call(byname["CsrBtSdRegisterServiceRecordReqIdleState"]["st_value"], rdi=STATE)
    (src, length, dup, data), = seen["dup"]
    assert src == RECORD and length == len(record) and data == record
    (qid, payload, size, zero), = seen["sds"]
    assert qid == 0x42 and payload == RECORD and size == len(record) and zero == 0
    state = bytes(cpu.mem_read(STATE, 0xe0))
    assert struct.unpack_from("<Q", state, 0xd0)[0] == dup
    assert struct.unpack_from("<H", state, 0xca)[0] == len(record)
    assert struct.unpack_from("<H", state, 0xc8)[0] == 1
    assert struct.unpack_from("<H", state, 8)[0] == APP_HANDLE
    assert state[0xd8] == 0 and state[0xc] == 2 and state[0xa] == 8
    assert not seen["sched"] and not seen["go2idle"]

    # Busy path: the whole message is deferred onto the SD task saved-message queue.
    seen["busy"] = [1]
    fresh_state()
    call(byname["CsrBtSdRegisterServiceRecordReqSave"]["st_value"], rdi=STATE)
    assert seen["sdpq"] == [(1, APP_HANDLE, 1)]
    (saved, qtype, deferred), = seen["queue"]
    assert saved == STATE + 0x10 and qtype == 0x11e and deferred == MSG
    assert struct.unpack("<Q", cpu.mem_read(STATE, 8))[0] == 0

    # Not-busy path: error cfm (12-byte type 0x8009) and the payload is freed.
    seen["busy"] = [0]
    fresh_state()
    call(byname["CsrBtSdRegisterServiceRecordReqSave"]["st_value"], rdi=STATE)
    (qid, qtype, cfm), = seen["sched"]
    assert qid == APP_HANDLE and qtype == 0x11e
    cfm_msg = bytes(cpu.mem_read(cfm, 12))
    assert struct.unpack_from("<H", cfm_msg, 0)[0] == 0x8009
    assert struct.unpack_from("<I", cfm_msg, 4)[0] == 0
    assert struct.unpack_from("<H", cfm_msg, 8)[0] == 1
    assert struct.unpack_from("<H", cfm_msg, 0xa)[0] == 0xf
    assert seen["free"] == [RECORD]
    assert struct.unpack("<Q", cpu.mem_read(MSG + 0x10, 8))[0] == 0

    # Queue post: CsrBtSdMessagePut targets CsrSchedMessagePut with type 0x11e.
    fresh_state()
    call(byname["CsrBtSdMessagePut"]["st_value"], rdi=0x1234, rsi=MSG)
    assert seen["sched"] == [(0x1234, 0x11e, MSG)]

    return [
        "record input: 96 bytes sha256 %s; wcm_records.try_record: "
        "uuid128(2d8d2466-e14d-451c-88bc-7301abea291a), RFCOMM u8=0x03, text('Wireless iAP')"
        % RECORD_SHA256.upper(),
        "csr record verified: idle handler CsrMemDup-copied the 96-byte record verbatim into "
        "SD task state (+0xc8 app word, +0xca len, +0xd0 copy) and forwarded it to "
        "CsrBtCmSdsRegisterReqExtSend(qid 0x42, payload, len 96, 0)",
        "csr record verified: busy handler deferred the registration message via "
        "CsrMessageQueuePush(state+0x10, type 0x11e, msg)",
        "csr record verified: CsrBtSdMessagePut posts to CsrSchedMessagePut as type 0x11e; "
        "empty-record cfm = 12-byte type 0x8009 (result u32 @+4) and frees the payload",
    ]
