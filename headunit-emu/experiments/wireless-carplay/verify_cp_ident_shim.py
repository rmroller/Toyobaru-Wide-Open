"""Unicorn bench for the gr86_cp_ident_shim LD_PRELOAD identification shim (no hardware).

Maps the built shim plus the stock libipod-iap2-interface/session/linklayer/dlt_logging
libraries into one emulated address space (shim at SHIM_BASE, stock libs at their prelinked
p_vaddrs) and drives the shim's iAP2ServiceDeviceDiscovered with a stock-shaped Bluetooth
discovery fixture. GOT cells for undefined symbols are redirected to named Python stubs; a
call whose name resolves in a mapped stock lib jumps into the real code (reg_write RIP),
everything else is a stub (libc via a tracked allocator with 0xDD poison, send capture per
seqpacket record, canned /dev/shm marker files, dlsym serving mapped-lib addresses).
Assertions (a)-(f) per .agents/tasks/iap2-identification-shim/plan.md Work Item 4.
usage: verify_cp_ident_shim.py [--shim PATH] [--build]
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
from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_R9, UC_X86_REG_RAX, UC_X86_REG_RCX,
                               UC_X86_REG_RDI, UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSI,
                               UC_X86_REG_RSP)

from verify_csr_eir_trigger import HEAP_BASE, PAGE, RETURN, SCRATCH, STACK, Harness
from verify_identification import TEST_ADDRESS

ROOT = Path(__file__).resolve().parents[3]
LIBDIR = ROOT / "local-files/local-data/wireless-plan-extract/rootfs/lib64"
STOCK_LIBS = ("libipod-iap2-interface.so", "libipod-iap2-session.so",
              "libipod-iap2-linklayer.so", "libipod-iap2-dlt_logging.so",
              "libipod-iap2-transport.so", "libipod-iap2_bluetooth_plugin.so",
              "libipod-iap2_over_carplay_plugin.so", "libipod-iap2_usb_host_mode_plugin.so",
              "libipod-iap2_usb_device_mode_plugin.so", "libcarplay-test-iap2-session.so")
SRC = Path(__file__).with_name("gr86_cp_ident_shim.c")
VERSION_SCRIPT = Path(__file__).with_name("gr86_cp_ident_shim.map")
DEFAULT_SHIM = ROOT / "local-files/local-data/build-cp-ident-shim/gr86_cp_ident_shim.so"
ZIG = ROOT / "local-files/local-data/tools/cross/ziglang/zig.exe"
SHIM_BASE, STUBS = 0x50000000, 0x51000000
DECODE_TOP = STACK - 0x8000
POISON = 0xDD
AP_PROFILE = "/dev/shm/gr86-install/ap-profile.json"
READY_MARKER = "/dev/shm/gr86-ap-answerer.ready"
FNV_OFFSET, FNV_PRIME = 1469598103934665603, 1099511628211
PID, GENERATION = 4242, 7
PROFILE = b'{"ssid":"GR86BenchAP","passphrase":"benchpass123","channel":6}'
STOCK_SENT = (0x4E01, 0xFFFB, 0xA101)
STOCK_RECEIVED = (0xFFFA, 0xFFFC, 0xA100, 0xA102)
# Same recv* map as verify_identification_response.py (guest-side, not importable here).
ACCESSORY_RECEIVERS = {
    0x83: "recvAccessoryIdentification", 0x84: "recvMessageSentByApplication",
    0x85: "recvCallbacksExpectedFromDevice", 0x86: "recvSupportedLanguages",
    0x87: "recvSupportediOSAppInfo", 0x88: "recvSupportedAudioRates",
    0x8b: "recvBluetoothTransport", 0x8c: "recvWirelessCarPlayTransport",
    0x8d: "recvUSBHIDInformation", 0x8e: "recvUSBHostHIDInformation",
    0x8f: "recvBluetoothHIDInformation", 0x90: "recvVehicleInformation",
    0x91: "recvRouteGuidanceDisplay", 0x92: "recvVehicleStatus", 0x93: "recvLocationInformation",
}
WIRELESS_COMPONENT = {0: [b"\x03\x00"], 1: [b"Wireless CarPlay Transport\x00"], 2: [b""], 4: [b""]}


def fnv1a64(data):
    h = FNV_OFFSET
    for b in data:
        h = ((h ^ b) * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF
    return h


def s32(v):
    v &= 0xFFFFFFFF
    return v - 2 ** 32 if v >= 2 ** 31 else v


def id_fields(packet):
    offset, result = 0, {}
    while offset < len(packet):
        size, key = struct.unpack_from(">HH", packet, offset)
        if size < 4 or size > len(packet) - offset:
            raise ValueError("invalid identification field length")
        result.setdefault(key, []).append(packet[offset + 4:offset + size])
        offset += size
    return result


def spans_of(elf, base=0):
    spans = sorted(((s.header.p_vaddr & ~(PAGE - 1), (s.header.p_vaddr + s.header.p_memsz + PAGE - 1) & ~(PAGE - 1))
                    for s in elf.iter_segments() if s.header.p_type == "PT_LOAD"))
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return [(base + lo, hi - lo) for lo, hi in merged]


class IdentHarness(Harness):
    """Harness with the four stock iAP2 libs at their prelinked bases, named-stub GOT
    redirection, a tracked allocator and a canned /dev/shm marker filesystem."""

    def __init__(self):
        self.live, self.freed, self.errors, self.frees = {}, {}, [], []
        self.sends, self.real_calls, self.fake_orig_calls = [], [], []
        self.files, self.open_fds, self.alive_pids = {}, {}, set()
        self.dlsym_override, self.shim_allocs, self.fixture_ranges = {}, 0, []
        self.symbols, self.stub_addrs, self.obj_cells = {}, {}, {}
        self.shim_lo, self.shim_hi = 0, 0
        self.fake_calc_calls = 0
        self.next_fd = 100
        super().__init__()
        self.cpu.mem_map(HEAP_BASE + 0x100000, 0x100000)
        self.cpu.mem_map(STUBS, 0x8000)
        self.py_stubs = self._stub_table()
        elfs = []
        for name in STOCK_LIBS:
            elfs.append(self._map_stock(LIBDIR / name))
        for elf, ds in elfs:
            self._relocate(elf, ds)
        self.names.update({v: k for k, v in self.symbols.items()})
        self.cpu.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=HEAP_BASE, end=HEAP_BASE + 0x200000 - 1)
        self.cpu.hook_add(UC_HOOK_CODE, self._on_real_entry,
                          begin=self.symbols["iAP2ServiceDeviceDiscovered"],
                          end=self.symbols["iAP2ServiceDeviceDiscovered"])

    # ---- memory helpers ----

    def alloc(self, n):
        a = super().alloc(n)
        self.live[a] = n
        return a

    def u64(self, a):
        return struct.unpack("<Q", self.rd(a, 8))[0]

    def u16(self, a):
        return struct.unpack("<H", self.rd(a, 2))[0]

    def w64(self, a, v):
        self.cpu.mem_write(a, struct.pack("<Q", v))

    def w32(self, a, v):
        self.cpu.mem_write(a, struct.pack("<I", v))

    def w16(self, a, v):
        self.cpu.mem_write(a, struct.pack("<H", v))

    def cstr(self, a, limit=4096):
        out = b""
        while len(out) < limit and self.rd(a + len(out), 1) != b"\0":
            out += self.rd(a + len(out), 1)
        return out.decode("utf-8", "replace")

    def ret(self, uc, value=0):
        r = struct.unpack("<Q", uc.mem_read(uc.reg_read(UC_X86_REG_RSP), 8))[0]
        uc.reg_write(UC_X86_REG_RSP, uc.reg_read(UC_X86_REG_RSP) + 8)
        uc.reg_write(UC_X86_REG_RAX, value & (2 ** 64 - 1))
        uc.reg_write(UC_X86_REG_RIP, r)

    def release(self, ptr, who):
        if not ptr:
            return
        for base, size in self.fixture_ranges:
            if base <= ptr < base + size:
                self.errors.append(f"free of fixture/borrowed pointer {ptr:#x} ({who})")
                return
        if ptr in self.live:
            n = self.live.pop(ptr)
            self.freed[ptr] = n
            self.cpu.mem_write(ptr, bytes([POISON]) * n)
            self.frees.append((ptr, n, who))
        elif ptr in self.freed:
            self.errors.append(f"double free {ptr:#x} ({who})")
        else:
            self.errors.append(f"free of unknown pointer {ptr:#x} ({who})")

    def _on_read(self, uc, access, address, size, value, data):
        for base, n in self.freed.items():
            if base <= address < base + n:
                self.errors.append(f"read of freed memory {address:#x} (+{size}) rip={uc.reg_read(UC_X86_REG_RIP):#x}")
                return

    def _on_real_entry(self, uc, address, size, data):
        self.real_calls.append((uc.reg_read(UC_X86_REG_RDI), uc.reg_read(UC_X86_REG_RSI)))

    # ---- library mapping ----

    def _map_stock(self, path):
        elf = ELFFile(io.BytesIO(Path(path).read_bytes()))
        ds = elf.get_section_by_name(".dynsym")
        for s in ds.iter_symbols():
            if s.name and s["st_shndx"] != "SHN_UNDEF" and s["st_value"]:
                self.symbols.setdefault(s.name, s["st_value"])
        for lo, size in spans_of(elf):
            self.cpu.mem_map(lo, size)
        for s in elf.iter_segments():
            if s.header.p_type == "PT_LOAD":
                self.cpu.mem_write(s.header.p_vaddr, s.data())
        return elf, ds

    def _relocate(self, elf, ds):
        """Resolve every GOT cell: local/cross-lib definitions to their real addresses,
        undefined functions to named Python stubs, undefined data to scratch cells."""
        for secname in (".rela.plt", ".rela.dyn"):
            sec = elf.get_section_by_name(secname)
            if not sec:
                continue
            for r in sec.iter_relocations():
                t = r["r_info_type"]
                if t == 8:
                    self.w64(r["r_offset"], r["r_addend"] & (2 ** 64 - 1))
                    continue
                if t not in (1, 6, 7):
                    continue
                sym = ds.get_symbol(r["r_info_sym"])
                name, defined = sym.name, sym["st_shndx"] != "SHN_UNDEF" and sym["st_value"]
                if defined:
                    val = sym["st_value"]
                elif name in self.symbols:
                    val = self.symbols[name]
                elif sym["st_info"]["bind"] == "STB_WEAK":
                    val = 0
                elif sym["st_info"]["type"] == "STT_OBJECT":
                    val = self._obj_cell(name)
                else:
                    val = self._stub_addr(name)
                if t == 1:
                    val += r["r_addend"]
                self.w64(r["r_offset"], val & (2 ** 64 - 1))

    def _obj_cell(self, name):
        if name not in self.obj_cells:
            self.obj_cells[name] = SCRATCH + 0x90000 + 0x10 * len(self.obj_cells)
        return self.obj_cells[name]

    def _stub_addr(self, name):
        if name not in self.stub_addrs:
            addr = STUBS + 0x10 * len(self.stub_addrs)
            self.stub_addrs[name] = addr
            self.cpu.hook_add(UC_HOOK_CODE, self._dispatch(name), begin=addr, end=addr)
        return self.stub_addrs[name]

    def map_shim(self, path):
        """The built shim at SHIM_BASE (ShimImage pattern): PT_LOAD + RELATIVE relocs,
        PLT/GOT imports redirected to the named-stub dispatcher."""
        elf = ELFFile(io.BytesIO(Path(path).read_bytes()))
        ds = elf.get_section_by_name(".dynsym")
        sym = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols() if s.name}
        self.shim_sym = {k: SHIM_BASE + v for k, v in sym.items()}
        self.shim_entry = self.shim_sym["iAP2ServiceDeviceDiscovered"]
        hi = 0
        for lo, size in spans_of(elf, SHIM_BASE):
            self.cpu.mem_map(lo, size)
            hi = max(hi, lo + size)
        self.shim_lo, self.shim_hi = SHIM_BASE, hi
        for s in elf.iter_segments():
            if s.header.p_type == "PT_LOAD":
                self.cpu.mem_write(SHIM_BASE + s.header.p_vaddr, s.data())
        for r in elf.get_section_by_name(".rela.dyn").iter_relocations():
            t = r["r_info_type"]
            if t == 8:
                self.w64(SHIM_BASE + r["r_offset"], SHIM_BASE + r["r_addend"])
            elif t == 6:
                s = ds.get_symbol(r["r_info_sym"])
                if s["st_shndx"] != "SHN_UNDEF" and s["st_value"]:
                    val = SHIM_BASE + s["st_value"]
                elif s["st_info"]["bind"] == "STB_WEAK":
                    val = 0
                elif s["st_info"]["type"] == "STT_OBJECT":
                    val = self._obj_cell(s.name)
                else:
                    val = self._stub_addr(s.name)
                self.w64(SHIM_BASE + r["r_offset"], val)
        for r in elf.get_section_by_name(".rela.plt").iter_relocations():
            self.w64(SHIM_BASE + r["r_offset"], self._stub_addr(ds.get_symbol(r["r_info_sym"]).name))
        self.names.update({v: "shim!" + k for k, v in self.shim_sym.items()})

    # ---- dispatch ----

    def _plt_hook(self, name):
        return self._dispatch(name)

    def _dispatch(self, name):
        def hook(uc, address, size, data):
            fn = getattr(self, "py_stubs", {}).get(name)
            if fn:
                return fn(uc)
            if name in self.symbols:
                return uc.reg_write(UC_X86_REG_RIP, self.symbols[name])
            raise AssertionError("unexpected external " + name)
        return hook

    def _caller(self, uc):
        return struct.unpack("<Q", uc.mem_read(uc.reg_read(UC_X86_REG_RSP), 8))[0]

    def _note_alloc(self, uc):
        if self.shim_lo <= self._caller(uc) < self.shim_hi:
            self.shim_allocs += 1

    def _stub_table(self):
        noarg0 = ["close", "fclose", "openlog", "closelog", "pthread_mutex_lock", "pthread_mutex_unlock",
                  "pthread_key_create", "iPodDltLog", "iPodDltConvertAndLog", "PluginLogf", "PluginLog",
                  "__cxa_atexit", "__cxa_finalize",
                  "_ITM_registerTMCloneTable", "_ITM_deregisterTMCloneTable", "_Jv_RegisterClasses", "fputs"]
        table = {name: (lambda uc: self.ret(uc, 0)) for name in noarg0}
        table.update({
            "malloc": self._s_malloc, "calloc": self._s_calloc, "realloc": self._s_realloc, "free": self._s_free,
            "_Znwm": self._s_malloc, "_ZdlPv": self._s_free,
            "memcpy": self._s_memcpy, "memmove": self._s_memcpy, "memset": self._s_memset,
            "memcmp": self._s_memcmp, "memchr": self._s_memchr,
            "strlen": self._s_strlen, "strnlen": self._s_strnlen, "strcmp": self._s_strcmp,
            "strncmp": self._s_strncmp, "strcasecmp": self._s_strcasecmp, "strchr": self._s_strchr,
            "strstr": self._s_strstr, "strcspn": self._s_strcspn, "strcpy": self._s_strcpy,
            "strncpy": self._s_strncpy, "strncat": self._s_strncat, "strdup": self._s_strdup,
            "strndup": self._s_strndup, "__strndup": self._s_strndup,
            "strerror": lambda uc: self.ret(uc, self.put(b"error\0")),
            "strtoul": self._s_strtoul, "snprintf": self._s_snprintf, "__isoc99_sscanf": self._s_sscanf,
            "send": self._s_send, "socket": lambda uc: self.ret(uc, -1), "connect": lambda uc: self.ret(uc, -1),
            "recv": lambda uc: self.ret(uc, -1), "read": self._s_read, "open": self._s_open,
            "fopen": self._s_fopen, "fgets": self._s_fgets,
            "kill": self._s_kill, "getpid": lambda uc: self.ret(uc, PID), "dlsym": self._s_dlsym,
            "__errno_location": lambda uc: self.ret(uc, self._obj_cell("errno")),
            "gettimeofday": self._s_gettimeofday, "time": lambda uc: self.ret(uc, 0),
            "rand": lambda uc: self.ret(uc, 1), "localtime": lambda uc: self.ret(uc, self._obj_cell("tm")),
            "strftime": lambda uc: self.ret(uc, 0), "timerfd_create": lambda uc: self.ret(uc, -1),
            "timerfd_settime": lambda uc: self.ret(uc, -1), "fprintf": lambda uc: self.ret(uc, 0),
            "__xstat": lambda uc: self.ret(uc, -1), "__lxstat": lambda uc: self.ret(uc, -1),
            "__fxstat": lambda uc: self.ret(uc, -1), "stat": lambda uc: self.ret(uc, -1),
            "lstat": lambda uc: self.ret(uc, -1), "fstat": lambda uc: self.ret(uc, -1),
            "access": lambda uc: self.ret(uc, -1), "ioctl": lambda uc: self.ret(uc, -1),
            "abort": self._s_abort, "__assert_fail": self._s_assert_fail, "__stack_chk_fail": self._s_abort,
            "_Unwind_Resume": self._s_abort, "__cxa_begin_catch": self._s_abort,
            "__cxa_end_catch": self._s_abort, "__cxa_rethrow": self._s_abort,
            "__gxx_personality_v0": self._s_abort, "_ZSt19__throw_logic_error": self._s_abort,
            "_ZSt20__throw_system_error": self._s_abort,
        })
        return table

    def _s_malloc(self, uc):
        self._note_alloc(uc)
        n = uc.reg_read(UC_X86_REG_RDI)
        return self.ret(uc, self.alloc(max(n, 1)))

    def _s_calloc(self, uc):
        self._note_alloc(uc)
        n = uc.reg_read(UC_X86_REG_RDI) * uc.reg_read(UC_X86_REG_RSI)
        a = self.alloc(max(n, 1))
        self.cpu.mem_write(a, bytes(n))
        return self.ret(uc, a)

    def _s_realloc(self, uc):
        self._note_alloc(uc)
        ptr, n = uc.reg_read(UC_X86_REG_RDI), uc.reg_read(UC_X86_REG_RSI)
        if not ptr:
            return self.ret(uc, self.alloc(max(n, 1)))
        a = self.alloc(max(n, 1))
        old = self.live.get(ptr, 0)
        self.cpu.mem_write(a, self.rd(ptr, min(old, n)))
        self.release(ptr, "realloc")
        return self.ret(uc, a)

    def _s_free(self, uc):
        self.release(uc.reg_read(UC_X86_REG_RDI), "free")
        return self.ret(uc, 0)

    def _s_memcpy(self, uc):
        d, s, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        if n:
            self.cpu.mem_write(d, self.rd(s, n))
        return self.ret(uc, d)

    def _s_memset(self, uc):
        d, c, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        if n:
            self.cpu.mem_write(d, bytes([c & 0xFF]) * n)
        return self.ret(uc, d)

    def _s_memcmp(self, uc):
        a, b, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        x, y = self.rd(a, n), self.rd(b, n)
        return self.ret(uc, (x > y) - (x < y))

    def _s_memchr(self, uc):
        s, c, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        i = self.rd(s, n).find(bytes([c & 0xFF]))
        return self.ret(uc, 0 if i < 0 else s + i)

    def _s_strlen(self, uc):
        return self.ret(uc, len(self.cstr(uc.reg_read(UC_X86_REG_RDI))))

    def _s_strnlen(self, uc):
        s, n = uc.reg_read(UC_X86_REG_RDI), uc.reg_read(UC_X86_REG_RSI)
        return self.ret(uc, min(len(self.cstr(s, n)), n))

    def _s_strcmp(self, uc):
        x, y = self.cstr(uc.reg_read(UC_X86_REG_RDI)), self.cstr(uc.reg_read(UC_X86_REG_RSI))
        return self.ret(uc, (x > y) - (x < y))

    def _s_strncmp(self, uc):
        n = uc.reg_read(UC_X86_REG_RDX)
        x, y = self.cstr(uc.reg_read(UC_X86_REG_RDI), n), self.cstr(uc.reg_read(UC_X86_REG_RSI), n)
        return self.ret(uc, (x > y) - (x < y))

    def _s_strcasecmp(self, uc):
        x = self.cstr(uc.reg_read(UC_X86_REG_RDI)).lower()
        y = self.cstr(uc.reg_read(UC_X86_REG_RSI)).lower()
        return self.ret(uc, (x > y) - (x < y))

    def _s_strchr(self, uc):
        s, c = uc.reg_read(UC_X86_REG_RDI), uc.reg_read(UC_X86_REG_RSI) & 0xFF
        text = self.cstr(s)
        i = len(text) if c == 0 else text.find(chr(c))
        return self.ret(uc, 0 if i < 0 else s + i)

    def _s_strstr(self, uc):
        hay = self.cstr(uc.reg_read(UC_X86_REG_RDI))
        i = hay.find(self.cstr(uc.reg_read(UC_X86_REG_RSI)))
        return self.ret(uc, 0 if i < 0 else uc.reg_read(UC_X86_REG_RDI) + i)

    def _s_strcspn(self, uc):
        s = self.cstr(uc.reg_read(UC_X86_REG_RDI))
        rej = set(self.cstr(uc.reg_read(UC_X86_REG_RSI)))
        n = 0
        while n < len(s) and s[n] not in rej:
            n += 1
        return self.ret(uc, n)

    def _s_strcpy(self, uc):
        d, s = uc.reg_read(UC_X86_REG_RDI), uc.reg_read(UC_X86_REG_RSI)
        self.cpu.mem_write(d, self.cstr(s).encode() + b"\0")
        return self.ret(uc, d)

    def _s_strncpy(self, uc):
        d, s, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        data = self.cstr(s, n).encode()[:n]
        self.cpu.mem_write(d, data + bytes(n - len(data)))
        return self.ret(uc, d)

    def _s_strncat(self, uc):
        d, s, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        cur = self.cstr(d)
        self.cpu.mem_write(d + len(cur), self.cstr(s, n).encode()[:n] + b"\0")
        return self.ret(uc, d)

    def _s_strdup(self, uc):
        data = self.cstr(uc.reg_read(UC_X86_REG_RDI)).encode() + b"\0"
        return self.ret(uc, self.put(data))

    def _s_strndup(self, uc):
        s, n = uc.reg_read(UC_X86_REG_RDI), uc.reg_read(UC_X86_REG_RSI)
        return self.ret(uc, self.put(self.cstr(s, n).encode() + b"\0"))

    def _s_strtoul(self, uc):
        s, endp, base = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        text = self.cstr(s)
        i = 0
        while i < len(text) and text[i] in " \t\n":
            i += 1
        m = re.match(r"[0-9a-fA-Fx]+" if base == 16 else r"\d+", text[i:])
        digits = m.group() if m else ""
        val = int(digits, base) if digits else 0
        if endp:
            self.w64(endp, s + i + (len(digits) if digits else 0))
        return self.ret(uc, val)

    def _s_snprintf(self, uc):
        buf, n, fmt = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        fmt = self.cstr(fmt)
        rsp = uc.reg_read(UC_X86_REG_RSP)
        varargs = [uc.reg_read(r) for r in (UC_X86_REG_RCX, UC_X86_REG_R8, UC_X86_REG_R9)]
        varargs += [struct.unpack("<Q", self.rd(rsp + 8 + 8 * i, 8))[0] for i in range(4)]
        args, it = [], iter(varargs)
        for spec in re.findall(r"%[-0-9.]*[a-z]", fmt):
            v = next(it)
            args.append(self.cstr(v) if spec.endswith("s") else v & 0xFFFFFFFF)
        text = (fmt.replace("%u", "%d") % tuple(args)).encode()[:n - 1] + b"\0"
        self.cpu.mem_write(buf, text)
        return self.ret(uc, len(text) - 1)

    def _s_sscanf(self, uc):
        s, fmt = self.cstr(uc.reg_read(UC_X86_REG_RDI)), self.cstr(uc.reg_read(UC_X86_REG_RSI))
        argptrs = [uc.reg_read(r) for r in (UC_X86_REG_RDX, UC_X86_REG_RCX, UC_X86_REG_R8, UC_X86_REG_R9)]
        pos = n = ai = i = 0
        while i < len(fmt):
            if fmt[i].isspace():
                while pos < len(s) and s[pos].isspace():
                    pos += 1
                i += 1
                continue
            if fmt[i] != "%":
                if pos >= len(s) or s[pos] != fmt[i]:
                    break
                pos += 1
                i += 1
                continue
            j = i + 1
            while fmt[j] == "l":
                j += 1
            wide = j > i + 1
            if fmt[j] not in "udi":
                break
            while pos < len(s) and s[pos].isspace():
                pos += 1
            m = re.match(r"\d+", s[pos:])
            if not m:
                break
            pos += len(m.group())
            if ai < len(argptrs):
                (self.w64 if wide else self.w32)(argptrs[ai], int(m.group()))
            ai += 1
            n += 1
            i = j + 1
        return self.ret(uc, n)

    def _s_send(self, uc):
        fd, buf, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        self.sends.append(self.rd(buf, n))
        return self.ret(uc, n)

    def _s_open(self, uc):
        path = self.cstr(uc.reg_read(UC_X86_REG_RDI))
        if path not in self.files:
            return self.ret(uc, -1)
        fd = self.next_fd
        self.next_fd += 1
        self.open_fds[fd] = [self.files[path], 0]
        return self.ret(uc, fd)

    def _s_read(self, uc):
        fd, buf, n = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        if fd not in self.open_fds:
            return self.ret(uc, -1)
        data, pos = self.open_fds[fd]
        chunk = data[pos:pos + n]
        self.open_fds[fd][1] = pos + len(chunk)
        if chunk:
            self.cpu.mem_write(buf, chunk)
        return self.ret(uc, len(chunk))

    def _s_fopen(self, uc):
        return self._s_open(uc)

    def _s_fgets(self, uc):
        buf, n, fd = (uc.reg_read(r) for r in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX))
        if fd not in self.open_fds:
            return self.ret(uc, 0)
        data, pos = self.open_fds[fd]
        line = data[pos:pos + n - 1]
        eol = line.find(b"\n")
        if eol >= 0:
            line = line[:eol + 1]
        if not line:
            return self.ret(uc, 0)
        self.open_fds[fd][1] = pos + len(line)
        self.cpu.mem_write(buf, line + b"\0")
        return self.ret(uc, buf)

    def _s_kill(self, uc):
        return self.ret(uc, 0 if uc.reg_read(UC_X86_REG_RDI) in self.alive_pids else -1)

    def _s_dlsym(self, uc):
        name = self.cstr(uc.reg_read(UC_X86_REG_RSI))
        if name in self.dlsym_override:
            return self.ret(uc, self.dlsym_override[name])
        return self.ret(uc, self.symbols.get(name, 0))

    def _s_gettimeofday(self, uc):
        tv = uc.reg_read(UC_X86_REG_RDI)
        if tv:
            self.cpu.mem_write(tv, bytes(16))
        return self.ret(uc, 0)

    def _s_abort(self, uc):
        raise AssertionError(f"fatal stub reached at rip={uc.reg_read(UC_X86_REG_RIP):#x}")

    def _s_assert_fail(self, uc):
        raise AssertionError("stock __assert_fail: " + self.cstr(uc.reg_read(UC_X86_REG_RDI)))

    # ---- bench plumbing ----

    def call(self, func, rdi=0, rsi=0, rdx=0, rcx=0, count=200000, top=STACK):
        c = self.cpu
        c.mem_write(top - 8, struct.pack("<Q", RETURN))
        c.reg_write(UC_X86_REG_RSP, top - 8)
        for r, v in zip((UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX), (rdi, rsi, rdx, rcx)):
            c.reg_write(r, v)
        try:
            c.emu_start(func, RETURN, count=count)
        except Exception:
            from verify_csr_eir_trigger import h_name
            print("emulation fault at", hex(c.reg_read(UC_X86_REG_RIP)), h_name(self, c.reg_read(UC_X86_REG_RIP)))
            raise
        assert c.reg_read(UC_X86_REG_RIP) == RETURN, hex(c.reg_read(UC_X86_REG_RIP))
        return c.reg_read(UC_X86_REG_RAX)

    def fixture(self):
        """Factory-built discovery params (the verify_identification_response.py construction):
        iap2u_InitParameter_Init embeds config@+0x288/accessory@+0x148/callbacks/extension in one
        0x500 buffer, then the stock-list overrides and no-wireless profile are applied exactly
        like the guest trial. BT component identifier derives from TEST_ADDRESS (first u16 LE
        0x0002 != 0x0300)."""
        params = self.alloc(0x500)
        namep = self.put(b"GR86Bench\0")
        top = STACK - 0x100
        self.cpu.mem_write(top, struct.pack("<Q", int.from_bytes(TEST_ADDRESS, "little")))
        self.cpu.mem_write(top + 8, struct.pack("<Q", 4))
        self.cpu.mem_write(top + 0x10, struct.pack("<Q", namep))
        self.call(self.symbols["iap2u_InitParameter_Init"], rdi=params, count=10000000, top=top)
        config, acc = self.u64(params + 0x110), self.u64(params + 0x118)
        self.w32(config + 8, 4)
        sent, received = self.put(struct.pack("<3H", *STOCK_SENT)), self.put(struct.pack("<4H", *STOCK_RECEIVED))
        self.w64(acc + 0x30, sent), self.w16(acc + 0x38, 6)
        self.w64(acc + 0x40, received), self.w16(acc + 0x48, 8)
        self.w64(acc + 0x118, 0), self.w16(acc + 0x120, 0)  # baseline profile: no wireless component
        comp = self.u64(acc + 0x108)
        assert comp and self.u16(acc + 0x110) == 1, "factory BT component missing"
        ident = self.u64(comp + 0x10)
        # The factory test lib zeroes the identifier sub-field; the production builder derives
        # it from the BD_ADDR (plan decision (d)), so mirror production with the fixture address.
        self.cpu.mem_write(ident, TEST_ADDRESS + b"\0\0")
        assert self.u16(comp + 0x18) == 1 and self.u16(ident) == 0x0002, "unexpected BT identifier"
        self.fixture_ranges = [(params, 0x500), (sent, 6), (received, 8), (namep, 10)]
        ctx = self.alloc(4)
        self.w32(ctx, 3)
        return ctx, params, ident

    def serve_markers(self):
        marker = f"1 {PID} {GENERATION} {fnv1a64(PROFILE)}\n".encode()
        self.files = {AP_PROFILE: PROFILE, READY_MARKER: marker}
        self.alive_pids = {PID}

    def decode(self, records, params):
        """Stock recv* decode of every captured record, then the session-lib re-encode
        (verify_identification_response.py encode()): the decoded config/info replace the
        factory params' pointers, callbacks/extension tables stay factory-built."""
        config, info = self.alloc(0x90), self.alloc(0x140)
        for rec in records:
            kind = struct.unpack_from("<I", rec)[0]
            if kind == 0x94:
                continue
            name, dest = ("recvAccessoryConfiguration", config) if kind == 0x82 else (ACCESSORY_RECEIVERS[kind], info)
            r = self.call(self.symbols[name], rdi=self.put(rec), rsi=dest, count=10000000, top=DECODE_TOP)
            assert s32(r) >= 0, f"{name} returned {s32(r)}"
        keep = (self.u64(params + 0x110), self.u64(params + 0x118))
        self.w64(params + 0x110, config), self.w64(params + 0x118, info)
        device = self.call(self.symbols["iAP2InitDeviceStructureService"], rdi=params, count=10000000, top=DECODE_TOP)
        assert device, "iAP2InitDeviceStructureService failed"
        response, sizep, writtenp = self.alloc(0x1B0), self.alloc(2), self.alloc(2)
        r = self.call(self.symbols["iAP2GenerateiAP2StartIdentificationResponse"], rdi=device, rsi=response,
                      count=10000000, top=DECODE_TOP)
        assert s32(r) >= 0, f"generate returned {s32(r)}"
        r = self.call(self.symbols["iAP2CalcLengthiAP2IdentificationInformationParameter"], rdi=response, rsi=sizep,
                      count=10000000, top=DECODE_TOP)
        assert s32(r) >= 0 and self.u16(sizep), "calc length failed"
        out = self.alloc(self.u16(sizep))
        r = self.call(self.symbols["iAP2FillMsgBufiAP2IdentificationInformationParameter"], rdi=out, rsi=response,
                      rdx=writtenp, count=10000000, top=DECODE_TOP)
        assert s32(r) >= 0 and self.u16(writtenp) == self.u16(sizep), "fill failed"
        self.call(self.symbols["iAP2DeInitDeviceStructure"], rdi=device, count=10000000, top=DECODE_TOP)
        self.w64(params + 0x110, keep[0]), self.w64(params + 0x118, keep[1])
        return id_fields(self.rd(out, self.u16(sizep)))


