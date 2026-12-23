"""Prove the 0x5702 answer carries the real steps 1-7 AP profile on the original US v14 snapshot."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
WORK = REPO / "local-files/local-data/firmware/us/a14"
STOCK = WORK / "carved/NAVILRFS/Linux_rfs.img"
KERNEL = WORK / "carved/NAVIHVOS/bzImage"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import firmware_vm
from run_bench import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
    parser.add_argument("--seven-zip", default=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="credential-bench-", dir=WORK) as tmp:
        stage = Path(tmp)
        paths = ("lib64/libipod-iap2-session.so", "lib64/libipod-iap2-interface.so",
                 "usr/lib64/libcrypto.so.1.0.2")
        libraries = [stage / Path(path).name for path in paths]
        for path, library in zip(paths, libraries):
            with library.open("wb") as output:
                subprocess.run([args.seven_zip, "x", "-so", str(STOCK),
                                os.path.normpath(path)], stdout=output, check=True)
        build(args.zig, stage, libraries, "wifi_reply_send.so")
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2",
                        "-F", "raw", "-b", str(STOCK), str(stage / "root.qcow2")], check=True)
        payload = stage / "credential.tar"
        startup = stage / "start.sh"
        startup.write_bytes(b"export PATH=/usr/sbin:/usr/bin:/sbin:/bin\n"
                            b"mount -t proc proc /proc && mount -t sysfs sysfs /sys && "
                            b"mount -t tmpfs tmpfs /var/volatile && "
                            b"mkdir -p /var/volatile/tmp /var/volatile/run && "
                            b"python3 -u verify_ap_credential.py ./wifi_reply_send.so "
                            b"ap-profile.json ap-cfg.txt\n"
                            b"echo CREDENTIAL_BENCH_EXIT=$?\nsync\npoweroff -f\n")
        with tarfile.open(payload, "w") as archive:
            archive.add(stage / "wifi_reply_send.so", arcname="wifi_reply_send.so")
            archive.add(startup, arcname="start.sh")
            for name in ("verify_ap_credential.py", "verify_wifi_phone.py",
                         "verify_identification_response.py", "verify_identification.py"):
                archive.add(HERE / name, arcname=name)
            for name in ("ap-profile.json", "ap-cfg.txt"):
                archive.add(REPO / "local-files/local-data/wireless-ap-bringup" / name, arcname=name)
        command = (firmware_vm.BOOT + ' init=/bin/sh -- -c "mkdir -p /opt/carplay-bench && '
                   'cd /opt/carplay-bench && tar xf /dev/vdb && exec /bin/sh start.sh"')
        log = stage / "boot.log"
        firmware_vm.boot(stage, KERNEL, command,
                         firmware_vm.drive(payload, "raw", "bench", "05", ",readonly=on"),
                         log=log, snapshot=True, timeout=160)
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        if not {"CREDENTIAL_BENCH_EXIT=0", "GR86_AP_CREDENTIAL_VERIFIED"}.issubset(lines):
            raise RuntimeError("credential guest validation failed\n" + "\n".join(lines[-45:]))
        for line in lines:
            if line.startswith(("credential verified", "GR86_")):
                print(line)


if __name__ == "__main__":
    main()
