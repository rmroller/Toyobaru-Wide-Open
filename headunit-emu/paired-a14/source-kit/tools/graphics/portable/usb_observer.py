"""Verify the stock USB observers already embedded in the local virtual receiver."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[3]
SIZE = 3_670_016_000
BOARD = "TG1CMM-A14-FHI-VMware"
OBSERVERS = ("usb-summary.sh", "usb-stock-summary.sh", "serial-summary.sh")


def regular(path):
    if (path.is_symlink() or path.resolve(strict=True) != path
            or not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Expected a local regular file: " + path.name)
    return path


def idle(root):
    lock = root / "tmp/qemu_slot.lock"
    if lock.exists() or lock.is_symlink():
        raise ValueError("Finish the active emulator run first")


def chain(root):
    parent = None
    seen = set()
    for tag in ("projection", "tel-profile", "receiver"):
        pin = root / "tmp/a14-home" / (tag + ".json")
        item = json.loads(regular(pin).read_text("utf-8-sig"))
        if tag == "projection":
            if item["board"] != BOARD:
                raise ValueError("Unexpected board")
        elif item["base_sha256"].lower() != parent:
            raise ValueError("Stale base for " + tag)
        name = item["linux"]["file"]
        expected = item["linux"]["sha256"].lower()
        if (not re.fullmatch(r"tmp/stock-linux-pair\.[a-zA-Z0-9]{8}/root-air-transmitter\.img", name)
                or name in seen or not re.fullmatch("[a-f0-9]{64}", expected)):
            raise ValueError("Unexpected root image in " + tag)
        seen.add(name)
        path = regular(root / name)
        if path.stat().st_size != SIZE:
            raise ValueError("Unexpected size in " + tag)
        with path.open("rb") as stream:
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(4 << 20), b""):
                h.update(block)
        if h.hexdigest() != expected:
            raise ValueError("Changed image in " + tag)
        parent = expected
        print("Verified", tag, flush=True)
    return path, {"base_sha256": parent, "linux": {"file": name, "sha256": parent}}


def verify_snapshot(root, path):
    with tempfile.TemporaryDirectory(dir=root / "tmp") as temp:
        dump = Path(temp) / "snapshot"
        subprocess.run(["debugfs", "-R", f"dump /opt/gr86-emulator/gr86-state-snapshot.sh {dump}", path],
                       check=True)
        snapshot = regular(dump).read_bytes()
    if snapshot != regular(path.parent / "snapshot").read_bytes():
        raise ValueError("Receiver observer disagrees with its staging record")
    src = root / "tools/graphics/stock_systemd_adapter/observe"
    for name in OBSERVERS:
        data = regular(src / name).read_bytes()
        if not data or snapshot.count(data) != 1:
            raise ValueError("Missing or duplicate observer in receiver. Rebuild the projection with USB observation enabled.")
    subprocess.run(["sh", "-n"], input=snapshot, check=True)


def prepare(root):
    idle(root)
    path, payload = chain(root)
    verify_snapshot(root, path)
    idle(root)
    output = root / "tmp/a14-home/usb-stock.json"
    if output.exists() or output.is_symlink():
        if json.loads(regular(output).read_text("utf-8-sig")) != payload:
            raise ValueError("Different usb-stock.json already exists. Retain it with its previous build.")
    else:
        with output.open("x", encoding="ascii") as stream:
            json.dump(payload, stream, separators=(",", ":"))
            stream.write("\n")
    print("Verified receiver and recorded tmp/a14-home/usb-stock.json. No image was changed.")


if __name__ == "__main__":
    if len(sys.argv) != 1 or sys.platform != "linux" or re.search(r"[\s,]", os.fspath(ROOT)):
        raise SystemExit("Use Ubuntu in a short, space-free workspace with no arguments")
    prepare(ROOT)
