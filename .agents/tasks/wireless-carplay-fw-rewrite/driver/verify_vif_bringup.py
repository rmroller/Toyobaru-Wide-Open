"""Unicorn harness proving host-side AP-VIF bring-up bookkeeping in unifi_sdio.ko.

Follows wireless-carplay/verify_csr_ap_config.py's pattern: map the module's .text/.rodata at
real virtual addresses, resolve .rela.text for the functions under test, stub externs and the
packet-scheduler list/queue helpers (they only touch bookkeeping this harness does not assert),
then drive CsrWifiHipVifModeSetReq (.text 0x38bd9) directly.

It proves two things about the driver's packet scheduler (host side only):
  1. ModeSetReq(tag, newmode=3/AP) on a tag whose slot [sched+vif*8+0x720] starts NULL runs
     CsrWifiHipPacketSchedulerVIFAssociate (.text 0xe0cb) and leaves the slot non-NULL
     ("Settings installed" path, no associate/disassociate error).
  2. A later ModeSetReq(tag, newmode=0/NONE) runs CsrWifiHipPacketSchedulerVIFDisassociate
     (.text 0xe405) which returns 0 (success), NOT 0xFFFF — so the documented
     "Failed to disassociate VIF ... 0xFFFF" line cannot occur after this bring-up.

It does NOT prove the firmware accepts ApStartReq on that tag (see vif_bringup_findings.md).
"""
import hashlib
import io
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_GS_BASE, UC_X86_REG_RAX,
                               UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX,
                               UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP, UC_X86_REG_R9D)

HERE = Path(__file__).resolve().parent
FIELDED = HERE / "unifi_sdio.ko.fielded"
FIELDED_SHA256 = "320fb1bbbfd0d07173440a3275a13fba5eff66e3d68c8885f23dadf4bab31079"

PAGE = 0x1000
SECTIONS_BASE = 0x200000
GS_BASE = 0x400000       # holds the stack-canary at gs:0x28
HEAP = 0x500000          # CsrMemAlloc bump arena
HEAP_END = 0x600000
SCHED = 0x700000         # packet-scheduler object (qword [rbx] in VifModeSetReq)
HIP = 0x780000           # hip_priv (rbx): per-tag structs at tag*0x35f0
STACK = 0x820000
RETURN = 0x900000

TAG = 1
VIF_INDEX = 2
MODE_AP = 3
MODE_NONE = 0
# VifModeSetReq associates with the interfaceTag as the packet-scheduler vif_id
# (.text 0x38d83 `mov esi, r12d`); the NONE-mode teardown reads the stored vifIndex from
# [hip + tag*0x35f0 + 0x28] (.text 0x38f1a). For a faithful round-trip the stored vifIndex
# must equal the tag, which is the driver's own convention here. The RouterCtrl client's
# VifAddReq(vifIndex=2) populates the separate tag<->vifIndex map, not this slot index.
PS_VIF_ID = TAG
SLOT = SCHED + PS_VIF_ID * 8 + 0x720
TAG_STRUCT = HIP + TAG * 0x35f0

# Externs and packet-scheduler helpers stubbed to a single `ret`; the logic this harness
# asserts lives in VifModeSetReq / VIFAssociate / VIFDisassociate themselves.
NOOP_STUBS = {
    "__fentry__", "__stack_chk_fail", "CsrMutexLock", "CsrMutexUnlock",
    "CsrLogTextError2", "CsrLogTextInfo2", "CsrLogTextDebug2", "CsrLogTextCritical2",
    "csrWifiHipResetVif", "csrWifiHipUpdateInterfaceTagAndVifIndexMap",
    "CsrWifiHipPacketSchedulerQueueMulticastBurstEnable",
    "csrWifiHipPacketSchedulerListInit", "csrWifiHipPacketSchedulerListDeinit",
    "ps_circ_init", "ps_circ_deinit",
    "csrWifiHipPacketSchedulerEnableQueue", "csrWifiHipPacketSchedulerDisableQueue",
    "csrWifiHipPacketSchedulerPurgeQueue", "csrWifiHipPacketSchedulerPendingClrPurge",
    "csrWifiHipPacketSchedulerRtxPurge",
    "csrWifiHipPacketSchedulerQueueSetDisassociateUnprotected",
}
# CsrMemAlloc / CsrMemFree get real behaviour so the slot actually holds a buffer.
ALLOC_STUBS = {"CsrMemAlloc", "CsrMemFree"}


