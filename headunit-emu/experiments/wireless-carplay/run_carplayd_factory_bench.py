"""Probe stock carplayd liveness under the full stock systemd boot (risk2 residual).

Boots the linux-hmi factory runtime (run_shim_bench.py pattern) with a
pre-boot init=/bin/sh step installing the FEAT-001 MFi shim + fixture, a
carplay.service.d LD_PRELOAD drop-in, and the wireless-ap-bringup
payload/carplay-cfg-wireless.diff one-line delta; then the full stock systemd
boot runs a one-shot check recording whether carplayd is alive and listening
on :7000, capturing the risk2 CFRunLoopAddSource NULL-runloop fault signature
if it faults. Marker GR86_CARPLAYD_FACTORY_ALIVE or GR86_CARPLAYD_FACTORY_FAULT;
FACTORY_BENCH_EXIT=0 either way — the session evidence path does not depend on
the outcome. Additive bench; no shared file changes.
"""
import argparse
import json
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
FIXTURE = REPO / "local-files/local-data/wireless-session/mfi-fixture"
TASK = REPO / ".agents/tasks/wireless-ap-bringup"
VM = REPO / "local-files/local-data/emulation/linux-hmi/bench"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import factory_runtime
import firmware_vm
from run_firewall_bench import add_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
    parser.add_argument("--seven-zip", default=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    args = parser.parse_args()
    if not (VM / "root.qcow2").is_file() or not (VM / "inputs.json").is_file():
        raise FileNotFoundError(
            "This test requires the GR86 linux-hmi bench VM; build it with firmware_vm.py: "
            "python emulation/linux-hmi/firmware_vm.py build local-data/emulation/linux-hmi/bench "
            "--kernel <bzImage> --rootfs <Linux_rfs.img> --display-runtime <display.tar.gz>")
    if not (FIXTURE / "mfi-cert.der").is_file():
        raise FileNotFoundError("MFi fixture missing; run generate_mfi_fixture.py first")
    kernel = VM / json.loads((VM / "inputs.json").read_text())["kernel"]["path"]
    factory = factory_runtime.prepare(VM, kernel, firmware_vm.boot, firmware_vm.drive,
                                      firmware_vm.tool, firmware_vm.BOOT, firmware_vm.require_marker)
    with tempfile.TemporaryDirectory(prefix="carplayd-factory-bench-", dir=VM) as tmp:
        stage = Path(tmp)
        # FEAT-001 MFi shim against the stock libcrypto (run_bench.py build()
        # + 7z member extraction pattern).
        libcrypto = stage / "libcrypto.so.1.0.2"
        with libcrypto.open("wb") as output:
            subprocess.run([args.seven_zip, "x", "-so", str(STOCK), os.path.normpath("usr/lib64/libcrypto.so.1.0.2")],
                           stdout=output, check=True)
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                        "-fPIC", "-shared", "-pthread", "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
                        "-Wl,--allow-shlib-undefined", str(HERE / "gr86_mfi_shim.c"), str(libcrypto),
                        "-o", str(stage / "gr86_mfi_shim.so")], check=True)
        payload = stage / "carplayd-factory.tar"
        with tarfile.open(payload, "w") as archive:
            for name in ("carplayd_factory_install.sh", "carplayd_factory_check.sh"):
                add_text(archive, HERE / name, name)
            add_text(archive, TASK / "payload/carplay-cfg-wireless.diff", "carplay-cfg-wireless.diff", mode=0o644)
            archive.add(stage / "gr86_mfi_shim.so", arcname="gr86_mfi_shim.so")
            for name in ("mfi-cert.der", "mfi-key.der", "mfi-pub.bin", "fixture-serial.txt"):
                archive.add(FIXTURE / name, arcname="mfi-fixture/" + name)
        command = (firmware_vm.BOOT + " gr86.factory=1 " + firmware_vm.SYSTEMD +
                   ' init=/bin/sh -- -c "mkdir -p /opt/carplayd-factory-bench && cd /opt/carplayd-factory-bench && '
                   'tar xf /dev/vdb && /bin/sh carplayd_factory_install.sh && exec /sbin/init"')
        log = stage / "boot.log"
        devices = factory_runtime.devices(factory, firmware_vm.drive, payload=payload, snapshot=True)
        try:
            firmware_vm.boot(factory, kernel, command, devices, log=log, snapshot=True, timeout=420)
        except subprocess.TimeoutExpired as exc:
            tail = log.read_text(errors="replace").splitlines()[-30:]
            raise RuntimeError("carplayd factory bench guest timed out\n" + "\n".join(tail)) from exc
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        markers = [marker for marker in ("GR86_CARPLAYD_FACTORY_ALIVE", "GR86_CARPLAYD_FACTORY_FAULT")
                   if marker in lines]
        if "FACTORY_BENCH_EXIT=0" not in lines or len(markers) != 1:
            raise RuntimeError("carplayd factory bench failed\n" + "\n".join(lines[-65:]))
        for line in lines:
            if "carplayd factory bench" in line or "GR86_" in line:
                print(line)


if __name__ == "__main__":
    main()
