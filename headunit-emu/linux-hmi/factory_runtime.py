"""Provision stock Linux IVI services on a private copy of the bench overlay."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import urllib.request


HERE = Path(__file__).resolve().parent
LOCK = HERE / "mesa-packages.json"
MODULES = {"tablet-touch.so": "opt/gr86-display/usr/lib/weston/tablet-touch.so",
           "service-listener.so": "opt/gr86-bench/service-listener.so"}
SCRIPTS = ("console.sh", "display.sh", "scanout.py", "factory-install.sh", "factory-air.sh", "tablet.py",
           "inventory.sh", "home-frame.py", "firmware-hmi.py", "offline_audio.py", "ivi-display.py", "hmi-libraries.sha256",
           "front_panel.py", "gr86-bench.service", "radio-link.sh", "radio-check.py", "offline_settings.py")
VOLUMES = (("appdata", "09", "256M"), ("pdm", "0a", "128M"), ("log", "0b", "256M"))


def deb_data(blob):
    if not blob.startswith(b"!<arch>\n"):
        raise ValueError("Invalid Debian package archive")
    offset = 8
    while offset + 60 <= len(blob):
        header = blob[offset:offset + 60]
        size = int(header[48:58])
        offset += 60
        if header[:16].rstrip(b" /").startswith(b"data.tar"):
            return io.BytesIO(blob[offset:offset + size])
        offset += size + size % 2
    raise ValueError("Debian archive has no data member")


def package_data(cache, package):
    relative = package["Filename"]
    path = cache / Path(relative).name
    if path.is_file():
        blob = path.read_bytes()
    else:
        with urllib.request.urlopen("https://archive.debian.org/debian/" + relative, timeout=60) as response:
            blob = response.read()
    if hashlib.sha256(blob).hexdigest() != package["SHA256"]:
        raise ValueError(f"Package checksum mismatch: {path}")
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as f:
            f.write(blob)
        os.replace(f.name, path)
    return deb_data(blob)


def make_payload(path, cache):
    cache.mkdir(parents=True, exist_ok=True)
    packages = json.loads(LOCK.read_text(encoding="utf-8"))
    with tarfile.open(path, "w") as output:
        for package in packages.values():
            with tarfile.open(fileobj=package_data(cache, package)) as archive:
                for member, name in package["files"].items():
                    with archive.extractfile(member) as library:
                        item = tarfile.TarInfo("opt/gr86-gl/lib/" + name)
                        item.size = library.seek(0, os.SEEK_END)
                        library.seek(0)
                        output.addfile(item, library)
        for name in SCRIPTS:
            data = (HERE / "guest" / name).read_bytes().replace(b"\r\n", b"\n")
            item = tarfile.TarInfo("opt/gr86-bench/" + name)
            item.mode, item.size = (0o644 if name.endswith((".sha256", ".service")) else 0o755), len(data)
            output.addfile(item, io.BytesIO(data))
        for name, destination in MODULES.items():
            path = HERE / "guest" / name
            module = tarfile.TarInfo(destination)
            module.size = path.stat().st_size
            with path.open("rb") as binary:
                output.addfile(module, binary)


def devices(directory, drive, *, payload=None, snapshot=False):
    # Keep the factory disk names stable. vdb and vdc reserve the second root
    # and catalog slots. Their read-only placeholders carry no factory data.
    args = drive(payload or directory / "reserved.raw", "raw", "gr86-slot-b", "05", ",readonly=on")
    args += drive(directory / "reserved.raw", "raw", "gr86-catalog-slot", "06", ",readonly=on")
    for name, slot, _ in VOLUMES:
        args += drive(directory / (name + ".qcow2"), "qcow2", "gr86-" + name, slot,
                      ",snapshot=on" if snapshot else "")
    return args


def prepare(vm, kernel, boot, drive, tool, boot_options, require_marker, cache=None):
    dest = vm / "factory"
    sources = [LOCK, *(HERE / "guest" / name for name in (*SCRIPTS, *MODULES))]
    revision = hashlib.sha256(b"\0".join(path.read_bytes() for path in sources)).hexdigest()
    stamp = dest / "revision"
    if stamp.is_file() and stamp.read_text().strip() == revision:
        return dest
    new = not dest.exists()
    stage = Path(tempfile.mkdtemp(prefix="factory-build-", dir=vm)) if new else dest
    print(f"Preparing factory IVI runtime in {stage}", flush=True)
    if new:
        source = vm / "root.qcow2"
        info = json.loads(subprocess.check_output([tool("qemu-img"), "info", "--output=json", str(source)]))
        subprocess.run([tool("qemu-img"), "convert", "-f", "qcow2", "-O", "qcow2",
                        "-B", info["full-backing-filename"], "-F", info["backing-filename-format"],
                        str(source), str(stage / "root.qcow2")], check=True)
        (stage / "reserved.raw").write_bytes(bytes(4096))
        for name, _, size in VOLUMES:
            subprocess.run([tool("qemu-img"), "create", "-f", "qcow2", str(stage / (name + ".qcow2")),
                            size], check=True)
    with tempfile.TemporaryDirectory(dir=stage) as temp:
        payload = Path(temp) / "factory.tar"
        make_payload(payload, cache or vm / "mesa-cache")
        cmdline = boot_options + (" gr86.newvolumes=1" if new else "") + (
            ' init=/bin/sh -- -c "cd / && tar xf /dev/vdb && exec /bin/sh /opt/gr86-bench/factory-install.sh"')
        log = stage / "install.log"
        boot(stage, kernel, cmdline, devices(stage, drive, payload=payload), log=log, timeout=240)
        require_marker(log, "GR86_FACTORY_INSTALLED")
    (stage / "revision").write_text(revision + "\n")
    if new:
        stage.rename(dest)
    return dest
