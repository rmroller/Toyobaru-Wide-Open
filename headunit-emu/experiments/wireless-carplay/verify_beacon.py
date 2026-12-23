"""Exercise the US v14 CSR beacon serializer with the vendor element from the stock AP profile."""
import hashlib
import io
import os
from pathlib import Path
import shutil
import struct
import subprocess

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64
from unicorn.x86_const import (UC_X86_REG_RAX, UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX,
                               UC_X86_REG_RSP, UC_X86_REG_RIP, UC_X86_REG_FS_BASE)

IMAGE = Path(__file__).resolve().parents[3] / "local-files/local-data/firmware/us/a14/carved/NAVILRFS/Linux_rfs.img"
PAGE = 4096
FIXTURE = 0x100000
MESSAGE = FIXTURE + PAGE
PACKET = FIXTURE + 2 * PAGE
STACK_END = FIXTURE + 6 * PAGE
RETURN = FIXTURE + 7 * PAGE
WCM_SHA256 = "66a79069db2eadada3e5646a5fba23eff1d34a8472cad85bbaa02968f6822b9c"


def from_image(name, seven_zip):
    return subprocess.check_output([seven_zip, "x", "-so", str(IMAGE), os.path.normpath(name)])


def ap_profile(seven_zip):
    return dict(line.split("=", 1) for line in from_image("etc/hostapd/cplay-hostapd.conf", seven_zip)
                .decode().splitlines() if "=" in line and not line.startswith("#"))


def verify_frames(seven_zip):
    binary = from_image("usr/lib64/libwcm.so", seven_zip)
    if hashlib.sha256(binary).hexdigest() != WCM_SHA256:
        raise ValueError("unknown radio library build")
    profile = ap_profile(seven_zip)
    vendor = bytes.fromhex(profile["vendor_elements"])
    ssid = profile["ssid"].encode()
    if vendor[:2] != bytes((221, len(vendor) - 2)) or len(vendor) < 5 or not 1 <= len(ssid) <= 32:
        raise ValueError("unexpected factory AP profile")
    channel = int(profile["channel"])

    elf = ELFFile(io.BytesIO(binary))
    symbols = {sym.name: sym["st_value"] for sym in elf.get_section_by_name(".dynsym").iter_symbols()
               if sym["st_value"] and isinstance(sym["st_shndx"], int)}
    emu = Uc(UC_ARCH_X86, UC_MODE_64)
    for segment in elf.iter_segments():
        if segment["p_type"] != "PT_LOAD":
            continue
        start = segment["p_vaddr"] // PAGE * PAGE
        end = (segment["p_vaddr"] + segment["p_memsz"] + PAGE - 1) // PAGE * PAGE
        emu.mem_map(start, end - start)
        emu.mem_write(segment["p_vaddr"], segment.data())

    # The tested path calls the library's own encoders and libc memcpy.
    # Resolve its internal PLT calls normally and model just that libc operation.
    relocations = elf.get_section_by_name(".rela.plt")
    table = elf.get_section(relocations["sh_link"])
    plt = elf.get_section_by_name(".plt")["sh_addr"]
    for index, relocation in enumerate(relocations.iter_relocations()):
        name = table.get_symbol(relocation["r_info_sym"]).name
        if name in symbols:
            emu.mem_write(relocation["r_offset"], struct.pack("<Q", symbols[name]))
        elif name == "memcpy":
            entry = plt + 16 * (index + 1)
            emu.hook_add(UC_HOOK_CODE, copy_bytes, begin=entry, end=entry)

    emu.mem_map(FIXTURE, 8 * PAGE)
    emu.reg_write(UC_X86_REG_FS_BASE, FIXTURE)
    emu.mem_write(FIXTURE + 128, ssid)
    emu.mem_write(FIXTURE + 256, vendor[5:])
    # Both management frame types share the fixed header, SSID and channel layout.
    message = bytearray(0x310)
    message[10:16] = message[16:22] = bytes.fromhex("020000000001")
    struct.pack_into("<HH", message, 0x20, 100, 1)
    message[0x24] = 1  # SSID present, with a length-delimited value.
    struct.pack_into("<BB", message, 0x28, 0, 1)
    struct.pack_into("<B7xQ", message, 0x30, len(ssid), FIXTURE + 128)
    message[0x60] = 1  # DS parameter set present.
    struct.pack_into("<BB", message, 0x68, 3, 0)
    struct.pack_into("<BB", message, 0x70, 1, channel)

    def call(name, *args):
        emu.reg_write(UC_X86_REG_RSP, STACK_END - 8)
        emu.mem_write(STACK_END - 8, struct.pack("<Q", RETURN))
        for register, value in zip((UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX), args):
            emu.reg_write(register, value)
        emu.emu_start(symbols[name], RETURN, count=100000)
        if emu.reg_read(UC_X86_REG_RIP) != RETURN:
            raise RuntimeError(name + " did not complete")
        return emu.reg_read(UC_X86_REG_RAX)

    expected = bytes((0, len(ssid))) + ssid + bytes((3, 1, channel)) + vendor
    frames = {}
    for subtype, kind, count_offset, destination in (
            (0x80, "Beacon", 0x288, b"\xff" * 6),
            (0x50, "ProbeRes", 0x268, bytes.fromhex("020000000002"))):
        fixture = bytearray(message)
        struct.pack_into("<H", fixture, 0, subtype)
        fixture[4:10] = destination
        fixture[count_offset] = 1
        struct.pack_into("<BB3sxHQ", fixture, count_offset + 8, 221, 0, vendor[2:5],
                         len(vendor) - 5, FIXTURE + 256)
        emu.mem_write(MESSAGE, bytes(fixture))
        prefix = "CsrWifiPeerMsg80211" + kind
        size = call(prefix + "Sizeof", MESSAGE)
        if size != 36 + len(expected) or call(prefix + "Pack", PACKET, MESSAGE, size) != 1:
            raise RuntimeError(kind + " packer failed")
        frame = bytes(emu.mem_read(PACKET, size))
        if frame[:2] != struct.pack("<H", subtype) or frame[36:] != expected:
            raise RuntimeError(kind + " element mismatch")
        print("CSR {} codec verified: {} bytes, channel {}, {}-byte vendor IE, SHA-256 {}"
              .format(kind, size, channel, len(vendor), hashlib.sha256(frame).hexdigest()))
        frames[kind] = frame
    return frames


def copy_bytes(emu, address, size, user_data):
    destination = emu.reg_read(UC_X86_REG_RDI)
    source = emu.reg_read(UC_X86_REG_RSI)
    count = emu.reg_read(UC_X86_REG_RDX)
    if not FIXTURE <= source <= source + count <= STACK_END or not PACKET <= destination <= destination + count <= PACKET + PAGE:
        raise ValueError("unexpected memory-copy bounds in beacon codec")
    emu.mem_write(destination, bytes(emu.mem_read(source, count)))
    stack = emu.reg_read(UC_X86_REG_RSP)
    ret, = struct.unpack("<Q", emu.mem_read(stack, 8))
    emu.reg_write(UC_X86_REG_RAX, destination)
    emu.reg_write(UC_X86_REG_RSP, stack + 8)
    emu.reg_write(UC_X86_REG_RIP, ret)


if __name__ == "__main__":
    verify_frames(shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
