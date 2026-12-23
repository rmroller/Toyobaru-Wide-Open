"""XBV1 container reader/writer for CSR hcf/xbv firmware patch files.

Container layout (RIFF-style, little-endian):
    'XBV1' u32 size(= filesize-8)  then chunks: [4cc][u32 len][payload][pad to even]
    LIST chunks carry a 4cc sub-type as the first 4 payload bytes (LIST/INFO, LIST/PTCH, LIST/FW).

Known chunks:
    FAST u16            (seen in CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf)
    VERF u16            format version
    FWID u32            target firmware id
    INFO subchunks      ICMT/ICOP/ICRO/IBIN/IBIS (UTF-16LE text), ICRO ascii date
    PTDL                patch download record (memory write)
    FWDL                full-image segment record
    SLTP / VMEQ / VERS / VAND   version-match metadata

Usage:
    xbv_tool.py map <file> [--verbose]
    xbv_tool.py ptdl <file> [--csv]
    xbv_tool.py extract <file> <outdir>     # dump PTDL payloads + merged image map
    xbv_tool.py roundtrip <file>            # parse -> re-emit -> byte compare + sha256
"""
import hashlib
import struct
import sys
from pathlib import Path

CONTAINER_MAGIC = b"XBV1"


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


class Chunk:
    """One [4cc][u32 len][data] chunk; LIST chunks hold children."""
    __slots__ = ("fourcc", "offset", "length", "data_off", "list_type", "children", "parent")

    def __init__(self, fourcc, offset, length, data_off, list_type=None, parent=None):
        self.fourcc = fourcc
        self.offset = offset          # offset of the 4cc in the file
        self.length = length
        self.data_off = data_off      # offset of payload
        self.list_type = list_type    # 4cc str for LIST chunks else None
        self.children = []
        self.parent = parent

    @property
    def is_list(self):
        return self.fourcc == "LIST"

    @property
    def padded_end(self):
        return self.data_off + self.length + (self.length & 1)

    def path(self):
        parts, c = [], self
        while c is not None:
            parts.append(c.fourcc if c.list_type is None else f"LIST/{c.list_type}")
            c = c.parent
        return "/".join(reversed(parts))

    def payload(self, blob):
        return blob[self.data_off:self.data_off + self.length]

    def header_bytes(self):
        # LIST: the sub-type 4cc is the first 4 payload bytes (already in payload())
        return self.fourcc.encode("ascii") + struct.pack("<I", self.length)

    def emit(self, blob):
        """Byte-exact re-emission: header + payload verbatim + even pad."""
        out = bytearray(self.header_bytes())
        out += self.payload(blob)
        if self.length & 1:
            out.append(0)
        return bytes(out)


def parse_container(blob, strict=True):
    if len(blob) < 8 or blob[:4] != CONTAINER_MAGIC:
        raise ValueError("not an XBV1 container")
    declared = _u32(blob, 4)
    if strict and declared != len(blob) - 8:
        raise ValueError(f"size field {declared:#x} != filesize-8 {len(blob) - 8:#x}")
    top = []
    _walk(blob, 8, len(blob), None, top)
    return declared, top


def _walk(blob, start, end, parent, out):
    off = start
    while off + 8 <= end:
        fourcc = blob[off:off + 4].decode("ascii", errors="replace")
        length = _u32(blob, off + 4)
        data_off = off + 8
        if data_off + length > len(blob):
            raise ValueError(f"chunk {fourcc} @ {off:#x} overruns file (len {length:#x})")
        ch = Chunk(fourcc, off, length, data_off, parent=parent)
        if fourcc == "LIST":
            ch.list_type = blob[data_off:data_off + 4].decode("ascii", errors="replace")
            _walk(blob, data_off + 4, data_off + length, ch, ch.children)
        out.append(ch)
        off = ch.padded_end
    if off != end and parent is None:
        # trailing bytes at top level are not expected; tolerate only zero pad
        tail = blob[off:end]
        if any(tail):
            raise ValueError(f"trailing non-zero bytes at {off:#x}")
    return out


def iter_chunks(chunks):
    for c in chunks:
        yield c
        yield from iter_chunks(c.children)


# ---- PTDL record decode (from XbvChunkPtdl::Read @ csr_wifi_application 0x5d5738) ----

