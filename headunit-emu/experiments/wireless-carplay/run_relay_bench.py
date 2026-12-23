"""Verify the relay bridges RFCOMM channel 18 to the gateway socket over simulated controllers."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
WORK = REPO / "local-files/local-data/firmware/us/a14"
CACHE = REPO / "local-files/local-data/emulation/linux-hmi/bench"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import firmware_vm
import radio_runtime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    keep = parser.parse_args().log
    revision = hashlib.sha256(radio_runtime.LOCK.read_bytes() + radio_runtime.INIT.read_bytes() +
                              Path(radio_runtime.__file__).read_bytes()).hexdigest()[:16]
    runtime = CACHE / ("radio-" + revision)
    entry, = [p for p in json.loads(radio_runtime.LOCK.read_text())["packages"].values()
              if "vmlinuz" in p["files"].values()]
    kernel_package = CACHE / "radio-cache" / Path(entry["Filename"]).name
    if not kernel_package.is_file() or not (runtime / "initramfs.gz").is_file():
        raise FileNotFoundError("This test requires the GR86 workspace's cached radio runtime and kernel package")
    blob = kernel_package.read_bytes()
    if hashlib.sha256(blob).hexdigest() != entry["SHA256"]:
        raise ValueError("cached radio kernel package checksum mismatch")
    mode = stat.S_IFREG
    files = {"bench-init": (mode | 0o755, (HERE / "start_relay.sh").read_bytes().replace(b"\r\n", b"\n"))}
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
    with tempfile.TemporaryDirectory(prefix="relay-bench-", dir=WORK) as tmp:
        stage = Path(tmp)
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2",
                        "-F", "raw", "-b", str(WORK / "carved/NAVILRFS/Linux_rfs.img"),
                        str(stage / "root.qcow2")], check=True)
        payload = stage / "relay.tar"
        with tarfile.open(payload, "w") as archive:
            for name in ("gr86_rfcomm_relay.py", "gr86_iap_agent.py", "verify_relay.py",
                         "verify_coagent.py", "verify_sdp_record.py", "pair_radio.py",
                         "start_relay_guest.sh"):
                archive.add(HERE / name, arcname=name)
        overlay = stage / "relay-overlay.gz"
        radio_runtime.write_initramfs(overlay, files)
        initrd = stage / "relay-initrd.gz"
        with initrd.open("wb") as target:
            for path in (runtime / "initramfs.gz", overlay):
                with path.open("rb") as source:
                    shutil.copyfileobj(source, target)
        devices = firmware_vm.drive(payload, "raw", "bench", "05", ",readonly=on") + [
            "-initrd", str(initrd), "-object", "rng-builtin,id=entropy",
            "-device", "virtio-rng-pci,rng=entropy"]
        log = stage / "relay-boot.log"
        firmware_vm.boot(stage, runtime / "vmlinuz", "console=ttyS0 rdinit=/bench-init panic=1 loglevel=3",
                         devices, log=log, snapshot=True, timeout=150)
        lines = log.read_text(errors="replace").splitlines()
        if keep:
            shutil.copyfile(log, keep)
            print("Guest log:", keep)
        if not {"RELAY_BENCH_EXIT=0", "GR86_GATEWAY_RELAY_VERIFIED"}.issubset(lines):
            raise RuntimeError("relay guest validation failed\n" + "\n".join(lines[-50:]))
        for line in lines:
            if line.startswith(("radio verified", "GR86_")):
                print(line)


if __name__ == "__main__":
    main()
