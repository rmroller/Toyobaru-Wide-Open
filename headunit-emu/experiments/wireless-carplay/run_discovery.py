"""Exercise the factory CarPlay control browser in an isolated US v14 guest."""
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
WORK = REPO / "local-files/local-data/firmware/us/a14"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import firmware_vm


def add_network_bench(archive, stage, zig):
    # carplayd owns these two zero-initialized DLT contexts in its executable.
    contexts = stage / "log_contexts.c"
    contexts.write_text("_Alignas(8) unsigned char dlt_context_dipo[32];\n"
                        "_Alignas(8) unsigned char dlt_context_airplay[32];\n")
    logging = stage / "log_contexts.so"
    subprocess.run([str(zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-fPIC",
                    "-shared", str(contexts), "-o", str(logging)], check=True)
    archive.add(logging, arcname=logging.name)
    for name in ("verify_discovery.py", "control_peer.py", "start_discovery.sh"):
        archive.add(HERE / name, arcname=name)


def network_devices():
    # The two NICs share an internal QEMU hub with no host backend.
    return ["-device", "qemu-xhci,id=usb,addr=0c",
            "-netdev", "hubport,id=gr86net,hubid=0", "-device",
            "usb-net,bus=usb.0,port=1,netdev=gr86net,mac=02:00:00:86:00:01",
            "-netdev", "hubport,id=peernet,hubid=0", "-device",
            "usb-net,bus=usb.0,port=2,netdev=peernet,mac=02:00:00:86:00:02"]


def main():
    with tempfile.TemporaryDirectory(prefix="carplay-discovery-", dir=WORK) as tmp:
        stage = Path(tmp)
        stock = WORK / "carved/NAVILRFS/Linux_rfs.img"
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2",
                        "-F", "raw", "-b", str(stock), str(stage / "root.qcow2")], check=True)
        payload = stage / "discovery.tar"
        zig = REPO / "local-files/local-data/tools/cross/ziglang/zig.exe"
        with tarfile.open(payload, "w") as archive:
            add_network_bench(archive, stage, zig)
            archive.add(HERE / "verify_identification.py", arcname="verify_identification.py")
        command = (firmware_vm.BOOT + ' init=/bin/sh -- -c "mkdir -p /opt/discovery-test && '
                   'cd /opt/discovery-test && tar xf /dev/vdb && exec /bin/sh start_discovery.sh"')
        # A QEMU hub with no host backend stays entirely inside this process.
        devices = firmware_vm.drive(payload, "raw", "fixture", "05", ",readonly=on")
        devices += network_devices()
        log = stage / "boot.log"
        firmware_vm.boot(stage, WORK / "carved/NAVIHVOS/bzImage", command, devices,
                         log=log, snapshot=True, timeout=110)
        lines = log.read_text(errors="replace").splitlines()
        if "DISCOVERY_EXIT=0" not in lines or "GR86_DISCOVERY_VERIFIED" not in lines:
            raise RuntimeError("guest verification failed\n" + "\n".join(lines[-55:]))
        for line in lines:
            if line.startswith(("identification verified", "discovery verified", "discovery observed",
                                "GR86_DISCOVERY_VERIFIED")):
                print(line)


if __name__ == "__main__":
    main()
