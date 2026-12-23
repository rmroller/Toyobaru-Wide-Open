"""Verify the stock _airplay._tcp advertiser needs no interface binding (risk 4).

Boots the stock v14 userspace with the receiver on a deliberately disallowed
interface name, then renames it into the mdnsd.conf allowlist. Additive bench;
reuses the discovery bench's guest, NIC pair and DLT-context shim pattern.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
WORK = REPO / "local-files/local-data/firmware/us/a14"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import firmware_vm
from run_discovery import add_network_bench, network_devices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    keep = parser.parse_args().log
    with tempfile.TemporaryDirectory(prefix="carplay-bonjour-", dir=WORK) as tmp:
        stage = Path(tmp)
        stock = WORK / "carved/NAVILRFS/Linux_rfs.img"
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2",
                        "-F", "raw", "-b", str(stock), str(stage / "root.qcow2")], check=True)
        payload = stage / "bonjour.tar"
        zig = REPO / "local-files/local-data/tools/cross/ziglang/zig.exe"
        with tarfile.open(payload, "w") as archive:
            add_network_bench(archive, stage, zig)  # log_contexts.so + shared helpers
            archive.add(HERE / "verify_bonjour.py", arcname="verify_bonjour.py")
            archive.add(HERE / "start_bonjour.sh", arcname="start_bonjour.sh")
        command = (firmware_vm.BOOT + ' init=/bin/sh -- -c "mkdir -p /opt/bonjour-test && '
                   'cd /opt/bonjour-test && tar xf /dev/vdb && exec /bin/sh start_bonjour.sh"')
        devices = firmware_vm.drive(payload, "raw", "fixture", "05", ",readonly=on")
        devices += network_devices()
        log = stage / "boot.log"
        firmware_vm.boot(stage, WORK / "carved/NAVIHVOS/bzImage", command, devices,
                         log=log, snapshot=True, timeout=150)
        lines = log.read_text(errors="replace").splitlines()
        if keep:
            shutil.copyfile(log, keep)
            print("Guest log:", keep)
        if "BONJOUR_EXIT=0" not in lines or "GR86_BONJOUR_INTERFACE_VERIFIED" not in lines:
            raise RuntimeError("guest verification failed\n" + "\n".join(lines[-55:]))
        for line in lines:
            if line.startswith(("bonjour verified", "GR86_BONJOUR_INTERFACE_VERIFIED")):
                print(line)


if __name__ == "__main__":
    main()