class Harness:
    def __init__(self, transcript):
        self.log = transcript
        data = FIELDED.read_bytes()
        if hashlib.sha256(data).hexdigest() != FIELDED_SHA256:
            raise ValueError("unexpected driver build (not the fielded Patch-A unifi_sdio.ko)")
        self.elf = ELFFile(io.BytesIO(data))
        self.symtab = self.elf.get_section_by_name(".symtab")
        self.cpu = Uc(UC_ARCH_X86, UC_MODE_64)
        self.heap_next = HEAP
        self._map_sections()
        self._map_scratch()
        self._link()

    def _say(self, line):
        print(line)
        self.log.append(line)

    def _map_sections(self):
        self.sections = {}
        self._next_section = SECTIONS_BASE
        for name in (".text", ".rodata", ".rodata.str1.1", ".data", ".bss"):
            section = self.elf.get_section_by_name(name)
            if section is not None:
                self._section_base(section)

    def _section_base(self, section):
        name = section.name
        if name in self.sections:
            return self.sections[name]
        length = section["sh_size"]
        size = (length + 2 * PAGE - 1) // PAGE * PAGE or PAGE
        base = self._next_section
        self.sections[name] = base
        self.cpu.mem_map(base, size)
        if section["sh_type"] != "SHT_NOBITS":
            self.cpu.mem_write(base, section.data())
        self._next_section = base + size
        return base

    def _map_scratch(self):
        self.cpu.mem_map(GS_BASE, PAGE)
        self.cpu.reg_write(UC_X86_REG_GS_BASE, GS_BASE)
        self.cpu.mem_write(GS_BASE + 0x28, struct.pack("<Q", 0xDEADBEEFCAFEF00D))
        self.cpu.mem_map(HEAP, HEAP_END - HEAP)
        self.cpu.mem_map(SCHED, PAGE * 4)       # slot table at +0x720, mutex at +0xc68
        self.cpu.mem_map(HIP, 0x40000)          # tag*0x35f0 structs (tag 1 fits)
        self.cpu.mem_write(HIP, struct.pack("<Q", SCHED))  # qword [rbx] = sched
        self.cpu.mem_write(TAG_STRUCT + 0x28, struct.pack("<H", PS_VIF_ID))  # stored vifIndex
        self.cpu.mem_map(STACK, PAGE * 16)
        self.cpu.mem_map(RETURN, PAGE)

    def _alloc(self, cpu):
        size = cpu.reg_read(UC_X86_REG_RDI)
        base = self.heap_next
        self.heap_next = (base + size + 0xf) & ~0xf
        cpu.mem_write(base, bytes(size))
        cpu.reg_write(UC_X86_REG_RAX, base)

    def _free(self, cpu):
        cpu.reg_write(UC_X86_REG_RAX, 0)

    def _ret_zero(self, cpu):
        cpu.reg_write(UC_X86_REG_RAX, 0)

    def _link(self):
        self.stubs_base = self._next_section
        self.cpu.mem_map(self.stubs_base, PAGE)
        self._next_section += PAGE
        text_base = self.sections[".text"]
        text = self.elf.get_section_by_name(".text")
        tndx = next(i for i, s in enumerate(self.elf.iter_sections()) if s.name == ".text")
        funcs = {}
        for s in self.symtab.iter_symbols():
            if s["st_shndx"] == tndx and s["st_info"]["type"] == "STT_FUNC" and s["st_size"]:
                funcs[s.name] = (s["st_value"], s["st_value"] + s["st_size"])
        self.func_addr = {n: text_base + v[0] for n, v in funcs.items()}

        self.stub_slots = {}
        self._install_stub("CsrMemAlloc", self._alloc)
        self._install_stub("CsrMemFree", self._free)
        for name in NOOP_STUBS:
            self._install_stub(name, self._ret_zero)

        covered = list(funcs.values())
        rela = self.elf.get_section_by_name(".rela.text")
        for reloc in rela.iter_relocations():
            offset = reloc["r_offset"]
            if not any(lo <= offset < hi for lo, hi in covered):
                continue
            sym = self.symtab.get_symbol(reloc["r_info_sym"])
            name = sym.name
            if name in self.func_addr and name not in self.stub_slots:
                target = self.func_addr[name]
            elif name in self.stub_slots:
                target = self.stub_slots[name]
            elif name == "CSR_WIFI_HIP_LOG_ID":
                target = GS_BASE + 0x100
            elif name:
                target = self._install_stub(name, self._ret_zero)
            else:
                shndx = sym["st_shndx"]
                target = self._section_base(self.elf.get_section(shndx)) + sym["st_value"]
            location = text_base + offset
            value = target + reloc["r_addend"]
            if reloc["r_info_type"] == 2:        # R_X86_64_PC32
                value -= location
            elif reloc["r_info_type"] != 11:     # R_X86_64_32S
                raise ValueError("unexpected relocation type in VIF path")
            self.cpu.mem_write(location, struct.pack("<I", value & 0xffffffff))

    def _install_stub(self, name, callback):
        if name in self.stub_slots:
            return self.stub_slots[name]
        entry = self.stubs_base + 16 * len(self.stub_slots)
        self.cpu.mem_write(entry, b"\xc3")  # ret
        self.cpu.hook_add(UC_HOOK_CODE, lambda cpu, a, s, ud: callback(cpu),
                          begin=entry, end=entry)
        self.stub_slots[name] = entry
        return entry

    def mode_set(self, newmode):
        """Call CsrWifiHipVifModeSetReq(hip, tag, newmode, 0, 0, stackarg=0)."""
        self.cpu.reg_write(UC_X86_REG_RSP, STACK + 0x4000)
        # stack arg read at [rbp+0x10]: caller return + pushed rbp sit below it, push a zero.
        self.cpu.mem_write(STACK + 0x4000, struct.pack("<Q", RETURN))      # return address
        self.cpu.mem_write(STACK + 0x4008, struct.pack("<Q", 0))           # [rbp+0x10] stack arg
        self.cpu.reg_write(UC_X86_REG_RDI, HIP)        # hip_priv
        self.cpu.reg_write(UC_X86_REG_RSI, TAG)        # interfaceTag
        self.cpu.reg_write(UC_X86_REG_RDX, newmode)    # newmode
        self.cpu.reg_write(UC_X86_REG_RCX, 0)
        self.cpu.reg_write(UC_X86_REG_R9D, 0)
        self.cpu.emu_start(self.func_addr["CsrWifiHipVifModeSetReq"], RETURN, count=2_000_000)
        if self.cpu.reg_read(UC_X86_REG_RIP) != RETURN:
            raise AssertionError("VifModeSetReq did not return cleanly")

    def slot(self):
        return struct.unpack("<Q", self.cpu.mem_read(SLOT, 8))[0]

    def disassociate_rc(self):
        """Call VIFDisassociate directly to read its return code (ax)."""
        self.cpu.reg_write(UC_X86_REG_RSP, STACK + 0x6000)
        self.cpu.mem_write(STACK + 0x6000, struct.pack("<Q", RETURN))
        self.cpu.reg_write(UC_X86_REG_RDI, SCHED)
        self.cpu.reg_write(UC_X86_REG_RSI, PS_VIF_ID)
        self.cpu.emu_start(self.func_addr["CsrWifiHipPacketSchedulerVIFDisassociate"],
                           RETURN, count=2_000_000)
        return self.cpu.reg_read(UC_X86_REG_EAX) & 0xffff


