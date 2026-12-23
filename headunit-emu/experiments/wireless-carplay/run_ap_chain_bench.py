"""Prove the full wireless CarPlay AP chain in the radio guest (plan steps 3, 4, 6).

Mirrors radio_bench.verify_radio_guest's boot path on the cached 5.10 hwsim
kernel, adding the netfilter modules the stock module set lacks so the
FEAT-001 firewall payload can run. hostapd on mac80211_hwsim substitutes for
the CSR AP (not emulable; the AP_CFG grammar is validated against the dump
driver by generate_ap_profile.py). The AP parameters come from the FEAT-001
generated profile in local-data. Additive bench; no shared file changes.
"""
import argparse
import hashlib
import io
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
TASK = REPO / ".agents/tasks/wireless-ap-bringup"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import firmware_vm
import radio_runtime

# The radio guest's stock module set has no netfilter; iptables needs these.
# nf_defrag_ipv4, nf_defrag_ipv6 and libcrc32c are insmod-time dependencies of
# nf_conntrack on the 5.10 radio kernel (depends= modinfo).
MODULES = {"crc32c_generic", "mbcache", "jbd2", "ext4", "virtio_blk", "rfcomm",
           "x_tables", "ip_tables", "iptable_filter", "xt_tcpudp", "xt_multiport",
           "nf_conntrack", "xt_conntrack", "nf_defrag_ipv4", "nf_defrag_ipv6", "libcrc32c"}


def add_text(archive, path, arcname, mode=0o755):
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    item = tarfile.TarInfo(arcname)
    item.mode, item.size = mode, len(data)
    archive.addfile(item, io.BytesIO(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
    args = parser.parse_args()
    cache = REPO / "local-files/local-data/emulation/linux-hmi/bench"
    with tempfile.TemporaryDirectory(prefix="ap-chain-", dir=WORK) as tmp:
        stage = Path(tmp)
        # Boot path mirrored from radio_bench.verify_radio_guest.
        revision = hashlib.sha256(radio_runtime.LOCK.read_bytes() + radio_runtime.INIT.read_bytes() +
                                  Path(radio_runtime.__file__).read_bytes()).hexdigest()[:16]
        runtime = cache / ("radio-" + revision)
        entry, = [p for p in json.loads(radio_runtime.LOCK.read_text())["packages"].values()
                  if "vmlinuz" in p["files"].values()]
        kernel_package = cache / "radio-cache" / Path(entry["Filename"]).name
        if not kernel_package.is_file() or not (runtime / "initramfs.gz").is_file():
            raise FileNotFoundError("This test requires the GR86 workspace's cached radio runtime and kernel package")
        blob = kernel_package.read_bytes()
        if hashlib.sha256(blob).hexdigest() != entry["SHA256"]:
            raise ValueError("cached radio kernel package checksum mismatch")
        mode = stat.S_IFREG
        files = {"bench-init": (mode | 0o755, (HERE / "start_ap_chain.sh").read_bytes().replace(b"\r\n", b"\n"))}
        modules = set(MODULES)
        with tarfile.open(fileobj=radio_runtime.deb_data(blob), mode="r|*") as package:
            for member in package:
                path = Path(member.name)
                if path.suffix == ".ko" and path.stem in modules:
                    files["modules/" + path.name] = (mode | 0o644, package.extractfile(member).read())
                    modules.remove(path.stem)
        if modules:
            raise ValueError("missing bench kernel modules: " + str(sorted(modules)))
        files["TRAILER!!!"] = (0, b"")
        overlay = stage / "chain-overlay.gz"
        radio_runtime.write_initramfs(overlay, files)
        initrd = stage / "chain-initrd.gz"
        with initrd.open("wb") as target:
            for path in (runtime / "initramfs.gz", overlay):
                with path.open("rb") as source:
                    shutil.copyfileobj(source, target)
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2", "-F", "raw",
                        "-b", str(WORK / "carved/NAVILRFS/Linux_rfs.img"), str(stage / "root.qcow2")], check=True)
        # log_contexts.so shim for the AirPlay core (run_discovery.add_network_bench pattern).
        contexts = stage / "log_contexts.c"
        contexts.write_text("_Alignas(8) unsigned char dlt_context_dipo[32];\n"
                            "_Alignas(8) unsigned char dlt_context_airplay[32];\n")
        shim = stage / "log_contexts.so"
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-fPIC",
                        "-shared", str(contexts), "-o", str(shim)], check=True)
        # The stock guest python has no json/hashlib; flatten the FEAT-001
        # profile to key=value and derive the WPA PSK here on the host.
        profile = json.loads((REPO / "local-files/local-data/wireless-ap-bringup/ap-profile.json").read_text())
        profile["psk"] = hashlib.pbkdf2_hmac("sha1", profile["passphrase"].encode(),
                                             profile["ssid"].encode(), 4096, 32).hex()
        profile_text = "".join("{}={}\n".format(key, profile[key])
                               for key in ("ssid", "passphrase", "channel", "psk"))
        payload = stage / "chain.tar"
        with tarfile.open(payload, "w") as archive:
            archive.add(shim, arcname="log_contexts.so")
            for name in ("verify_ap_chain.py", "verify_discovery.py", "verify_bonjour.py"):
                archive.add(HERE / name, arcname=name)
            item = tarfile.TarInfo("ap-profile.txt")
            item.mode, item.size = 0o644, len(profile_text.encode())
            archive.addfile(item, io.BytesIO(profile_text.encode()))
            add_text(archive, TASK / "payload/gr86-cplay-firewall.sh", "gr86-cplay-firewall.sh")
        log = stage / "boot.log"
        devices = firmware_vm.drive(payload, "raw", "bench", "05", ",readonly=on") + [
            "-initrd", str(initrd), "-object", "rng-builtin,id=entropy", "-device", "virtio-rng-pci,rng=entropy"]
        try:
            firmware_vm.boot(stage, runtime / "vmlinuz", "console=ttyS0 rdinit=/bench-init panic=1 loglevel=3",
                             devices, log=log, snapshot=True, timeout=300)
        except subprocess.TimeoutExpired as exc:
            tail = log.read_text(errors="replace").splitlines()[-30:]
            raise RuntimeError("AP chain guest timed out\n" + "\n".join(tail)) from exc
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        if "AP_CHAIN_EXIT=0" not in lines or "GR86_AP_CHAIN_VERIFIED" not in lines:
            raise RuntimeError("AP chain guest validation failed\n" + "\n".join(lines[-65:]))
        for line in lines:
            if line.startswith(("chain ", "discovery verified", "GR86_")):
                print(line)


if __name__ == "__main__":
    main()
