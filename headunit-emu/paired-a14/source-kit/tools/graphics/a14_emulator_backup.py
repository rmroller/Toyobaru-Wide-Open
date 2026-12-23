"""Archive and restore the eight retained files of a stopped A14 Linux run.

The qcow2 root retains its pinned backing file. This cannot capture temporary
WHPX root snapshots, the QNX RAM card, USB media or the physical head unit.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp"
FILES = ("root.qcow2", "vdb.img", "vdc.img", "vdd.img",
         "vde.img", "vdf.img", "vdg.img", "vdh.img")
ALLOWED = re.compile(r"stock-linux-pair\.[A-Za-z0-9]{8}\Z")


def safe_directory(path):
    path = Path(path).resolve(strict=True)
    if path.parent != TMP or not ALLOWED.fullmatch(path.name):
        raise ValueError("expected a private GR86 paired-disk directory")
    if path.is_symlink() or not path.is_dir():
        raise ValueError("linked or missing directory")
    return path


def safe_file(path):
    data = path.lstat()
    if not stat.S_ISREG(data.st_mode) or data.st_nlink != 1:
        raise ValueError("expected a private regular file")
    return data.st_size


def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(4 * 1024 * 1024):
            h.update(block)
    return h.hexdigest()


def backing(path):
    result = subprocess.run(["qemu-img", "info", "--output=json", "-f", "qcow2",
                             str(path)], capture_output=True, check=True, text=True)
    info = json.loads(result.stdout)
    source = Path(info["backing-filename"]).resolve(strict=True)
    if source.parent.parent != TMP or not ALLOWED.fullmatch(source.parent.name):
        raise ValueError("root backing file escapes private workspace")
    if source.name != "root-air-transmitter.img" or source.is_symlink():
        raise ValueError("unexpected root backing file")
    return source


def require_idle():
    if os.path.lexists(TMP / "qemu_slot.lock"):
        raise ValueError("paired QEMU session still reserved")


def read_index(source):
    names = source.namelist()
    if len(names) != len(FILES) + 1 or set(names) != set(FILES) | {"manifest.json"}:
        raise ValueError("backup entries differ")
    if source.getinfo("manifest.json").file_size > 64 * 1024:
        raise ValueError("unexpected backup manifest size")
    manifest = json.loads(source.read("manifest.json"))
    if manifest.get("format") != 1 or set(manifest["files"]) != set(FILES):
        raise ValueError("backup manifest differs")
    for name in FILES:
        entry = manifest["files"][name]
        if (entry["size"] != source.getinfo(name).file_size or
                not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])):
            raise ValueError("unexpected backup entry metadata")
    return manifest


def verify_archive(archive, expected):
    with zipfile.ZipFile(archive) as source:
        if read_index(source) != expected:
            raise ValueError("backup index changed on disk")
        for name in FILES:
            h = hashlib.sha256()
            with source.open(name) as stream:
                while block := stream.read(4 * 1024 * 1024):
                    h.update(block)
            if h.hexdigest() != expected["files"][name]["sha256"]:
                raise ValueError("archive readback differs for " + name)


def make_backup(source, archive):
    require_idle()
    source = safe_directory(source)
    archive = Path(archive).resolve()
    if archive.parent != TMP / "usb-stock-tools" or archive.exists():
        raise ValueError("backup must be a fresh file in tmp/usb-stock-tools")
    if (source / "whpx-owner").read_text().strip() != "WHPX Linux disposable peer":
        raise ValueError("not a disposable paired guest")
    base = backing(source / "root.qcow2")
    manifest = {"format": 1, "scope": "stopped-linux-files-only",
                "base": {"sha256": digest_file(base),
                                      "name": base.parent.name},
                "files": {}}
    for name in FILES:
        path = source / name
        manifest["files"][name] = {"size": safe_file(path), "sha256": digest_file(path)}
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=1, allowZip64=True) as result:
        for name in FILES:
            result.write(source / name, arcname=name)
        result.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
    verify_archive(archive, manifest)
    print("backup readback verified", len(FILES), archive.stat().st_size)
    return archive


def restore_backup(archive, destination):
    require_idle()
    archive = Path(archive).resolve(strict=True)
    if archive.parent != TMP / "usb-stock-tools" or archive.is_symlink():
        raise ValueError("backup must be in tmp/usb-stock-tools")
    destination = Path(destination).resolve()
    if destination.parent != TMP or not ALLOWED.fullmatch(destination.name):
        raise ValueError("restore target must be a private paired-disk directory")
    if destination.exists():
        raise ValueError("restore target already exists")
    with zipfile.ZipFile(archive) as source:
        manifest = read_index(source)
        if not ALLOWED.fullmatch(manifest["base"]["name"]):
            raise ValueError("unexpected backing directory name")
        base = safe_directory(TMP / manifest["base"]["name"]) / "root-air-transmitter.img"
        safe_file(base)
        if digest_file(base) != manifest["base"]["sha256"]:
            raise ValueError("root backing file changed")
        destination.mkdir()
        for name in FILES:
            record = manifest["files"][name]
            h = hashlib.sha256()
            count = 0
            with source.open(name) as input_file, (destination / name).open("xb") as output:
                while block := input_file.read(4 * 1024 * 1024):
                    h.update(block)
                    output.write(block)
                    count += len(block)
            if count != record["size"] or h.hexdigest() != record["sha256"]:
                raise ValueError("restored block device differs")
        (destination / "whpx-owner").write_text("WHPX Linux disposable peer\n")
        if backing(destination / "root.qcow2") != base:
            raise ValueError("restored root uses a different base")
    print("restore verified", len(FILES), destination.name)


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--backup", type=Path)
    actions.add_argument("--restore", action="store_true")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    if args.backup:
        if args.destination:
            parser.error("--destination is for restore")
        make_backup(args.backup, args.archive)
    else:
        if not args.destination:
            parser.error("--destination is required for restore")
        restore_backup(args.archive, args.destination)


if __name__ == "__main__":
    main()
