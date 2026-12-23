"""Emulate csr_wifi_application's SupportedModeCombinations (0x8042) validators
under unicorn to (a) verify candidate table blobs against the production code,
(b) construct a minimal station+AP table.

Functions (pure arithmetic, no external calls):
  MibEntryValid(len edi, ptr rsi)                    @ 0x57758b
  ModeCombinationValid(type dil, types esi, len rdx, ptr rcx) @ 0x577711
"""
import io
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_RDI,
                               UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX,
                               UC_X86_REG_RAX)

ROOT = Path(__file__).resolve().parents[4]
APP = ROOT / "local-files/local-data/firmware-re/usr/bin/csr_wifi_application"

MIB_ENTRY_VALID = 0x57758B
MODE_COMB_VALID = 0x577711
TYPE_CTX_VALID = 0x577652  # (type u8, context u8, len u32, ptr): bitmap2 per-type/context gate
STACK_BASE = 0x7FFF0000
STACK_SIZE = 0x10000
RET_ADDR = 0xDEADBEEF
BUF_ADDR = 0x10000000

raw = APP.read_bytes()
elf = ELFFile(io.BytesIO(raw))


def load_segments(uc):
    for seg in elf.iter_segments():
        if seg["p_type"] != "PT_LOAD":
            continue
        va = seg["p_vaddr"]
        data = seg.data()
        size = max(seg["p_memsz"], len(data))
        uc.mem_map(va & ~0xFFF, ((va + size + 0xFFF) & ~0xFFF) - (va & ~0xFFF))
        uc.mem_write(va, data)


def run(uc, func, args):
    uc.reg_write(UC_X86_REG_RSP, STACK_BASE + STACK_SIZE - 0x100)
    uc.mem_write(STACK_BASE + STACK_SIZE - 0x100, RET_ADDR.to_bytes(8, "little"))
    uc.reg_write(UC_X86_REG_RDI, args[0])
    uc.reg_write(UC_X86_REG_RSI, args[1])
    uc.reg_write(UC_X86_REG_RDX, args[2])
    uc.reg_write(UC_X86_REG_RCX, args[3])
    uc.emu_start(func, RET_ADDR)
    return uc.reg_read(UC_X86_REG_RAX) & 0xFF


def check(blob, cases):
    uc = Uc(UC_ARCH_X86, UC_MODE_64)
    load_segments(uc)
    uc.mem_map(STACK_BASE, STACK_SIZE)
    uc.mem_map(BUF_ADDR, 0x10000)
    uc.mem_write(BUF_ADDR, blob)
    res = {"MibEntryValid": run(uc, MIB_ENTRY_VALID, (len(blob), BUF_ADDR, 0, 0))}
    for type_, types in cases:
        res[f"comb(type={type_}, types={types:#x})"] = run(
            uc, MODE_COMB_VALID, (type_, types, len(blob), BUF_ADDR))
    for ctx in (0, 1):
        res[f"typectx(type=1-AP, ctx={ctx})"] = run(
            uc, TYPE_CTX_VALID, (1, ctx, len(blob), BUF_ADDR))
        res[f"typectx(type=0-STA, ctx={ctx})"] = run(
            uc, TYPE_CTX_VALID, (0, ctx, len(blob), BUF_ADDR))
    return res


CANDIDATES = {
    # station-only (models the production refusal): W1=1,W2=1; bitmap1=0x03 (G=1);
    # bitmap2=0x03 (only type 0, both contexts); maxSum=15,N=1; EW=1,S=1; entries {STA}
    "sta_only_strict": bytes.fromhex("11 03 03 f1 11 01".replace(" ", "")),
    # station+AP: bitmap2=0x0f (types 0,1 both contexts); N=3; entries {STA},{AP},{STA+AP}
    "sta_ap": bytes.fromhex("11 03 0f f3 11 01 02 03".replace(" ", "")),
}

# (type, types): type=0 STA add with none present; type=1 AP add with STA present
CASES = [(0, 0x0), (1, 0x1)]

if __name__ == "__main__":
    for name, blob in CANDIDATES.items():
        print(f"== {name}: {blob.hex(' ')}")
        try:
            for k, v in check(blob, CASES).items():
                print(f"   {k} = {v}")
        except Exception as e:
            print(f"   EMULATION ERROR: {e}")
