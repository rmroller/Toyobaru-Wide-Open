"""Read-only GR86 A14 file integrity checks. No extraction, mounting or updates.

From the GR86 directory, run either command with Python 3.10 or newer.

    python -B tools/a14_stock_usb.py --archive US/rb_update_2025_GR86_HU_A_14.zip
    python -B tools/a14_stock_usb.py --tree tmp/staged-root

Exit 0 means the six files and tree match. Exit 1 means a mismatch, extra USB
metadata directory or read failure. Exit 2 indicates invalid arguments. This
does not certify volume format, device compatibility or vehicle recovery.
"""

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import zipfile
import zlib


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "analysis/graphics/a14-stock-usb-hashes.json"
MANIFEST_SHA256 = "8564b929b55dc59c922796826c1669ead0fef51919b6c12aa24fd57f44889a29"
CHUNK = 4 << 20
USB_METADATA = {
    "system volume information", "$recycle.bin", "recycler", "recycled",
    ".spotlight-v100", ".trashes", ".fseventsd", ".temporaryitems",
}


class Rejected(Exception):
    """Only fixed diagnostic codes may be included in reports."""


def _check_kind(info, directory):
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (not directory and info.st_nlink != 1)):
        raise Rejected("unsafe_entry")


def _local(path, directory):
    """Reject links and device paths before opening a project file."""
    path = Path(path)
    if path.drive and not path.is_absolute():
        raise Rejected("unsafe_path")
    path = Path.cwd() / path
    try:
        parts = path.relative_to(ROOT).parts
    except ValueError:
        raise Rejected("unsafe_path") from None
    current = ROOT
    for part in parts:
        if (part in (".", "..") or ":" in part or "\\" in part
                or part.endswith((" ", ".")) or _reserved(part)):
            raise Rejected("unsafe_path")
        current = current / part
        _check_kind(current.lstat(), current != path or directory)
    if not parts and not directory:
        raise Rejected("unsafe_path")
    return path


def _reserved(part):
    if os.name != "nt":
        return False
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(part)
    return Path(part).is_reserved()  # Python 3.10 to 3.12


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


@contextmanager
def _reader(path, expected=None):
    path = _local(path, False)
    before = _identity(path.lstat())
    if expected is not None and expected != before:
        raise Rejected("changed_during_read")
    flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if _identity(os.fstat(stream.fileno())) != before:
            raise Rejected("changed_during_read")
        yield stream
        if (_identity(os.fstat(stream.fileno())) != before
                or _identity(path.lstat()) != before):
            raise Rejected("changed_during_read")


def _manifest():
    with _reader(MANIFEST) as stream:
        raw = stream.read(65536)
        if stream.read(1) or hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
            raise Rejected("manifest_mismatch")
    return json.loads(raw)


def _digest(stream, reference):
    digest = hashlib.sha256()
    left = reference["size"]
    while left:
        data = stream.read(min(left, CHUNK))
        if not data:
            raise Rejected("size_mismatch")
        digest.update(data)
        left -= len(data)
    if stream.read(1):
        raise Rejected("size_mismatch")
    if digest.hexdigest() != reference["sha256"]:
        raise Rejected("sha256_mismatch")


def _zip_entries(archive):
    for item in archive.infolist():
        directory = item.is_dir()
        name = item.filename.removesuffix("/") if directory else item.filename
        if (item.orig_filename != item.filename or "\\" in name or ":" in name
                or any(part in ("", ".", "..") for part in name.split("/"))):
            raise Rejected("unsafe_path")
        kind = stat.S_IFMT(item.external_attr >> 16)
        if (kind not in (0, stat.S_IFDIR if directory else stat.S_IFREG)
                or item.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or item.flag_bits & 1 or (directory and item.file_size)):
            raise Rejected("unsafe_entry")
        yield name, directory, item.file_size, item


def _tree_entries(root, folders, prefix=""):
    """Descend only through the known directories, never through extra content."""
    with os.scandir(_local(root / prefix, True)) as entries:
        for entry in entries:
            name = prefix + entry.name
            info = Path(entry.path).lstat()
            directory = stat.S_ISDIR(info.st_mode)
            _check_kind(info, directory)
            yield name, directory, info.st_size, _identity(info)
            if directory and name in folders:
                yield from _tree_entries(root, folders, name + "/")


def _verify_files(entries, reader, references, report):
    folders = {str(parent) for name in references
               for parent in PurePosixPath(name).parents if str(parent) != "."}
    issues = report["issues"]
    seen = set()
    files = {}
    metadata = {}
    for name, directory, size, token in entries(folders):
        folded = name.casefold()
        if folded in seen:
            issues["duplicate_path"] += 1
            continue
        seen.add(folded)
        if directory:
            if folded in USB_METADATA:
                report["usb_metadata_directories"] += 1
                metadata[name] = token
            elif name not in folders:
                issues["unexpected_directory"] += 1
        elif name not in references:
            issues["unexpected_file"] += 1
        else:
            files[name] = token
            if size != references[name]["size"]:
                issues["size_mismatch"] += 1
    missing = references.keys() - files.keys()
    if missing:
        issues["missing_file"] += len(missing)
    if issues:
        return
    for name, token in files.items():
        with reader(name, token) as stream:
            _digest(stream, references[name])
        report["files_verified"] += 1
        report["bytes_verified"] += references[name]["size"]
    if report["mode"] == "tree":
        # Detect replacement of already checked files and additions during hashing.
        after = {name: token for name, directory, _, token in entries(folders)
                 if not directory or name not in folders}
        if after != files | metadata:
            raise Rejected("changed_during_read")


def verify(path, *, archive=False):
    """Return a JSON-safe result without user paths, unknown names or raw errors."""
    report = dict(mode="archive" if archive else "tree", ok=False,
                  files_verified=0, bytes_verified=0,
                  usb_metadata_directories=0, issues=Counter())
    try:
        manifest = _manifest()
        references = {entry["path"]: entry for entry in manifest["files"]}
        if archive:
            with _reader(path) as stream:
                if os.fstat(stream.fileno()).st_size != manifest["archive"]["size"]:
                    raise Rejected("archive_size_mismatch")
                # Check the complete ZIP against the local pin before parsing it.
                _digest(stream, manifest["archive"])
                stream.seek(0)
                with zipfile.ZipFile(stream, "r") as source:
                    _verify_files(lambda _: _zip_entries(source),
                                  lambda _, item: source.open(item, "r"),
                                  references, report)
        else:
            root = Path(path)
            _verify_files(lambda folders: _tree_entries(root, folders),
                          lambda name, token: _reader(root / name, token),
                          references, report)
        report["ok"] = not report["issues"] and not report["usb_metadata_directories"]
    except Rejected as error:
        report["issues"][str(error)] += 1
    except (OSError, ValueError, EOFError, zipfile.BadZipFile, RuntimeError, zlib.error):
        report["issues"]["unreadable_input"] += 1
    return report


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Expected exactly one of --archive FILE or --tree DIRECTORY.\n")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--archive", help="Local original A14 ZIP")
    group.add_argument("--tree", "--root", help="Local root of the staged A14 files")
    args = parser.parse_args(argv)
    result = verify(args.archive if args.archive is not None else args.tree,
                    archive=args.archive is not None)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
