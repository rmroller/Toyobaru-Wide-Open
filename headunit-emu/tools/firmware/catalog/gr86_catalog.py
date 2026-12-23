#!/usr/bin/env python3
"""Offline catalog of the four downloaded GR86 HU A update ZIPs.

Reads only the ignored local-data/firmware/us/archives/*.zip files and their all.sha256 manifest.
Emits a machine-readable JSON inventory of ZIP members, REPRO_MNG.csv,
AUDIO/02 files and every ALLUPD-NAVI.pkg group/entry (CRC-32 checked against
HASHLISTEX.DAT plus SHA-256 of the signed boot-chain files).
"""
import argparse
import hashlib
import json
import re
import struct
import time
import zipfile
import zlib
from pathlib import Path

ZIPS = [
    ("v11", "rb_update_2022_GR86_HU_A_11.zip"),
    ("v12", "rb_update_2023_GR86_HU_A_12.zip"),
    ("v13", "rb_update_2024_GR86_HU_A_13.zip"),
    ("v14", "rb_update_2025_GR86_HU_A_14.zip"),
]

CAPTURE_SHA = {
    "bzImage",
    "bzImage.sign",
    "hvImage_abl_emmc.img",
    "hmvup.sh",
    "mount_qnxrootfs_1.sh",
    "mount_qnxrootfs_2.sh",
}
CAPTURE_SHA.update("linux.config_%d" % i for i in range(1, 7))
CAPTURE_SHA.update("linux.config_%d.sign" % i for i in range(1, 7))


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_pkg_header(hdr):
    hs = struct.unpack(">I", hdr[0:4])[0]
    plat_len = struct.unpack(">I", hdr[4:8])[0]
    platform = hdr[8:8 + plat_len].decode("ascii", "ignore").rstrip("\x00")
    rel_len = struct.unpack(">I", hdr[0x2C:0x30])[0]
    release = hdr[0x30:0x30 + rel_len].decode("ascii", "ignore").rstrip("\x00")
    fmt_len = struct.unpack(">I", hdr[0x50:0x54])[0]
    fmt = hdr[0x54:0x54 + fmt_len].decode("ascii", "ignore")
    gcount = struct.unpack(">I", hdr[0x58:0x5C])[0]
    goffs = [struct.unpack(">I", hdr[0x5C + i * 4:0x60 + i * 4])[0] for i in range(gcount)]
    groups = []
    for go in goffs:
        nlen = struct.unpack(">I", hdr[go:go + 4])[0]
        gname = hdr[go + 4:go + 4 + nlen].decode("ascii", "ignore")
        vlen = struct.unpack(">I", hdr[go + 0x24:go + 0x28])[0]
        gver = hdr[go + 0x28:go + 0x28 + vlen].decode("ascii", "ignore")
        ecount = struct.unpack(">I", hdr[go + 0x48:go + 0x4C])[0]
        entries = []
        for ei in range(ecount):
            eo = go + 0x4C + ei * 152
            enlen = struct.unpack(">I", hdr[eo:eo + 4])[0]
            ename = hdr[eo + 4:eo + 4 + enlen].decode("ascii", "ignore")
            etype = struct.unpack(">I", hdr[eo + 0x84:eo + 0x88])[0]
            esize = struct.unpack(">Q", hdr[eo + 0x88:eo + 0x90])[0]
            eoff = struct.unpack(">Q", hdr[eo + 0x90:eo + 0x98])[0]
            entries.append({"name": ename, "type": etype, "size": esize, "offset": eoff})
        groups.append({
            "name": gname,
            "version": gver,
            "entry_count": ecount,
            "offset": go,
            "entries": entries,
        })
    return {
        "header_size": hs,
        "platform": platform,
        "release": release,
        "format": fmt,
        "group_count": gcount,
        "groups": groups,
    }


def parse_hashlistex(data):
    hsize, count, recsz, flags = struct.unpack(">4H", data[:8])
    recs = {}
    for i in range(count):
        ro = 16 + i * recsz
        name = data[ro:ro + 128].split(b"\x00")[0].decode("ascii", "ignore")
        crc = struct.unpack(">I", data[ro + 128:ro + 132])[0]
        recs[name] = crc
    return {"hsize": hsize, "count": count, "recsz": recsz, "flags": flags, "records": recs}