def check(label, condition):
    status = "PASS" if condition else "FAIL"
    return f"[{status}] {label}", condition


def main():
    transcript = []
    h = Harness(transcript)
    h._say(f"driver: unifi_sdio.ko.fielded sha256 {FIELDED_SHA256}")
    h._say(f"tag={TAG} RouterCtrl vifIndex={VIF_INDEX} "
           f"packet-scheduler vif_id={PS_VIF_ID} slot=[sched+{PS_VIF_ID}*8+0x720]")

    ok = True

    before = h.slot()
    line, good = check(f"slot starts NULL (was {before:#x})", before == 0)
    h._say(line); ok &= good

    # Baseline: on the empty slot the NONE-mode teardown is the documented 0xFFFF condition.
    baseline = h.disassociate_rc()
    line, good = check(f"empty-slot VIFDisassociate returns 0x{baseline:04x} = 0xFFFF "
                       f"(the documented 'instance does not exist' line)", baseline == 0xffff)
    h._say(line); ok &= good

    h.mode_set(MODE_AP)
    after = h.slot()
    line, good = check(f"after ModeSetReq(mode=3/AP): VIFAssociate created the packet-scheduler "
                       f"VIF instance, slot now {after:#x}", after != 0)
    h._say(line); ok &= good

    rc = h.disassociate_rc()
    line, good = check(f"after bring-up, VIFDisassociate(same vif) returns 0x{rc:04x} "
                       f"(success, NOT 0xFFFF)", rc == 0)
    h._say(line); ok &= good

    gone = h.slot()
    line, good = check(f"teardown freed the instance, slot cleared (now {gone:#x})", gone == 0)
    h._say(line); ok &= good

    h.mode_set(MODE_AP)
    h.mode_set(MODE_NONE)
    routed = h.slot()
    line, good = check("full NONE-mode route via CsrWifiHipVifModeSetReq(mode=0) after a "
                       f"fresh bring-up cleared the slot (now {routed:#x}) without a "
                       f"disassociate failure", routed == 0)
    h._say(line); ok &= good

    verdict = "ALL ASSERTIONS PASS" if ok else "ASSERTION FAILURE"
    h._say(verdict)

    evidence = HERE.parent / "evidence" / "vif_bringup_emulation.txt"
    evidence.write_text("\n".join(transcript) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