def u16list(raw):
    return struct.unpack(">{}H".format(len(raw) // 2), raw)


def kinds_of(records):
    return [struct.unpack_from("<I", rec)[0] for rec in records]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shim", default=str(DEFAULT_SHIM))
    ap.add_argument("--build", action="store_true", help="rebuild the shim with zig cc first")
    args = ap.parse_args()
    if args.build or not Path(args.shim).exists():
        Path(args.shim).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(ZIG), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2", "-fPIC", "-shared",
                        "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
                        "-Wl,--version-script=" + str(VERSION_SCRIPT), str(SRC), "-o", args.shim, "-ldl"],
                       check=True, cwd=ROOT)
    h = IdentHarness()
    h.map_shim(args.shim)
    results = []

    # Stock-only baseline: the real interface function on the fixture, no shim.
    ctx, params, ident = h.fixture()
    h.sends, h.real_calls = [], []
    base_ret = s32(h.call(h.symbols["iAP2ServiceDeviceDiscovered"], rdi=ctx, rsi=params, count=10000000))
    base_sends = list(h.sends)
    base_kinds = kinds_of(base_sends)
    assert 0x8B in base_kinds and 0x8C not in base_kinds, f"unexpected baseline kinds {base_kinds!r}"

    # (a) not-ready pass-through: no marker files, no live answerer pid.
    h.files, h.alive_pids = {}, set()
    h.sends, h.real_calls = [], []
    ret_a = s32(h.call(h.shim_entry, rdi=ctx, rsi=params, count=10000000))
    fields_a = h.decode(h.sends, params)
    results.append(("(a) not-ready: the real sender received the original fixture record",
                    h.real_calls == [(ctx, params)]))
    results.append(("(a) not-ready: records byte-identical to the stock baseline (0x8b, no 0x8c)",
                    h.sends == base_sends and 0x8C not in kinds_of(h.sends)))
    results.append(("(a) not-ready: return value equals the stock baseline", ret_a == base_ret))

    # (b) ready path: markers served, exactly one 0x8c, stock decode/re-encode checks.
    h.serve_markers()
    h.sends, h.real_calls = [], []
    ret_b = s32(h.call(h.shim_entry, rdi=ctx, rsi=params, count=10000000))
    (real_ctx, view), = h.real_calls or [(0, 0)]
    acc2 = h.u64(view + 0x118) if view else 0
    comp2 = h.u64(acc2 + 0x118) if acc2 else 0
    wcount2 = h.u16(acc2 + 0x120) if acc2 else 0
    cells = [(view, 0x120), (acc2, 0x140), (comp2, 0x40)]
    if comp2:
        cells += [(h.u64(comp2 + 0x00), 2), (h.u64(comp2 + 0x10), 8), (h.u64(comp2 + 0x20), 1), (h.u64(comp2 + 0x30), 1)]
    lo, hi = min(a for a, _ in cells) - 0x1000, max(a + n for a, n in cells)
    h.cpu.mem_write(lo, bytes([POISON]) * (hi - lo))
    h.freed[lo] = hi - lo
    stack_hook = h.cpu.hook_add(UC_HOOK_MEM_READ, h._on_read, begin=STACK - 0x10000, end=STACK - 1)
    err_before = len(h.errors)
    fields_b = h.decode(h.sends, params)
    h.cpu.hook_del(stack_hook)
    poison_hits = h.errors[err_before:]
    del h.freed[lo]
    kinds_b = kinds_of(h.sends)
    results.append(("(b) ready: real sender received an extended stack view (wireless count 1), not the fixture",
                    view != 0 and view != params and wcount2 == 1 and comp2 != 0))
    results.append(("(b) ready: exactly one 0x8c record captured", kinds_b.count(0x8C) == 1))
    got24 = id_fields(fields_b[24][0]) if 24 in fields_b else None
    results.append(("(b) ready: field 24 WirelessCarPlayTransport matches the factory mode-4 component",
                    got24 == WIRELESS_COMPONENT))
    results.append(("(b) ready: field 6 gains 0x5703 and field 7 gains 0x5702/0x4e0d/0x4e0e in order",
                    u16list(fields_b[6][0]) == STOCK_SENT + (0x5703,) and
                    u16list(fields_b[7][0]) == STOCK_RECEIVED + (0x5702, 0x4E0D, 0x4E0E)))
    others_b = {k: v for k, v in fields_b.items() if k not in (6, 7, 24)}
    others_a = {k: v for k, v in fields_a.items() if k not in (6, 7, 24)}
    results.append(("(b) ready: all other identification fields byte-identical to (a)", others_b == others_a))

    # (c) memory safety.
    elf = ELFFile(io.BytesIO(Path(args.shim).read_bytes()))
    shim_undef = {s.name for s in elf.get_section_by_name(".dynsym").iter_symbols()
                  if s.name and s["st_shndx"] == "SHN_UNDEF"}
    results.append(("(c) zero allocations attributed to shim code across the run", h.shim_allocs == 0))
    results.append(("(c) no reads of the poisoned extended view after return", not poison_hits))
    for e in h.errors:
        print("   ERROR", e)
    results.append(("(c) no free of fixture/borrowed pointers, no double/unknown frees", not h.errors))
    results.append(("(c) shim dynsym imports contain no malloc/calloc/free/realloc",
                    not shim_undef & {"malloc", "calloc", "free", "realloc"}))

    # (d) construction-failure fallback: dlsym serves a CalcLength that returns nonzero.
    def _fake_calc(uc, address, size, data):
        h.fake_calc_calls += 1
        h.ret(uc, 1)
    fake_calc = STUBS + 0x10 * len(h.stub_addrs)
    h.stub_addrs["fake_calc_length"] = fake_calc
    h.cpu.hook_add(UC_HOOK_CODE, _fake_calc, begin=fake_calc, end=fake_calc)
    h.dlsym_override = {"iAP2CalcLengthiAP2WirelessCarPlayTransportComponent": fake_calc}
    h.sends, h.real_calls = [], []
    ret_d = s32(h.call(h.shim_entry, rdi=ctx, rsi=params, count=10000000))
    results.append(("(d) CalcLength failure falls back to one stock send, no 0x8c, return == baseline",
                    h.fake_calc_calls >= 1 and h.real_calls == [(ctx, params)] and
                    h.sends == base_sends and ret_d == base_ret))
    h.dlsym_override = {}

    # (e) no second send after a partial extended submission: fake original returns -1.
    def _fake_orig(uc, address, size, data):
        rsi = uc.reg_read(UC_X86_REG_RSI)
        acc = h.u64(rsi + 0x118)
        h.fake_orig_calls.append((rsi, acc, h.u64(acc + 0x118), h.u16(acc + 0x120)))
        h.ret(uc, -1)
    fake_orig = STUBS + 0x10 * len(h.stub_addrs)
    h.stub_addrs["fake_original"] = fake_orig
    h.cpu.hook_add(UC_HOOK_CODE, _fake_orig, begin=fake_orig, end=fake_orig)
    h.dlsym_override = {"iAP2ServiceDeviceDiscovered": fake_orig}
    h.sends, h.real_calls, h.fake_orig_calls = [], [], []
    ret_e = s32(h.call(h.shim_entry, rdi=ctx, rsi=params, count=10000000))
    results.append(("(e) failed extended send is not retried: one original call, extended view, no stock resend",
                    len(h.fake_orig_calls) == 1 and h.fake_orig_calls[0][2] != 0 and
                    h.fake_orig_calls[0][3] == 1 and not h.sends and not h.real_calls and ret_e == -1))
    h.dlsym_override = {}

    # (f) collision guard: the fixture BT identifier forced to 0x0300 fails closed to stock.
    original_ident = h.rd(ident, 6)
    h.cpu.mem_write(ident, b"\x00\x03" + original_ident[2:])
    h.sends, h.real_calls = [], []
    ret_f = s32(h.call(h.shim_entry, rdi=ctx, rsi=params, count=10000000))
    h.cpu.mem_write(ident, original_ident)
    # The patched identifier changes the 0x8b record bytes, so compare kinds, not bytes.
    results.append(("(f) wireless_id collision with the stock BT identifier fails closed to stock",
                    h.real_calls == [(ctx, params)] and 0x8C not in kinds_of(h.sends) and ret_f == base_ret))

    bad = 0
    for name, ok in results:
        print(("PASS " if ok else "FAIL ") + name)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} checks passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
