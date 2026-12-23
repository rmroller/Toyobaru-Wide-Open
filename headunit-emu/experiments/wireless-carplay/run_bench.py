"""Build and verify the GR86 wireless CarPlay adapter on the original US v14 snapshot."""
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
from verify_beacon import verify_frames
from verify_csr_ap_config import verify_csr_configs
from run_discovery import add_network_bench, network_devices
from radio_bench import verify_radio_guest


def build(zig, directory, libraries, name, bench=False):
    command = [str(zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
               "-fPIC", "-shared", "-pthread", "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
               "-Wl,--allow-shlib-undefined"]
    if bench:
        command.append("-DGR86_BENCH")
    sources = ("wifi_reply.c", "projection_template.c", "projection_identification.c",
               "wifi_phone.c", "csr_ap_config.c")
    subprocess.run(command + [str(HERE / source) for source in sources] +
                   [str(library) for library in libraries] + ["-o", str(directory / name)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
    parser.add_argument("--seven-zip", default=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
    parser.add_argument("--output", type=Path, help="save the development adapter after verification")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wifi-reply-", dir=WORK) as tmp:
        stage = Path(tmp)
        paths = ("lib64/libipod-iap2-session.so", "lib64/libipod-iap2-interface.so",
                 "usr/lib64/libcrypto.so.1.0.2")
        libraries = [stage / Path(path).name for path in paths]
        for path, library in zip(paths, libraries):
            with library.open("wb") as output:
                subprocess.run([args.seven_zip, "x", "-so", str(STOCK),
                                os.path.normpath(path)], stdout=output, check=True)
        build(args.zig, stage, libraries, "wifi_reply.so", bench=True)
        build(args.zig, stage, libraries, "wifi_reply_send.so")
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2",
                        "-F", "raw", "-b", str(STOCK), str(stage / "root.qcow2")], check=True)
        payload = stage / "bench.tar"
        startup = stage / "start.sh"
        startup.write_bytes(b"export PATH=/usr/sbin:/usr/bin:/sbin:/bin\n"
                            b"mount -t proc proc /proc && mount -t sysfs sysfs /sys && "
                            b"mount -t tmpfs tmpfs /var/volatile && mkdir -p /var/volatile/tmp /var/volatile/run && "
                            b"python3 -u verify_reply.py && "
                            b"python3 -u verify_identification_response.py ./wifi_reply_send.so && "
                            b"python3 -u verify_wifi_phone.py ./wifi_reply_send.so && "
                            b"sh start_discovery.sh --mounted\n"
                            b"echo BENCH_EXIT=$?\nsync\npoweroff -f\n")
        with tarfile.open(payload, "w") as tar:
            add_network_bench(tar, stage, args.zig)
            for file in [stage / "wifi_reply.so", stage / "wifi_reply_send.so", HERE / "verify_reply.py", startup]:
                tar.add(file, arcname=file.name)
            for name in ("verify_identification_response.py", "verify_identification.py", "verify_wifi_phone.py",
                         "verify_handoff.py", "pair_radio.py"):
                tar.add(HERE / name, arcname=name)
            for name, frame in verify_frames(args.seven_zip).items():
                file = stage / (name + ".bin")
                file.write_bytes(frame)
                tar.add(file, arcname=file.name)
            for index, command in enumerate(verify_csr_configs(args.seven_zip)):
                file = stage / ("csr-ap-%d.bin" % index)
                file.write_bytes(command)
                tar.add(file, arcname=file.name)
        verify_radio_guest(REPO / "local-files/local-data/emulation/linux-hmi/bench", stage, payload)
        command = (firmware_vm.BOOT + ' init=/bin/sh -- -c "mkdir -p /opt/carplay-bench && '
                   'cd /opt/carplay-bench && tar xf /dev/vdb && exec /bin/sh start.sh"')
        log = stage / "boot.log"
        firmware_vm.boot(stage, KERNEL, command,
                         firmware_vm.drive(payload, "raw", "bench", "05", ",readonly=on") + network_devices(),
                         log=log, snapshot=True, timeout=160)
        lines = log.read_text(errors="replace").splitlines()
        if not {"BENCH_EXIT=0", "GR86_WIFI_REPLY_VERIFIED", "GR86_IDENTIFICATION_RESPONSE_VERIFIED",
                "GR86_WIFI_PHONE_VERIFIED", "GR86_WIRELESS_HANDOFF_VERIFIED", "GR86_DISCOVERY_VERIFIED"}.issubset(lines):
            raise RuntimeError("guest verification failed\n" + "\n".join(lines[-45:]))
        for line in lines:
            if line.startswith(("factory codec verified", "factory Beacon", "factory ProbeRes",
                                "identification verified", "phone verified", "discovery verified", "GR86_")):
                print(line)
        if args.output:
            shutil.copyfile(stage / "wifi_reply_send.so", args.output)
            print("Saved", args.output)


if __name__ == "__main__":
    main()
