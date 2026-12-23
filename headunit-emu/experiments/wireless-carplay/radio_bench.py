"""Boot the stock userspace on the workspace's cached mac80211_hwsim kernel."""
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile

import firmware_vm
import radio_runtime


def verify_radio_guest(cache, stage, payload):
    revision = hashlib.sha256(radio_runtime.LOCK.read_bytes() + radio_runtime.INIT.read_bytes() +
                              Path(radio_runtime.__file__).read_bytes()).hexdigest()[:16]
    runtime = cache / ("radio-" + revision)
    entry, = [p for p in json.loads(radio_runtime.LOCK.read_text())["packages"].values()
              if "vmlinuz" in p["files"].values()]
    kernel_package = cache / "radio-cache" / Path(entry["Filename"]).name
    if not kernel_package.is_file() or not (runtime / "initramfs.gz").is_file():
        raise FileNotFoundError("This test requires the GR86 workspace's cached radio runtime and kernel package")
    blob = kernel_package.read_bytes()
    if hashlib.sha256(blob).hexdigest() != entry["SHA256"]:
        raise ValueError("cached radio kernel package checksum mismatch")
    mode = stat.S_IFREG
    files = {"bench-init": (mode | 0o755, (Path(__file__).parent / "start_radio.sh").read_bytes().replace(b"\r\n", b"\n"))}
    modules = {"crc32c_generic", "mbcache", "jbd2", "ext4", "virtio_blk", "rfcomm"}
    with tarfile.open(fileobj=radio_runtime.deb_data(blob), mode="r|*") as package:
        for member in package:
            path = Path(member.name)
            if path.suffix == ".ko" and path.stem in modules:
                files["modules/" + path.name] = (mode | 0o644, package.extractfile(member).read())
                modules.remove(path.stem)
    if modules:
        raise ValueError("missing bench kernel modules: " + str(sorted(modules)))
    files["TRAILER!!!"] = (0, b"")
    overlay = stage / "radio-overlay.gz"
    radio_runtime.write_initramfs(overlay, files)
    initrd = stage / "wireless-initrd.gz"
    with initrd.open("wb") as target:
        for path in (runtime / "initramfs.gz", overlay):
            with path.open("rb") as source:
                shutil.copyfileobj(source, target)
    log = stage / "wireless-boot.log"
    devices = firmware_vm.drive(payload, "raw", "bench", "05", ",readonly=on") + [
        "-initrd", str(initrd), "-object", "rng-builtin,id=entropy", "-device", "virtio-rng-pci,rng=entropy"]
    try:
        firmware_vm.boot(stage, runtime / "vmlinuz", "console=ttyS0 rdinit=/bench-init panic=1 loglevel=3",
                         devices, log=log, snapshot=True, timeout=150)
    except subprocess.TimeoutExpired as exc:
        tail = log.read_text(errors="replace").splitlines()[-30:]
        raise RuntimeError("wireless guest timed out\n" + "\n".join(tail)) from exc
    lines = log.read_text(errors="replace").splitlines()
    if not {"RADIO_EXIT=0", "GR86_WIFI_ASSOCIATION_VERIFIED", "GR86_BLUETOOTH_HANDOFF_VERIFIED",
            "GR86_WIRELESS_HANDOFF_VERIFIED", "GR86_DISCOVERY_VERIFIED"}.issubset(lines):
        raise RuntimeError("wireless VM validation failed\n" + "\n".join(lines[-65:]))
    for line in lines:
        if line.startswith(("radio verified", "discovery verified", "GR86_")):
            print(line)
