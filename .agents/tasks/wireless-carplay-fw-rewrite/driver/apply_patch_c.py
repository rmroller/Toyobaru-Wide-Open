"""Apply Patch C (the unifi_open exclusivity flip) on top of the fielded Patch-A unifi_sdio.ko.

Patch C flips the `je` that guards the "already a configuration client" EBUSY path in
unifi_open (.text 0x28bdf, file offset 0x28C43: 0x74 -> 0xEB, je -> jmp) so a second
RouterCtrl-capable client can open /dev/unifi0 while proc_tel keeps [priv+0x518].

NOTE (supersedes investigate-vif-disassociate/report.md's Q6-C): that report documents the
site as file offset 0x28C42 with expected sha256 2374c2a0…c171. That is a byte-level authoring
error: 0x28C42 is the preceding `cmp [rbx+0x518],0` instruction's imm8 (0x00), not the `je`
opcode; writing there corrupts the cmp and leaves the branch intact. The real je opcode (0x74)
is one byte later at 0x28C43. This script patches 0x28C43 and asserts the recomputed
Patch-A+Patch-C hash below. See evidence/patch_c_site.txt for the confirming disassembly.
"""
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDED = HERE / "unifi_sdio.ko.fielded"
PATCHED = HERE / "unifi_sdio.ko.patched"

FIELDED_SHA256 = "320fb1bbbfd0d07173440a3275a13fba5eff66e3d68c8885f23dadf4bab31079"
PATCHED_SHA256 = "bada7570d65a1f9519910177c00633ca41c62198eac6fa84440049558028807f"
PATCH_OFFSET = 0x28C43
PATCH_OLD = 0x74
PATCH_NEW = 0xEB


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    data = bytearray(FIELDED.read_bytes())
    if sha256(data) != FIELDED_SHA256:
        sys.exit(f"pre-patch hash mismatch: expected fielded Patch-A {FIELDED_SHA256}")
    if data[PATCH_OFFSET] != PATCH_OLD:
        sys.exit(f"byte at {PATCH_OFFSET:#x} is {data[PATCH_OFFSET]:#04x}, expected {PATCH_OLD:#04x}")

    data[PATCH_OFFSET] = PATCH_NEW
    if sha256(data) != PATCHED_SHA256:
        sys.exit(f"post-patch hash mismatch: got {sha256(data)}, expected {PATCHED_SHA256}")

    PATCHED.write_bytes(data)
    print(f"Patch C applied: {FIELDED.name} -> {PATCHED.name}")
    print(f"  offset {PATCH_OFFSET:#x}: {PATCH_OLD:#04x} -> {PATCH_NEW:#04x} (je -> jmp)")
    print(f"  sha256 {PATCHED_SHA256}")


if __name__ == "__main__":
    main()
