"""Trace the carplay.cfg keys the stock carplayd actually reads in the v14 guest.

Boots the factory snapshot, runs /bin/carplayd under the cfg_trace.so
LD_PRELOAD shim twice: with the untouched stock carplay.cfg and with a
wireless variant (extended-features vocoderInfo uncommented). The guest
libraries are byte-identical to the hu-dump-2026-12-20 copies (sha256 match),
so the trace applies to the dump binaries analyzed statically.
"""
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

GUEST_SCRIPT = b"""export PATH=/usr/sbin:/usr/bin:/sbin:/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t tmpfs tmpfs /var/volatile
mkdir -p /var/volatile/tmp /opt/cfgtrace
cd /opt/cfgtrace
tar xf /dev/vdb
ip link set lo up
/usr/bin/mdnsd
echo === CFGTRACE RUN stock ===
python3 -u trace_config_reads.py 2>&1 | head -130
sed -e 's/^#extended-features-1/extended-features-1/' /etc/pfcfg/carplay.cfg > /var/volatile/tmp/carplay.cfg
mount --bind /var/volatile/tmp/carplay.cfg /etc/pfcfg/carplay.cfg
echo === CFGTRACE RUN wireless ===
python3 -u trace_config_reads.py 2>&1 | head -130
echo CFGTRACE_DONE
sync
poweroff -f
"""


def main():
    with tempfile.TemporaryDirectory(prefix="carplay-cfgtrace-", dir=WORK) as tmp:
        stage = Path(tmp)
        stock = WORK / "carved/NAVILRFS/Linux_rfs.img"
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2",
                        "-F", "raw", "-b", str(stock), str(stage / "root.qcow2")], check=True)
        zig = REPO / "local-files/local-data/tools/cross/ziglang/zig.exe"
        subprocess.run([str(zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                        "-fPIC", "-shared", str(HERE / "cfg_trace.c"), "-ldl",
                        "-o", str(stage / "cfg_trace.so")], check=True)
        contexts = stage / "log_contexts.c"
        contexts.write_text("_Alignas(8) unsigned char dlt_context_dipo[32];\n"
                            "_Alignas(8) unsigned char dlt_context_airplay[32];\n")
        subprocess.run([str(zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-fPIC",
                        "-shared", str(contexts), "-o", str(stage / "log_contexts.so")], check=True)
        (stage / "start.sh").write_bytes(GUEST_SCRIPT)
        payload = stage / "trace.tar"
        with tarfile.open(payload, "w") as archive:
            archive.add(stage / "cfg_trace.so", arcname="cfg_trace.so")
            archive.add(stage / "log_contexts.so", arcname="log_contexts.so")
            archive.add(HERE / "trace_config_reads.py", arcname="trace_config_reads.py")
            archive.add(stage / "start.sh", arcname="start.sh")
        command = (firmware_vm.BOOT + ' init=/bin/sh -- -c "mkdir -p /opt/cfgtrace && '
                   'cd /opt/cfgtrace && tar xf /dev/vdb && exec /bin/sh start.sh"')
        log = stage / "boot.log"
        firmware_vm.boot(stage, WORK / "carved/NAVIHVOS/bzImage", command,
                         firmware_vm.drive(payload, "raw", "trace", "05", ",readonly=on"),
                         log=log, snapshot=True, timeout=180)
        lines = log.read_text(errors="replace").splitlines()
        if "CFGTRACE_DONE" not in lines:
            raise RuntimeError("guest trace did not complete\n" + "\n".join(lines[-45:]))
        start = next(i for i, line in enumerate(lines) if "CFGTRACE RUN stock" in line)
        print("\n".join(lines[start:]))


if __name__ == "__main__":
    main()

