"""Verify the CarPlay firewall re-apply service under stock systemd sequencing.

Boots the linux-hmi factory runtime (full stock systemd boot to
multi-user.target) with the FEAT-001 gr86-cplay-firewall pair installed and
enabled in a pre-boot init=/bin/sh step, then hands off to /sbin/init. A
one-shot bench unit records the tcf unit states, deletes the CarPlay block
(simulated tcf_network_manager clobber) and verifies the re-apply loop
restores it within 20 s. Additive bench; no shared file changes.
"""
import argparse
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TASK = REPO / ".agents/tasks/wireless-ap-bringup"
VM = REPO / "local-files/local-data/emulation/linux-hmi/bench"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import factory_runtime
import firmware_vm


def add_text(archive, path, arcname, mode=0o755):
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    item = tarfile.TarInfo(arcname)
    item.mode, item.size = mode, len(data)
    archive.addfile(item, io.BytesIO(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    args = parser.parse_args()
    if not (VM / "root.qcow2").is_file() or not (VM / "inputs.json").is_file():
        raise FileNotFoundError(
            "This test requires the GR86 linux-hmi bench VM; build it with firmware_vm.py: "
            "python emulation/linux-hmi/firmware_vm.py build local-data/emulation/linux-hmi/bench "
            "--kernel <bzImage> --rootfs <Linux_rfs.img> --display-runtime <display.tar.gz>")
    kernel = VM / json.loads((VM / "inputs.json").read_text())["kernel"]["path"]
    factory = factory_runtime.prepare(VM, kernel, firmware_vm.boot, firmware_vm.drive,
                                      firmware_vm.tool, firmware_vm.BOOT, firmware_vm.require_marker)
    with tempfile.TemporaryDirectory(prefix="firewall-bench-", dir=VM) as tmp:
        stage = Path(tmp)
        payload = stage / "firewall.tar"
        with tarfile.open(payload, "w") as archive:
            for name in ("firewall_bench_install.sh", "firewall_bench_check.sh"):
                add_text(archive, HERE / name, name)
            add_text(archive, HERE / "gr86-cplay-firewall-bench.service",
                     "gr86-cplay-firewall-bench.service", mode=0o644)
            for name in ("gr86-cplay-firewall.sh", "gr86-cplay-firewall.service"):
                add_text(archive, TASK / "payload" / name, name,
                         mode=0o755 if name.endswith(".sh") else 0o644)
        command = (firmware_vm.BOOT + " gr86.factory=1 " + firmware_vm.SYSTEMD +
                   ' init=/bin/sh -- -c "mkdir -p /opt/firewall-bench && cd /opt/firewall-bench && '
                   'tar xf /dev/vdb && /bin/sh firewall_bench_install.sh && exec /sbin/init"')
        log = stage / "boot.log"
        devices = factory_runtime.devices(factory, firmware_vm.drive, payload=payload, snapshot=True)
        try:
            firmware_vm.boot(factory, kernel, command, devices, log=log, snapshot=True, timeout=420)
        except subprocess.TimeoutExpired as exc:
            tail = log.read_text(errors="replace").splitlines()[-30:]
            raise RuntimeError("firewall bench guest timed out\n" + "\n".join(tail)) from exc
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        if "GR86_FIREWALL_REAPPLY_VERIFIED" not in lines:
            raise RuntimeError("firewall re-apply validation failed\n" + "\n".join(lines[-65:]))
        for line in lines:
            if "firewall bench" in line or "GR86_FIREWALL" in line:
                print(line)


if __name__ == "__main__":
    main()
