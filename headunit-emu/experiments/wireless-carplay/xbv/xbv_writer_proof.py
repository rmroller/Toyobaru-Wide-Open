"""Writer proof: construct a minimal valid XBV1 patch file from scratch
(FAST, VERF, LIST/INFO, LIST/PTCH with FWID + one PTDL), then parse and
re-emit it byte-exactly with xbv_tool. Demonstrates the write path needed
to author a WLAN patch hcf.
"""
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xbv_tool as X

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / ".agents/tasks/r2-hcf-patch-authoring/evidence/synthetic_minimal_patch.hcf"


def chunk(fourcc, payload):
    out = fourcc + struct.pack("<I", len(payload)) + payload
    return out + (b"\0" if len(payload) & 1 else b"")


def list_chunk(list_type, children):
    return chunk(b"LIST", list_type + b"".join(children))


def ptdl(flags, step_words, offset20, space, data):
    """PTDL record: u32 flags, u32 packedA, u32 packedB, u16 data[].
    packedA = step<<16 | total_record_words ; packedB = off_lo16<<16 | space<<8 | off_hi4."""
    assert len(data) % 2 == 0
    rec_words = (12 + len(data)) // 2
    packed_a = ((step_words & 0xFFFF) << 16) | (rec_words & 0xFFFF)
    packed_b = ((offset20 & 0xFFFF) << 16) | ((space & 0xFF) << 8) | ((offset20 >> 16) & 0xF)
    return struct.pack("<III", flags, packed_a, packed_b) + data


def build():
    info = list_chunk(b"INFO", [
        chunk(b"ICMT", "Synthetic minimal patch (xbv_writer_proof.py)".encode("utf-16-le") + b"\0\0"),
        chunk(b"ICRO", b"2026-12-21 00:00:00\0"),
    ])
    # one PTDL: write 4 bytes (2 words) to space 0x22 offset 0x30000
    data = struct.pack("<HH", 0xDEAD, 0xBEEF)
    ptch = list_chunk(b"PTCH", [
        chunk(b"FWID", struct.pack("<I", 0)),
        chunk(b"PTDL", ptdl(0, 1, 0x30000, 0x22, data)),
    ])
    body = chunk(b"FAST", b"\0\0") + chunk(b"VERF", b"\0\0") + info + ptch
    return b"XBV1" + struct.pack("<I", len(body)) + body


def main():
    blob = build()
    OUT.write_bytes(blob)
    print(f"built {OUT} len={len(blob)} sha256={hashlib.sha256(blob).hexdigest()}")
    declared, top = X.parse_container(blob)
    print(X.cmd_map(blob, top))
    ok, s1, s2, _ = X.cmd_roundtrip(str(OUT), blob, top)
    print("ROUNDTRIP:", "BYTE-EXACT OK" if ok else "MISMATCH")
    # field-level check of the emitted PTDL
    for c in X.iter_chunks(top):
        if c.fourcc == "PTDL":
            r = X.decode_ptdl(c.payload(blob))
            assert r["addr"] == 0x30000 and r["space"] == 0x22 and r["data"] == struct.pack("<HH", 0xDEAD, 0xBEEF), r
            print(f"PTDL fields verified: addr={r['addr']:#x} space={r['space']:#x} "
                  f"len_words={r['count12']} step_words={r['subtype']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
