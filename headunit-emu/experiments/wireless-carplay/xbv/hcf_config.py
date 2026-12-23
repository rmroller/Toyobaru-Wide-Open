"""CSR hcf CONFIG file reader/writer (the subsys%d_config%d.hcf family).

Container (little-endian), validated by exact-consumption parses of
subsys0_config1, subsys1_config2, subsys2_config2, subsys3_config2, and the
three subsys0 trim variants:

    u32 0x00000000
    u16 0x0000
    u16 marker = 0x0100 | (subsystem << 4) | config_index
    records: [u16 id][u16 len][data][pad to even]

Value encodings observed in record data:
    bare bytes (scalars, e.g. PSID 0x80e4 BandSupportedBitmap = 01)
    0xa1-tagged: [0xa1][u8 len][len bytes] octet-string wrapper
                 (PSID 0x8003 Dot11CountryString, 0x8097 OperatingClasses, 0x8098)
    0x82-tagged values appear inside BT config arrays (semantics on-chip [GAP])
    0x13xx ids on subsys2 are NME-internal keys, NOT SME PSIDs [V - absent from
                 the 190-entry SME PSID table]

Usage:
    hcf_config.py parse <file>
    hcf_config.py roundtrip <file>
    hcf_config.py set <file> <id-hex> <data-hex> [out]   # add/replace record
"""
import hashlib
import struct
import sys
from pathlib import Path


def parse(blob):
    if len(blob) < 8:
        raise ValueError("too short")
    h0, h1, marker = struct.unpack_from("<IHH", blob, 0)
    if (h0, h1) != (0, 0) or (marker >> 8) != 0x01:
        raise ValueError(f"bad header {h0:#x} {h1:#x} {marker:#x}")
    subsys = (marker >> 4) & 0xF
    cfgidx = marker & 0xF
    recs = []
    off = 8
    while off < len(blob):
        rid, rlen = struct.unpack_from("<HH", blob, off)
        data = blob[off + 4:off + 4 + rlen]
        if len(data) != rlen:
            raise ValueError(f"record {rid:#x} truncated")
        recs.append((rid, rlen, data, off))
        off += 4 + rlen + (rlen & 1)
    if off != len(blob):
        raise ValueError(f"trailing bytes: parsed end {off:#x} != len {len(blob):#x}")
    return subsys, cfgidx, recs


def emit(subsys, cfgidx, recs):
    out = bytearray(struct.pack("<IHH", 0, 0, 0x0100 | (subsys << 4) | cfgidx))
    for rid, data in recs:
        out += struct.pack("<HH", rid, len(data))
        out += data
        if len(data) & 1:
            out.append(0)
    return bytes(out)


def show(blob):
    subsys, cfgidx, recs = parse(blob)
    print(f"subsys={subsys} config={cfgidx} records={len(recs)} len={len(blob)}")
    for rid, rlen, data, off in recs:
        print(f"  @{off:#06x} id={rid:#06x} len={rlen:<3} data={data.hex(' ')}")


def main(argv):
    cmd, fname = argv[1], argv[2]
    blob = Path(fname).read_bytes()
    if cmd == "parse":
        show(blob)
    elif cmd == "roundtrip":
        subsys, cfgidx, recs = parse(blob)
        rebuilt = emit(subsys, cfgidx, [(r, d) for r, _, d, _ in recs])
        ok = rebuilt == blob
        print(f"source   len={len(blob)} sha256={hashlib.sha256(blob).hexdigest()}")
        print(f"reemitted len={len(rebuilt)} sha256={hashlib.sha256(rebuilt).hexdigest()}")
        print("ROUNDTRIP:", "BYTE-EXACT OK" if ok else "MISMATCH")
        return 0 if ok else 1
    elif cmd == "set":
        rid = int(argv[3], 16)
        data = bytes.fromhex(argv[4])
        out_path = argv[5] if len(argv) > 5 else fname
        subsys, cfgidx, recs = parse(blob)
        recs = [(r, d) for r, _, d, _ in recs if r != rid] + [(rid, data)]
        Path(out_path).write_bytes(emit(subsys, cfgidx, recs))
        print(f"wrote {out_path} with id {rid:#06x} = {data.hex(' ')}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
