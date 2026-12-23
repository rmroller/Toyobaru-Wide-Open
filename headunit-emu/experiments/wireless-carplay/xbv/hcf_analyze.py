"""R2 analysis driver: extract embedded XBV images from csr_wifi_application,
diff the on-unit subsys2 patch against its embedded twin, merge PTDL records
into address-space maps, and search for the 0x8042 role table / PSID tables.

Read-only on inputs. Writes only to the evidence dir.
"""
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xbv_tool as X

ROOT = Path(__file__).resolve().parents[4]  # Toyobaru-Wide-Open
LD = ROOT / "local-files/local-data"
APP = LD / "firmware-re/usr/bin/csr_wifi_application"
HCF_DIR = LD / "firmware-re/hcf-samples/lib/firmware"
EVID = ROOT / ".agents/tasks/r2-hcf-patch-authoring/evidence"
EVID.mkdir(parents=True, exist_ok=True)

EMBEDDED = {
    "softmac_a07_1854": (0x29D0E0, 401030),
    "softmac_a09_1855": (0x2FEF80, 403444),
    "ptest_patchform": (0x362640, 79228),
    "ptest_fullform": (0x375BC0, 78690),
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def extract_embedded():
    app = APP.read_bytes()
    print(f"csr_wifi_application {len(app)} bytes sha256={sha(app)[:16]}")
    out = {}
    for name, (off, size) in EMBEDDED.items():
        blob = app[off:off + size]
        p = EVID / f"embedded_{name}.xbv"
        p.write_bytes(blob)
        ok = blob[:4] == b"XBV1"
        print(f"{name}: @ {off:#x} size {size} sha256={sha(blob)[:16]} XBV1={ok} "
              f"declared={struct.unpack_from('<I', blob, 4)[0]:#x}" if ok else f"{name}: NOT XBV1")
        out[name] = blob
    return out


def merge_ptdls(blob):
    """Return {(space): {addr: byte}} merged write maps + record list."""
    _, top = X.parse_container(blob)
    maps = {}
    recs = []
    for c in X.iter_chunks(top):
        if c.fourcc != "PTDL":
            continue
        r = X.decode_ptdl(c.payload(blob))
        recs.append(r)
        m = maps.setdefault(r["space"], {})
        for i, b in enumerate(r["data"]):
            m[r["addr"] + i] = b
    return maps, recs


def map_stats(maps):
    for space, m in sorted(maps.items()):
        addrs = sorted(m)
        runs = []
        s = p = addrs[0]
        for a in addrs[1:]:
            if a != p + 1:
                runs.append((s, p))
                s = a
            p = a
        runs.append((s, p))
        desc = ", ".join(f"[{a:#x}-{b:#x}]" for a, b in runs[:8])
        print(f"space {space:#04x}: {len(m)} bytes, {len(runs)} runs: {desc}")


def find_psid_descriptors(flat, psid=0x8042):
    """Scan for u16 psid followed by plausible SME-style 16B descriptor bytes."""
    hits = []
    needle = struct.pack("<H", psid)
    i = flat.find(needle)
    while i != -1:
        ctx = flat[i:i + 16]
        if len(ctx) == 16:
            b2, b3 = ctx[2], ctx[3]
            lo, hi = struct.unpack_from("<i", ctx, 8)[0], struct.unpack_from("<i", ctx, 12)[0]
            hits.append((i, b2, b3, lo, hi, ctx.hex(" ")))
        i = flat.find(needle, i + 1)
    return hits


def flatten(maps, space):
    m = maps[space]
    lo, hi = min(m), max(m)
    buf = bytearray(hi - lo + 1)
    base = lo
    for a, b in m.items():
        buf[a - base] = b
    return bytes(buf), base


def grammar_candidates(flat, base=0, minlen=6, maxlen=20):
    """Find blobs satisfying the 0x8042 value grammar from the SME disasm:
    b0 = W1<<4|W2, W1,W2 in {1,2,4}; len>5; b[1+W1+W2]=maxSum<<4|?;
    b[2+W1+W2]=T<<4|S, T in {1,2,4}; G<=7 groups of S-bit slots follow."""
    out = []
    for i in range(len(flat) - minlen):
        b0 = flat[i]
        w1, w2 = b0 >> 4, b0 & 0xF
        if w1 not in (1, 2, 4) or w2 not in (1, 2, 4):
            continue
        hdr_end = i + 3 + w1 + w2
        if hdr_end > len(flat):
            continue
        bm1 = int.from_bytes(flat[i + 1:i + 1 + w1], "big")
        if bm1 == 0:
            continue
        g = bm1.bit_length()  # highest set bit = group count per report
        if g > 7:
            continue
        ts = flat[i + 2 + w1 + w2]
        t, s = ts >> 4, ts & 0xF
        if t not in (1, 2, 4) or s == 0 or s > 8:
            continue
        need = (g * s + 7) // 8
        total = 3 + w1 + w2 + need
        if not (minlen <= total <= maxlen):
            continue
        out.append((base + i, total, flat[i:i + total]))
    return out


def main():
    print("=== 1. extract embedded images ===")
    emb = extract_embedded()

    print("\n=== 2. on-unit file vs embedded twin (a09) ===")
    file_blob = (HCF_DIR / "CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf").read_bytes()
    twin = emb["softmac_a09_1855"]
    print(f"file  {len(file_blob)} sha256={sha(file_blob)[:16]}")
    print(f"twin  {len(twin)} sha256={sha(twin)[:16]}")
    ndiff = sum(1 for a, b in zip(file_blob, twin) if a != b)
    print(f"byte diffs in common prefix: {ndiff}; length delta: {len(file_blob) - len(twin)}")
    diffs = [i for i, (a, b) in enumerate(zip(file_blob, twin)) if a != b][:40]
    for i in diffs:
        print(f"  @{i:#x}: file={file_blob[i]:#04x} twin={twin[i]:#04x}")

    print("\n=== 3. IBIS/IBIN of each image ===")
    for name, blob in [("onunit", file_blob)] + list(emb.items()):
        try:
            _, top = X.parse_container(blob)
        except ValueError as e:
            print(f"{name}: {e}")
            continue
        for c in X.iter_chunks(top):
            if c.fourcc in ("IBIS", "IBIN"):
                print(f"{name}: {c.fourcc} = {X.info_text(c.payload(blob))!r}")

    print("\n=== 4. PTDL address-space merge: on-unit file ===")
    maps, recs = merge_ptdls(file_blob)
    print(f"{len(recs)} PTDL records")
    map_stats(maps)

    print("\n=== 5. 0x8042 descriptor hunt in each image ===")
    for name, blob in [("onunit", file_blob), ("a09_1855", emb["softmac_a09_1855"]),
                       ("a07_1854", emb["softmac_a07_1854"]), ("ptest", emb["ptest_patchform"])]:
        try:
            m, _ = merge_ptdls(blob)
        except ValueError as e:
            print(f"{name}: {e}")
            continue
        for space in sorted(m):
            flat, base = flatten(m, space)
            hits = find_psid_descriptors(flat)
            for off, b2, b3, lo, hi, hexs in hits:
                print(f"{name} space {space:#04x}: 42 80 @ {base + off:#x} "
                      f"b2={b2:#04x} b3={b3:#04x} min={lo} max={hi} :: {hexs}")

    print("\n=== 6. 0x8042 VALUE grammar candidates (onunit, per space) ===")
    for space in sorted(maps):
        flat, base = flatten(maps, space)
        cands = grammar_candidates(flat, base)
        print(f"space {space:#04x}: {len(cands)} candidates")
        for addr, ln, blob_ in cands[:20]:
            print(f"  @{addr:#06x} len={ln}: {blob_.hex(' ')}")


if __name__ == "__main__":
    main()