def scan_pkg(zf, member):
    t0 = time.time()
    info = zf.getinfo(member)
    with zf.open(member) as f:
        first = f.read(4)
        hs = struct.unpack(">I", first)[0]
        hdr = first + f.read(hs - 4)
        meta = parse_pkg_header(hdr)
        flat = []
        for g in meta["groups"]:
            for e in g["entries"]:
                e2 = dict(e)
                e2["group"] = g["name"]
                flat.append(e2)
        flat.sort(key=lambda e: e["offset"])
        flat_by_gn = {(e["group"], e["name"]): e for e in flat}

        pos = hs
        for e in flat:
            if e["offset"] != pos:
                print("  WARN gap/overlap at {}: expected {}, got {}".format(
                    e["name"], pos, e["offset"]), flush=True)
            pos = e["offset"] + e["size"]

        pos = hs
        hashlists = {}
        for e in flat:
            off, size, name = e["offset"], e["size"], e["name"]
            while pos < off:
                chunk = f.read(min(1024 * 1024, off - pos))
                if not chunk:
                    raise RuntimeError("EOF in skip before " + name)
                pos += len(chunk)
            if pos != off:
                raise RuntimeError("pos mismatch {} != {} for {}".format(pos, off, name))
            crc = 0
            h = hashlib.sha256() if name in CAPTURE_SHA else None
            buf = bytearray() if name == "HASHLISTEX.DAT" else None
            remaining = size
            while remaining > 0:
                chunk = f.read(min(2 * 1024 * 1024, remaining))
                if not chunk:
                    raise RuntimeError("EOF in " + name)
                crc = zlib.crc32(chunk, crc)
                if h:
                    h.update(chunk)
                if buf is not None:
                    buf.extend(chunk)
                remaining -= len(chunk)
                pos += len(chunk)
            e["crc32"] = crc & 0xffffffff
            if h:
                e["sha256"] = h.hexdigest()
            if buf is not None:
                hashlists[e["group"]] = parse_hashlistex(bytes(buf))

        for g in meta["groups"]:
            hl = hashlists.get(g["name"])
            if hl:
                g["hashlistex"] = {k: v for k, v in hl.items() if k != "records"}
                g["hashlistex_records"] = hl["records"]
            for e in g["entries"]:
                scanned = flat_by_gn[(g["name"], e["name"])]
                e["crc32"] = scanned["crc32"]
                if "sha256" in scanned:
                    e["sha256"] = scanned["sha256"]
                exp = hl["records"].get(e["name"]) if hl else None
                e["expected_crc32"] = exp
                if exp is None:
                    e["status"] = "NO_RECORD"
                elif exp == 0xFFFFFFFF:
                    e["status"] = "SENTINEL"
                elif exp == e["crc32"]:
                    e["status"] = "OK"
                else:
                    e["status"] = "MISMATCH"
    meta["file_size"] = info.file_size
    meta["member"] = member
    meta["scan_seconds"] = round(time.time() - t0, 1)
    return meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dumps", type=Path, default=Path(__file__).resolve().parents[3] / "local-data/firmware/us/archives")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[3] / "reference/firmware/catalog/gr86-hu-a11-a14-catalog.json")
    parser.add_argument("--sha256", type=Path, default=None,
                        help="checksum manifest (default: <dumps>/all.sha256)")
    args = parser.parse_args()

    sha_path = args.sha256 or args.dumps / "all.sha256"
    expected = {}
    for line in sha_path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            expected[Path(parts[1]).name] = parts[0]

    catalog = {"generated": "2026-12-16", "zips": []}
    for ver, fn in ZIPS:
        path = args.dumps / fn
        actual = sha_file(path)
        if actual != expected.get(fn):
            raise SystemExit("SHA-256 mismatch for {}: {} != {}".format(fn, actual, expected.get(fn)))
        print("{} {} sha256 OK".format(ver, fn), flush=True)

        with zipfile.ZipFile(path) as z:
            zinfo = [{
                "name": i.filename,
                "size": i.file_size,
                "compressed": i.compress_size,
                "method": i.compress_type,
            } for i in z.infolist() if not i.is_dir()]

            csvs = [x for x in zinfo if x["name"].endswith("REPRO_MNG.csv")]
            hls = [x for x in zinfo if x["name"].endswith("HASHLIST.DAT")]
            kwis = [x for x in zinfo if x["name"].endswith(".KWI")]
            pkgs = [x for x in zinfo if x["name"].endswith(".pkg")]

            csv_data = z.read(csvs[0]["name"])
            csv_lines = csv_data.decode("utf-8-sig").strip().splitlines()
            csv_obj = {
                "name": csvs[0]["name"],
                "size": len(csv_data),
                "sha256": sha_bytes(csv_data),
                "lines": len(csv_lines),
                "header": csv_lines[0],
                "rows": csv_lines[1:],
            }

            hl_data = z.read(hls[0]["name"])
            kwi_data = z.read(kwis[0]["name"])
            audio = {
                "name": kwis[0]["name"],
                "size": len(kwi_data),
                "sha256": sha_bytes(kwi_data),
                "magic@4": kwi_data[4:9].decode("latin1"),
                "core": re.search(rb"[A-Za-z]{3,}", kwi_data[0x14:0x40]).group().decode("latin1"),
                "denso_magic": b"DENSO" in kwi_data,
            }
            hashlist = {"name": hls[0]["name"], "size": len(hl_data), "hex": hl_data.hex()}

            print("  CSV {} lines, AUDIO KWI {}".format(csv_obj["lines"], audio["sha256"]), flush=True)
            pkg_objs = []
            for p in pkgs:
                print("  scanning {} ({} B)...".format(p["name"], p["size"]), flush=True)
                m = scan_pkg(z, p["name"])
                pkg_objs.append(m)
                bad = [e["name"] for g in m["groups"] for e in g["entries"]
                       if e["status"] == "MISMATCH"]
                print("    {} groups, CRCs: {}".format(m["group_count"], "OK" if not bad else bad), flush=True)

        catalog["zips"].append({
            "version": ver,
            "file": fn,
            "size": path.stat().st_size,
            "sha256": actual,
            "entries": zinfo,
            "csv": csv_obj,
            "audio_hashlist": hashlist,
            "audio_kwi": audio,
            "pkgs": pkg_objs,
        })

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(catalog, indent=1) + "\n", encoding="utf-8")
    print("WROTE {} ({} bytes)".format(args.out, args.out.stat().st_size), flush=True)


if __name__ == "__main__":
    main()
