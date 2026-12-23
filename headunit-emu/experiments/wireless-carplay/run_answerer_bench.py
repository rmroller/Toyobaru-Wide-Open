"""Prove the deployable 0x5703 answerer binary against the stock iap2 client stack in the VM.

Builds gr86_ap_answerer + gr86_ap_profile_push (zig cc, x86_64-linux-gnu.2.17,
linked against the stock libipod-iap2-session/interface libraries) and drives
them in the original US v14 snapshot with verify_answerer.py playing the
iap2_service role. Boot/payload pattern from run_credential_bench.py.
Additive bench; no shared file changes.
"""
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


def build(zig, stage, libraries):
    subprocess.run([str(zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                    "-pthread", "-Wall", "-Wextra", "-Werror",
                    "-Wl,--allow-shlib-undefined"] +
                   [str(HERE / name) for name in ("gr86_ap_answerer.c", "wifi_reply.c",
                                                  "wifi_phone.c", "projection_identification.c")] +
                   [str(library) for library in libraries] +
                   ["-o", str(stage / "gr86_ap_answerer")], check=True)
    subprocess.run([str(zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                    "-Wall", "-Wextra", "-Werror",
                    str(HERE / "gr86_ap_profile_push.c"),
                    "-o", str(stage / "gr86_ap_profile_push")], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
    parser.add_argument("--seven-zip", default=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    parser.add_argument("--output", type=Path, help="directory to preserve the built binaries")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="answerer-bench-", dir=WORK) as tmp:
        stage = Path(tmp)
        paths = ("lib64/libipod-iap2-session.so", "lib64/libipod-iap2-interface.so")
        libraries = [stage / Path(path).name for path in paths]
        for path, library in zip(paths, libraries):
            with library.open("wb") as output:
                subprocess.run([args.seven_zip, "x", "-so", str(STOCK),
                                os.path.normpath(path)], stdout=output, check=True)
        build(args.zig, stage, libraries)
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2",
                        "-F", "raw", "-b", str(STOCK), str(stage / "root.qcow2")], check=True)
        payload = stage / "answerer.tar"
        startup = stage / "start.sh"
        startup.write_bytes(b"export PATH=/usr/sbin:/usr/bin:/sbin:/bin\n"
                            b"mount -t proc proc /proc && mount -t sysfs sysfs /sys && "
                            b"mount -t tmpfs tmpfs /var/volatile && "
                            b"mkdir -p /var/volatile/tmp /var/volatile/run && "
                            # The init=/bin/sh bench boot leaves loopback down; the
                            # answerer's 7083 rendezvous binds 127.0.0.1.
                            b"(ip link set lo up 2>/dev/null || ifconfig lo up) && "
                            b"python3 -u verify_answerer.py\n"
                            b"echo ANSWERER_BENCH_EXIT=$?\nsync\npoweroff -f\n")
        with tarfile.open(payload, "w") as archive:
            for name in ("gr86_ap_answerer", "gr86_ap_profile_push"):
                data = (stage / name).read_bytes()
                item = tarfile.TarInfo(name)
                item.mode, item.size = 0o755, len(data)
                import io
                archive.addfile(item, io.BytesIO(data))
            for name in ("verify_answerer.py", "verify_wifi_phone.py",
                         "verify_identification_response.py", "verify_identification.py"):
                archive.add(HERE / name, arcname=name)
            archive.add(startup, arcname="start.sh")
        command = (firmware_vm.BOOT + ' init=/bin/sh -- -c "mkdir -p /opt/answerer-bench && '
                   'cd /opt/answerer-bench && tar xf /dev/vdb && exec /bin/sh start.sh"')
        log = stage / "boot.log"
        firmware_vm.boot(stage, KERNEL, command,
                         firmware_vm.drive(payload, "raw", "bench", "05", ",readonly=on"),
                         log=log, snapshot=True, timeout=240)
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        if not {"ANSWERER_BENCH_EXIT=0", "GR86_ANSWERER_VERIFIED"}.issubset(lines):
            raise RuntimeError("answerer guest validation failed\n" + "\n".join(lines[-45:]))
        for line in lines:
            if line.startswith(("answerer verified", "GR86_")):
                print(line)
        if args.output:
            args.output.mkdir(parents=True, exist_ok=True)
            for name in ("gr86_ap_answerer", "gr86_ap_profile_push"):
                shutil.copyfile(stage / name, args.output / name)
            print("Saved binaries to", args.output)


if __name__ == "__main__":
    main()