def decode_ptdl(payload):
    """PTDL record: u32 flags, u32 packedA, u32 packedB, u16 data[] (12B hdr)."""
    flags = _u32(payload, 0)
    pa = _u32(payload, 4)
    pb = _u32(payload, 8)
    rec = {
        "flags": flags,
        "count12": pa & 0xFFF,          # -> obj+0x34
        "subtype": (pa >> 16) & 0xFFF,  # -> obj+0x36 (bits[27:16])
        "top4": (pa >> 28) & 0xF,       # -> obj+0x3d
        "addr": (pb >> 16) | ((pb << 16) & 0xF0000),
        "space": (pb >> 8) & 0xFF,      # address space / attrs
        "data": payload[12:],
    }
    return rec


def decode_fwdl_header(payload):
    return payload  # raw; field semantics from XbvChunkFwdl::Read (disasm pending)


def info_text(raw):
    try:
        return raw.decode("utf-16-le").rstrip("\x00")
    except UnicodeDecodeError:
        return raw.decode("ascii", errors="replace").rstrip("\x00 ")


def cmd_map(blob, top, verbose=False):
    lines = [f"XBV1 declared size {_u32(blob, 4):#x} (filesize-8 = {len(blob) - 8:#x})"]
    for c in iter_chunks(top):
        depth = c.path().count("/") - 1
        ind = "  " * depth
        desc = ""
        payload = c.payload(blob)
        if c.fourcc == "LIST":
            desc = f"type={c.list_type}"
        elif c.fourcc in ("ICMT", "ICOP", "IBIN", "IBIS"):
            desc = repr(info_text(payload))[:120]
        elif c.fourcc == "ICRO":
            desc = repr(payload.decode("ascii", errors="replace").rstrip("\x00 "))
        elif c.fourcc in ("FAST", "VERF"):
            desc = f"= {_u16(payload, 0):#06x}" if c.length == 2 else payload.hex(" ")
        elif c.fourcc == "FWID":
            desc = f"= {_u32(payload, 0):#010x}"
        elif c.fourcc == "PTDL":
            r = decode_ptdl(payload)
            desc = (f"flags={r['flags']:#x} subtype={r['subtype']:#x} count12={r['count12']} "
                    f"top4={r['top4']:#x} addr={r['addr']:#06x} space={r['space']:#04x} "
                    f"data={len(r['data'])}B")
        elif verbose:
            desc = payload[:32].hex(" ") + ("..." if len(payload) > 32 else "")
        lines.append(f"{ind}{c.fourcc:<5} @{c.offset:#08x} len={c.length:#x} {desc}")
    return "\n".join(lines)


def cmd_roundtrip(path, blob, top):
    emitted = bytearray(CONTAINER_MAGIC + struct.pack("<I", len(blob) - 8))
    for c in top:  # top-level chunks re-emitted verbatim in order
        emitted += c.emit(blob)
    emitted = bytes(emitted)
    ok = emitted == blob
    src_sha = hashlib.sha256(blob).hexdigest()
    dst_sha = hashlib.sha256(emitted).hexdigest()
    return ok, src_sha, dst_sha, len(emitted)


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, fname = argv[1], argv[2]
    blob = Path(fname).read_bytes()
    declared, top = parse_container(blob)
    if cmd == "map":
        print(cmd_map(blob, top, verbose="--verbose" in argv))
    elif cmd == "ptdl":
        n = 0
        for c in iter_chunks(top):
            if c.fourcc != "PTDL":
                continue
            n += 1
            r = decode_ptdl(c.payload(blob))
            print(f"PTDL[{n:03d}] @{c.offset:#08x} len={c.length:#x} flags={r['flags']:#x} "
                  f"subtype={r['subtype']:#x} count12={r['count12']} top4={r['top4']:#x} "
                  f"addr={r['addr']:#06x} space={r['space']:#04x} data={len(r['data'])}B")
        print(f"total PTDL records: {n}")
    elif cmd == "roundtrip":
        ok, s1, s2, elen = cmd_roundtrip(fname, blob, top)
        print(f"source   len={len(blob)} sha256={s1}")
        print(f"reemitted len={elen} sha256={s2}")
        print("ROUNDTRIP:", "BYTE-EXACT OK" if ok else "MISMATCH")
        return 0 if ok else 1
    elif cmd == "extract":
        outdir = Path(argv[3])
        outdir.mkdir(parents=True, exist_ok=True)
        n = 0
        for c in iter_chunks(top):
            if c.fourcc == "PTDL":
                n += 1
                r = decode_ptdl(c.payload(blob))
                (outdir / f"ptdl_{n:03d}_addr{r['addr']:05x}.bin").write_bytes(r["data"])
        print(f"wrote {n} PTDL payloads to {outdir}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
