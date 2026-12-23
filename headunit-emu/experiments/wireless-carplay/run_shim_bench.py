"""Verify the proc_tel LD_PRELOAD shim vehicle under stock systemd sequencing.

Boots the linux-hmi factory runtime (full stock systemd boot to
multi-user.target) with the FEAT-002 wiap shim pair installed in a pre-boot
init=/bin/sh step: gr86_wiap_shim.so (constructor-only LD_PRELOAD probe probing
dlsym(RTLD_NEXT, "CsrBtSdRegisterServiceRecordReqSave")) and a
tel.service.d/wiap.conf drop-in (Environment=LD_PRELOAD=...). A one-shot bench
unit asserts the shim constructor fired inside proc_tel, proc_tel is alive at
multi-user.target, records getcap /usr/bin/proc_tel (the AT_SECURE answer) and
the tel stack state; if the drop-in is masked it proves the
start_tel_service.sh wrapper variant and records the divergence. Additive
bench; no shared file changes.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
VM = REPO / "local-files/local-data/emulation/linux-hmi/bench"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import factory_runtime
import firmware_vm
from run_firewall_bench import add_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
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
    with tempfile.TemporaryDirectory(prefix="shim-bench-", dir=VM) as tmp:
        stage = Path(tmp)
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                        "-fPIC", "-shared", "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
                        str(HERE / "gr86_wiap_shim.c"), "-ldl",
                        "-o", str(stage / "gr86_wiap_shim.so")], check=True)
        payload = stage / "shim.tar"
        with tarfile.open(payload, "w") as archive:
            for name in ("shim_bench_install.sh", "shim_bench_check.sh"):
                add_text(archive, HERE / name, name)
            archive.add(stage / "gr86_wiap_shim.so", arcname="gr86_wiap_shim.so")
        command = (firmware_vm.BOOT + " gr86.factory=1 " + firmware_vm.SYSTEMD +
                   ' init=/bin/sh -- -c "mkdir -p /opt/shim-bench && cd /opt/shim-bench && '
                   'tar xf /dev/vdb && /bin/sh shim_bench_install.sh && exec /sbin/init"')
        log = stage / "boot.log"
        devices = factory_runtime.devices(factory, firmware_vm.drive, payload=payload, snapshot=True)
        try:
            firmware_vm.boot(factory, kernel, command, devices, log=log, snapshot=True, timeout=420)
        except subprocess.TimeoutExpired as exc:
            tail = log.read_text(errors="replace").splitlines()[-30:]
            raise RuntimeError("shim bench guest timed out\n" + "\n".join(tail)) from exc
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        markers = ("GR86_PROCTEL_SHIM_VERIFIED", "GR86_PROCTEL_SHIM_WRAPPER_VERIFIED")
        if "SHIM_BENCH_EXIT=0" not in lines or not any(marker in lines for marker in markers):
            raise RuntimeError("proc_tel shim validation failed\n" + "\n".join(lines[-65:]))
        for line in lines:
            if "shim bench" in line or "GR86_" in line:
                print(line)


if __name__ == "__main__":
    main()
