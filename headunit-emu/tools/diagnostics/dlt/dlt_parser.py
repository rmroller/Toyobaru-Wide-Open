#!/usr/bin/env python3
"""Read DLT v1 storage records. Timestamps are wall-clock values and can jump across boots."""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import re
import struct

MAGIC = b"DLT\x01"
APPIDS = {(b"DIPD", b"2IPD"): "iPod/iAP2 stack", (b"TELS", b"2TL1"): "tel stack",
          (b"TRIM", b"2TRM"): "trim"}


class Record:
    def __init__(self, off, raw):
        self.off, self.raw = off, raw
        self.sec, self.us = struct.unpack_from("<II", raw, 4)
        self.ecu = raw[12:16]
        self.htyp, self.seq = raw[16:18]
        pos = 20
        self.session = self.timestamp = None
        if self.htyp & 4:
            self.ecu = raw[pos:pos + 4]
            pos += 4
        if self.htyp & 8:
            self.session, = struct.unpack_from(">I", raw, pos)
            pos += 4
        if self.htyp & 16:
            self.timestamp, = struct.unpack_from(">I", raw, pos)
            pos += 4
        self.appid = self.ctid = b""
        self.fmt = None
        self.argument_count = 0
        if self.htyp & 1:
            self.fmt, self.argument_count = raw[pos:pos + 2]
            self.appid, self.ctid = raw[pos + 2:pos + 6], raw[pos + 6:pos + 10]
            pos += 10
        self.appid_name = APPIDS.get((self.appid, self.ctid),
                                      (self.appid + b"/" + self.ctid).decode("latin1"))
        self.payload = raw[pos:]

    def when(self):
        return datetime.datetime.fromtimestamp(self.sec, datetime.timezone.utc) + datetime.timedelta(microseconds=self.us)

    def mono_us(self):
        """Storage wall-clock in microseconds (historical API name)."""
        return self.sec * 1_000_000 + self.us

    def texts(self):
        """Printable payload runs, a diagnostic heuristic."""
        return [m.group().decode("ascii") for m in re.finditer(rb"[ -~]{3,}", self.payload)]

    def entries(self):
        """Yield (type info, data) for plain verbose scalar, string and raw arguments."""
        if self.fmt is None or not self.fmt & 1:
            return
        order = "big" if self.htyp & 2 else "little"
        pos = 0
        for _ in range(self.argument_count):
            if pos + 4 > len(self.payload):
                return
            kind = int.from_bytes(self.payload[pos:pos + 4], order)
            pos += 4
            if kind in (0x200, 0x8200, 0x400):
                if pos + 2 > len(self.payload):
                    return
                size = int.from_bytes(self.payload[pos:pos + 2], order)
                pos += 2
            elif kind & ~15 in (0x10, 0x20, 0x40, 0x80) and 1 <= (kind & 15) <= 5:
                size = 1 << ((kind & 15) - 1)
            else:
                return
            if pos + size > len(self.payload):
                return
            yield kind, self.payload[pos:pos + size]
            pos += size

    def __repr__(self):
        return f"<Record @{self.off} {self.when()} app={self.appid_name} seq={self.seq} texts={self.texts()[:4]}>"


def iter_records(data, resync=True):
    """Walk declared lengths. Search for another storage header only after damage."""
    pos = 0
    while pos < len(data):
        if data[pos:pos + 4] == MAGIC and len(data) - pos >= 20:
            flags = data[pos + 16]
            length, = struct.unpack_from(">H", data, pos + 18)
            minimum = 4 + 4 * (flags & 0x1c).bit_count() + 10 * (flags & 1)
            end = pos + 16 + length
            if flags >> 5 == 1 and length >= minimum and end <= len(data):
                yield Record(pos, data[pos:end])
                pos = end
                continue
        if not resync:
            raise ValueError(f"invalid DLT v1 storage record at byte {pos}")
        pos = data.find(MAGIC, pos + 1)
        if pos < 0:
            break

def parse_file(path, resync=True):
    with open(path, "rb") as fh:
        return list(iter_records(fh.read(), resync=resync))

def file_stats(records):
    from collections import Counter
    apps = Counter(r.appid_name for r in records)
    fmts = Counter(r.fmt for r in records)
    text_recs = sum(1 for r in records if r.texts())
    secs = [r.sec for r in records]
    return {
        "n_records": len(records),
        "apps": dict(apps),
        "fmt": {hex(k) if k is not None else None: v for k, v in fmts.items()},
        "records_with_text": text_recs,
        "sec_min": min(secs) if secs else None,
        "sec_max": max(secs) if secs else None,
        "time_start": datetime.datetime.fromtimestamp(min(secs), datetime.timezone.utc).isoformat() if secs else None,
        "time_end": datetime.datetime.fromtimestamp(max(secs), datetime.timezone.utc).isoformat() if secs else None,
    }

def main():
    ap = argparse.ArgumentParser(description="Denso CP1 DLT parser")
    ap.add_argument("files", nargs="+", help=".dlt files (globs ok)")
    ap.add_argument("--stats", action="store_true", help="print per-file stats")
    ap.add_argument("--grep", help="only print records whose payload contains PATTERN")
    ap.add_argument("--timeline", action="store_true", help="sort+print time-ordered text events")
    ap.add_argument("--json", help="write decoded records to a JSONL file")
    args = ap.parse_args()

    files = []
    for pat in args.files:
        files.extend(sorted(glob.glob(pat)) if any(c in pat for c in "*?[") else [pat])

    all_recs = []
    for fn in files:
        recs = parse_file(fn)
        all_recs.extend(recs)
        if args.stats:
            print(f"# {fn}: {json.dumps(file_stats(recs))}")
        if args.json:
            with open(args.json, "a") as out:
                for r in recs:
                    out.write(json.dumps({
                        "file": fn, "off": r.off, "sec": r.sec, "us": r.us,
                        "seq": r.seq, "appid": r.appid.decode("latin1"),
                        "ctid": r.ctid.decode("latin1"), "fmt": r.fmt, "texts": r.texts(),
                    }) + "\n")

    if args.grep:
        pat = args.grep.encode()
        for r in all_recs:
            if pat in r.payload:
                w = r.when()
                print(f"{w:%Y-%m-%d %H:%M:%S.%f}"[:-3] if w else "?",
                      r.appid_name, r.texts())
    if args.timeline:
        evs = [(r.mono_us(), r) for r in all_recs if r.texts()]
        evs.sort(key=lambda x: x[0])
        for _, r in evs:
            w = r.when()
            print(f"{w:%Y-%m-%d %H:%M:%S.%f}"[:-3] if w else "?",
                  f"seq={r.seq:<4}", r.appid_name, r.texts())
    if not (args.stats or args.grep or args.timeline or args.json):
        for r in all_recs[:50]:
            print(r)

if __name__ == "__main__":
    main()