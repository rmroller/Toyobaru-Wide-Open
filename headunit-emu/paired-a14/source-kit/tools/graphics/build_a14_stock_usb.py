"""Build an emulator-only USB image from the untouched official A14 ZIP.

Linux/WSL helper. The 16 GiB NTFS disk exists in anonymous RAM until qemu-img
compresses it to a qcow2 file inside this project. No host device is opened.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "analysis/graphics/a14-stock-usb-hashes.json"
MANIFEST_SHA256 = "8564b929b55dc59c922796826c1669ead0fef51919b6c12aa24fd57f44889a29"
ARCHIVE = ROOT / "US/rb_update_2025_GR86_HU_A_14.zip"
OUTPUT = ROOT / "tmp/usb-stock-tools/a14-official-update.qcow2"
STREAM = ROOT / "tmp/usb-stock-tools/stream"
TOTAL = 16 * 1024**3
OFFSET = 1024**2
CHUNK = 4 * 1024**2


def run(arguments, **kwargs):
    return subprocess.run([str(item) for item in arguments], check=True, **kwargs)


def private_fd(label, size):
    fd = os.memfd_create(label, os.MFD_ALLOW_SEALING)
    os.ftruncate(fd, size)
    fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK)
    return fd


def fd_path(fd):
    return f"/proc/self/fd/{fd}"


def readback(path, expected):
    # Read a separate RAM copy of the final partition. This deliberately
    # includes the qcow2 conversion and NTFS layer in the integrity test.
    with os.fdopen(os.memfd_create("a14-ntfs-verify"), "w+b") as mem:
        fd = mem.fileno()
        run(["qemu-img", "dd", "-f", "qcow2", "-O", "raw", "bs=1048576",
             "skip=1", f"if={path}", "of="+fd_path(fd)], pass_fds=(fd,),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.fstat(fd).st_size != TOTAL-OFFSET:
            raise ValueError("Unexpected final partition capacity")
        for name, spec in expected.items():
            with subprocess.Popen(["ntfscat", "-f", fd_path(fd), "/" + name],
                                  pass_fds=(fd,), stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as proc:
                h = hashlib.sha256()
                size = 0
                while chunk := proc.stdout.read(CHUNK):
                    h.update(chunk)
                    size += len(chunk)
                if proc.wait() or size != spec["size"] or h.hexdigest() != spec["sha256"]:
                    raise ValueError("Stock USB member failed independent readback")
        print(f"Verified {len(expected)} stock members through the final NTFS partition", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, default=ARCHIVE)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if sys.platform != "linux":
        raise SystemExit("Run in WSL or Linux")
    if OUTPUT.resolve() != OUTPUT or OUTPUT.is_symlink():
        raise SystemExit("Redirected output path")
    raw_manifest = MANIFEST.read_bytes()
    if hashlib.sha256(raw_manifest).hexdigest() != MANIFEST_SHA256:
        raise SystemExit("Expected the pinned complete stock manifest")
    manifest = json.loads(raw_manifest)
    expected = {item["path"]: item for item in manifest["files"]}
    if args.verify_only:
        if not OUTPUT.is_file():
            raise SystemExit("No stock image to verify")
        run(["qemu-img", "check", "-f", "qcow2", OUTPUT])
        readback(OUTPUT, expected)
        return
    if OUTPUT.exists():
        raise SystemExit("Output already exists, refusing to overwrite")
    if not args.zip.is_file():
        raise SystemExit("Expected a regular official ZIP")
    h = hashlib.sha256()
    with args.zip.open("rb") as source:
        while block := source.read(CHUNK):
            h.update(block)
    if h.hexdigest() != manifest["archive"]["sha256"] or args.zip.stat().st_size != manifest["archive"]["size"]:
        raise SystemExit("Archive integrity mismatch")
    with zipfile.ZipFile(args.zip) as archive:
        members = {info.filename: info for info in archive.infolist() if not info.is_dir()}
        if members.keys() != expected.keys():
            raise SystemExit("ZIP member list mismatch")
        vol = private_fd("gr86-stock-ntfs", TOTAL - OFFSET)
        try:
            run(["mkntfs", "-Q", "-F", "-q", "-s", "512", "-p", "2048",
                 "-H", "255", "-S", "63", "-L", "A14LAB", fd_path(vol)],
                pass_fds=(vol,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for parent, name in [("/", "AUDIO"), ("/AUDIO", "02"), ("/", "MSOC"),
                                 ("/MSOC", "T41CMM"), ("/MSOC", "TG1CMM"),
                                 ("/MSOC", "TJ1CMM")]:
                run([STREAM, vol, "add", parent, name, -1], pass_fds=(vol,))
            for path, record in expected.items():
                info = members[path]
                if info.file_size != record["size"]:
                    raise SystemExit("ZIP member size mismatch")
                source_fd = private_fd("gr86-zip-member", record["size"])
                try:
                    actual = hashlib.sha256()
                    written = 0
                    with archive.open(info) as source:
                        while block := source.read(CHUNK):
                            actual.update(block)
                            view = memoryview(block)
                            while view:
                                n = os.pwrite(source_fd, view, written)
                                written += n
                                view = view[n:]
                    if written != record["size"] or actual.hexdigest() != record["sha256"]:
                        raise SystemExit("ZIP member hash mismatch")
                    run(["ntfscp", "-f", fd_path(vol), fd_path(source_fd), "/" + path],
                        pass_fds=(vol, source_fd), stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                    print("staged", path, record["size"], flush=True)
                finally:
                    os.close(source_fd)
            mbr = private_fd("gr86-stock-mbr", OFFSET)
            try:
                table = bytearray(512)
                # One standard NTFS partition starting at sector 2048.
                struct.pack_into("<BBBBBBBBII", table, 446,
                                 0, 0x20, 0x21, 0, 7, 0xFE, 0xFF, 0xFF,
                                 2048, (TOTAL - OFFSET) // 512)
                table[510:512] = bytes((0x55, 0xAA))
                os.pwrite(mbr, table, 0)
                run(["qemu-img", "convert", "-f", "raw", "-O", "qcow2", "-c",
                     "-o", "cluster_size=65536", fd_path(mbr), fd_path(vol), OUTPUT],
                    pass_fds=(mbr, vol))
            finally:
                os.close(mbr)
        finally:
            os.close(vol)
    run(["qemu-img", "check", "-f", "qcow2", OUTPUT])
    readback(OUTPUT, expected)
    run(["qemu-img", "info", "-f", "qcow2", OUTPUT])
    print("complete", OUTPUT, flush=True)


if __name__ == "__main__":
    main()
