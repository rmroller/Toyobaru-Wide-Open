"""Build and run an isolated mac80211_hwsim and BlueZ radio companion."""
from contextlib import contextmanager
import gzip
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tarfile
import tempfile
import time
import urllib.request

from factory_runtime import deb_data


HERE = Path(__file__).resolve().parent
LOCK = HERE / "radio-packages.json"
INIT = HERE / "guest" / "radio-init.sh"


def package_bytes(cache, entry):
    path = cache / Path(entry["Filename"]).name
    if path.is_file():
        blob = path.read_bytes()
    else:
        with urllib.request.urlopen("https://archive.debian.org/debian/" + entry["Filename"], timeout=90) as response:
            blob = response.read()
    if hashlib.sha256(blob).hexdigest() != entry["SHA256"]:
        raise ValueError(f"Radio package checksum mismatch: {path.name}")
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
            temp.write(blob)
        Path(temp.name).replace(path)
    return blob


def write_initramfs(path, files):
    # Linux newc uses eight-character hex fields and four-byte record alignment.
    with gzip.open(path, "wb", compresslevel=3) as archive:
        for ino, (name, (mode, data)) in enumerate(files.items(), 1):
            encoded = name.encode() + b"\0"
            fields = (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(encoded), 0)
            header = b"070701" + "".join(f"{value:08x}" for value in fields).encode() + encoded
            archive.write(header)
            archive.write(bytes(-len(header) % 4))
            archive.write(data)
            archive.write(bytes(-len(data) % 4))


def prepare(vm):
    revision = hashlib.sha256(LOCK.read_bytes() + INIT.read_bytes() + Path(__file__).read_bytes()).hexdigest()[:16]
    target = vm / ("radio-" + revision)
    if target.is_dir():
        return target
    cache = vm / "radio-cache"
    cache.mkdir(exist_ok=True)
    manifest = json.loads(LOCK.read_text(encoding="utf-8"))
    directories = ("bin", "sbin", "dev", "etc", "lib", "lib/firmware", "lib64", "proc", "sys",
                   "run", "run/netns", "tmp", "modules", "var", "var/run")
    files = {name: (stat.S_IFDIR | 0o755, b"") for name in directories}
    print("Preparing virtual radio kernel and userspace", flush=True)
    with tempfile.TemporaryDirectory(prefix="radio-build-", dir=vm) as temp:
        stage = Path(temp) / "runtime"
        stage.mkdir()
        for entry in manifest["packages"].values():
            remaining = entry["files"].copy()
            with tarfile.open(fileobj=deb_data(package_bytes(cache, entry)), mode="r|*") as package:
                for member in package:
                    name = remaining.pop(member.name, None)
                    if name is None:
                        continue
                    if not member.isfile():
                        raise ValueError(f"Expected a regular file: {member.name}")
                    data = package.extractfile(member).read()
                    if name == "vmlinuz":
                        (stage / name).write_bytes(data)
                    else:
                        files[name] = (stat.S_IFREG | member.mode, data)
            if remaining:
                raise ValueError(f"Missing radio package members: {list(remaining)}")
        files["init"] = (stat.S_IFREG | 0o755, INIT.read_bytes().replace(b"\r\n", b"\n"))
        files["etc/modules"] = (stat.S_IFREG | 0o644, "\n".join(manifest["modules"]).encode() + b"\n")
        files["TRAILER!!!"] = (0, b"")
        write_initramfs(stage / "initramfs.gz", files)
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
    return target


@contextmanager
def companion(vm, qemu):
    runtime = prepare(vm)
    # Unique Unix-domain sockets connect only these two QEMU processes.
    with tempfile.TemporaryDirectory(prefix="gr86-rf-") as temp:
        lan, uart = (str(Path(temp) / name) for name in ("lan", "hci"))
        if max(len(lan.encode()), len(uart.encode())) >= 104:
            raise ValueError("Select a shorter temporary directory for the radio sockets")
        log = Path(tempfile.mkdtemp(prefix="radios-", dir=vm)) / "boot.log"
        print(f"Virtual radio diagnostics: {log}", flush=True)
        args = [qemu, "-machine", "q35,accel=whpx:tcg,kernel-irqchip=off" if os.name == "nt" else "q35,accel=tcg",
                "-smp", "1", "-m", "256", "-kernel", str(runtime / "vmlinuz"), "-initrd", str(runtime / "initramfs.gz"),
                "-append", "console=ttyS0 rdinit=/init panic=-1 loglevel=3", "-display", "none", "-monitor", "none",
                "-no-reboot", "-serial", "stdio", "-nic", "none",
                "-object", "rng-builtin,id=entropy", "-device", "virtio-rng-pci,rng=entropy",
                "-netdev", f"stream,id=lan,server=on,addr.type=unix,addr.path={lan}",
                "-device", "virtio-net-pci,netdev=lan,mac=02:86:00:00:00:02",
                "-device", "virtio-serial-pci,id=rfserial",
                "-chardev", f"socket,id=hci,path={uart},server=on,wait=off",
                "-device", "virtserialport,bus=rfserial.0,nr=1,name=gr86-hci,chardev=hci"]
        with log.open("wb") as output:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 45
                while proc.poll() is None and time.monotonic() < deadline:
                    if b"GR86_RADIOS_READY" in log.read_bytes():
                        break
                    time.sleep(0.15)
                else:
                    raise RuntimeError(f"Virtual radios did not start. See {log}")
                yield ["-netdev", f"stream,id=radios,server=off,addr.type=unix,addr.path={lan}",
                       "-device", "qemu-xhci,id=radio_usb,addr=0d",
                       "-device", "usb-net,bus=radio_usb.0,port=1,netdev=radios,mac=02:86:00:00:00:01",
                       "-chardev", f"socket,id=bthci,path={uart}", "-device", "isa-serial,index=1,chardev=bthci"]
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
