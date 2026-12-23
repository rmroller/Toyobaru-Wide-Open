"""Read-only source verification plus optional local fixture tests. No VM is started."""
import argparse
import ast
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent


def verify(root=ROOT):
    manifest = root / "SHA256SUMS"
    if manifest.resolve(strict=True) != manifest:
        raise ValueError("Redirected SHA256SUMS")
    seen = set()
    for line in manifest.read_text("utf-8").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([a-zA-Z0-9+@._/-]+)", line)
        if not match:
            raise ValueError("Malformed SHA256SUMS")
        expected, name = match.groups()
        rel = PurePosixPath(name)
        if (rel.is_absolute() or ".." in rel.parts or str(rel) != name or name.casefold() in seen
                or rel.parts[0].casefold() in {"tmp", "us", "sha256sums"}):
            raise ValueError("Unexpected path in SHA256SUMS")
        seen.add(name.casefold())
        path = root / rel
        if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("Not a local file: " + name)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Changed source: " + name)
        if path.suffix == ".py":
            ast.parse(data.decode("utf-8-sig"), filename=name)
    required = {"readme.md", "virtual.md", "verify.py", "images/readme.md", "images/prepare.py",
                "qemu/readme.md", "tools/graphics/start_a14_home.ps1", "tools/graphics/run_pair_whpx.py",
                "tools/graphics/portable/usb_observer.py", "tools/graphics/portable/prepare_graphics.py"}
    if required - seen:
        raise ValueError("Incomplete handoff: " + ", ".join(sorted(required - seen)))
    print(f"Verified {len(seen)} source files and parsed all packaged Python.", flush=True)


def test(root=ROOT):
    os.chdir(root)
    tmp = root / "tmp"
    if tmp.resolve() != tmp or os.path.lexists(tmp / "qemu_slot.lock"):
        raise ValueError("Run tests before starting a VM in an unlinked workspace")
    tmp.mkdir(exist_ok=True)
    for key in ("TMPDIR", "TEMP", "TMP"):
        os.environ[key] = str(tmp)
    tempfile.tempdir = str(tmp)
    sys.dont_write_bytecode = True
    # Ubuntu 22.04 has Python 3.10. Provide the context cleanup API added in 3.11.
    if not hasattr(unittest.TestCase, "enterContext"):
        def enter_context(case, cm):
            value = type(cm).__enter__(cm)
            case.addCleanup(type(cm).__exit__, cm, None, None, None)
            return value
        unittest.TestCase.enterContext = enter_context
    sys.path.insert(0, str(root))
    tests = unittest.defaultTestLoader.discover("tools/graphics/tests", pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=1).run(tests)
    if result.testsRun < 350 or not result.wasSuccessful():
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="Also run the offline fixture and unit tests")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("Use Python 3.10 or later for verification and 3.12 x64 for Windows launch")
    verify()
    if args.test:
        test()


if __name__ == "__main__":
    main()
