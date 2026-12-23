"""Exercise the v14 SoftAP configuration parser with synthetic WPA2 profiles."""
import hashlib
import io
import struct

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64
from unicorn.x86_const import (UC_X86_REG_GS_BASE, UC_X86_REG_RAX, UC_X86_REG_RDI,
                               UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP)

from verify_beacon import PAGE, ap_profile, from_image

DRIVER_HASH = "588a9fe31519ca41bb481a871ed90b71350569c4c1559e24ad0650d0ff89eafb"
FIXTURE, DEVICE, INPUT, STACK, RETURN = (0x100000, 0x101000, 0x102000, 0x104000, 0x105000)
STUBS = 0x106000


def decoder(module):
    elf = ELFFile(io.BytesIO(module))
    table = elf.get_section_by_name(".symtab")
    symbols = {s.name: s for s in table.iter_symbols()}
    cpu = Uc(UC_ARCH_X86, UC_MODE_64)
    cpu.mem_map(FIXTURE, 7 * PAGE)
    cpu.reg_write(UC_X86_REG_GS_BASE, FIXTURE)
    sections = {}
    address = 0x200000
    for name in (".text", ".rodata", ".rodata.str1.1"):
        data = elf.get_section_by_name(name).data()
        size = (len(data) + 2 * PAGE - 1) // PAGE * PAGE
        sections[name] = address
        cpu.mem_map(address, size)
        cpu.mem_write(address, data)
        address += size

    def cstring(pointer):
        return bytes(cpu.mem_read(pointer, 256)).split(b"\0", 1)[0]

    def kernel_call(emu, pc, size, name):
        left, right = emu.reg_read(UC_X86_REG_RDI), emu.reg_read(UC_X86_REG_RSI)
        result = 0
        if name == "strstr":
            index = cstring(left).find(cstring(right))
            result = left + index if index >= 0 else 0
        elif name in ("strncmp", "strcasecmp"):
            a, b = cstring(left), cstring(right)
            if name == "strncmp":
                n = emu.reg_read(UC_X86_REG_RDX)
                a, b = a[:n], b[:n]
            else:
                a, b = a.lower(), b.lower()
            result = (a > b) - (a < b)
        elif name == "strsep":
            result, = struct.unpack("<Q", emu.mem_read(left, 8))
            if result:
                separators = cstring(right)
                index = next((i for i, v in enumerate(cstring(result)) if v in separators), None)
                following = 0
                if index is not None:
                    following = result + index + 1
                    emu.mem_write(result + index, b"\0")
                emu.mem_write(left, struct.pack("<Q", following))
        elif name not in ("__fentry__", "CsrLogTextInfo2"):
            raise AssertionError("unexpected call on valid AP configuration path: " + name)
        emu.reg_write(UC_X86_REG_RAX, result & ((1 << 64) - 1))

    routines = [symbols[name] for name in ("store_ap_config_from_string", "decode_parameter_from_string")]
    stubs = {}
    for relocation in elf.get_section_by_name(".rela.text").iter_relocations():
        offset = relocation["r_offset"]
        if not any(s["st_value"] <= offset < s["st_value"] + s["st_size"] for s in routines):
            continue
        symbol = table.get_symbol(relocation["r_info_sym"])
        name = symbol.name
        if name == "CSR_WIFI_HIP_LOG_ID":
            target = FIXTURE + 128
        elif name:
            if name not in stubs:
                entry = STUBS + 16 * len(stubs)
                stubs[name] = entry
                cpu.mem_write(entry, b"\xc3")
                cpu.hook_add(UC_HOOK_CODE, kernel_call, name, begin=entry, end=entry)
            target = stubs[name]
        else:
            target = sections[elf.get_section(symbol["st_shndx"]).name] + symbol["st_value"]
        location = sections[".text"] + offset
        value = target + relocation["r_addend"]
        if relocation["r_info_type"] == 2:  # R_X86_64_PC32
            value -= location
        elif relocation["r_info_type"] != 11:  # R_X86_64_32S
            raise ValueError("unexpected v14 parser relocation")
        cpu.mem_write(location, struct.pack("<i", value))

    def parse(data):
        cpu.mem_write(DEVICE, bytes(PAGE))
        cpu.mem_write(INPUT, data + b"\0")
        cpu.mem_write(STACK - 8, struct.pack("<Q", RETURN))
        cpu.reg_write(UC_X86_REG_RSP, STACK - 8)
        cpu.reg_write(UC_X86_REG_RDI, DEVICE)
        cpu.reg_write(UC_X86_REG_RSI, INPUT)
        cpu.emu_start(sections[".text"] + routines[0]["st_value"], RETURN, count=100000)
        if cpu.reg_read(UC_X86_REG_RIP) != RETURN or cpu.reg_read(UC_X86_REG_RAX) != 0:
            raise AssertionError("stock SoftAP parser did not accept the profile")
        return bytes(cpu.mem_read(DEVICE, PAGE))

    return parse


def verify_csr_configs(seven_zip):
    module = from_image("lib/modules/denso/unifi_sdio.ko", seven_zip)
    if hashlib.sha256(module).hexdigest() != DRIVER_HASH:
        raise ValueError("unknown SoftAP driver build")
    parse = decoder(module)
    fixtures = []
    projection = ap_profile(seven_zip)
    for ssid, password, channel, preamble, clients in (
            (b"IEEE", b"password", 1, 0, 1), (b"G" * 32, b"P" * 63, 11, 1, 2),
            (projection["ssid"].encode(), b"SyntheticHandoff01", int(projection["channel"]), 0, 1)):
        key = hashlib.pbkdf2_hmac("sha1", password, ssid, 4096, 32)
        command = (b"ASCII_CMD=AP_CFG,SSID=%s,SEC=wpa2-psk,KEY=%s,CHANNEL=%d,"
                   b"PREAMBLE=%d,MAX_SCB=%d,END") % (ssid, key.hex().encode(), channel, preamble, clients)
        state = parse(command)
        assert state[0x8d0:0x8d0 + len(ssid)] == ssid and state[0x8f0] == len(ssid)
        assert struct.unpack_from("<H", state, 0x8f2)[0] == channel
        assert state[0x895] == preamble and state[0x938] == clients
        assert state[0x8f8] == 1 and state[0x900] == 2 and state[0x90a:0x92a] == key
        fixtures.append(command)
    print("CSR SoftAP parser verified SSID, WPA2 key, channel, preamble and client limit for three profiles")
    return fixtures
