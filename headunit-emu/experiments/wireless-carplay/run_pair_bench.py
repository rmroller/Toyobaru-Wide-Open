"""Prove the wireless CarPlay pairing half (pair-setup/pair-verify) in the radio guest.

Mirrors run_ap_chain_bench.py's boot path (cached 5.10 hwsim kernel, stock v14
userspace chroot, netfilter module set, qcow2 over Linux_rfs.img), adding the
FEAT-001 builds: gr86_mfi_shim.so (interposer of the libipod-auth exports) and
gr86_pair_peer (stage-driven TLV8 peer with vendored curve25519-donna/ed25519),
both compiled per run_bench.py build() against the 7z-extracted stock
libcrypto.so.1.0.2. The MFi fixture comes from local-data/wireless-session/
(generate_mfi_fixture.py); key material never enters the repo. Additive bench;
no shared file changes.
"""
import argparse
import hashlib
import io
import json
import os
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
STOCK = WORK / "carved/NAVILRFS/Linux_rfs.img"
TASK = REPO / ".agents/tasks/wireless-ap-bringup"
FIXTURE = REPO / "local-files/local-data/wireless-session/mfi-fixture"
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import firmware_vm
import radio_runtime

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
    parser.add_argument("--seven-zip", default=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
    parser.add_argument("--srp-variant", metavar="'VARIANT [METHOD]'",
                        help="probe a specific SRP convention/method instead of 'tjw 1'")
    args = parser.parse_args()
    if not (FIXTURE / "mfi-cert.der").is_file():
        raise FileNotFoundError("MFi fixture missing; run generate_mfi_fixture.py first")
    cache = REPO / "local-files/local-data/emulation/linux-hmi/bench"
    with tempfile.TemporaryDirectory(prefix="pair-bench-", dir=WORK) as tmp:
        stage = Path(tmp)
        # Boot path mirrored from run_ap_chain_bench.main (radio_bench.verify_radio_guest).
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
        files = {"bench-init": (mode | 0o755, (HERE / "start_pair_bench.sh").read_bytes().replace(b"\r\n", b"\n"))}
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
        overlay = stage / "pair-overlay.gz"
        radio_runtime.write_initramfs(overlay, files)
        initrd = stage / "pair-initrd.gz"
        with initrd.open("wb") as target:
            for path in (runtime / "initramfs.gz", overlay):
                with path.open("rb") as source:
                    shutil.copyfileobj(source, target)
        subprocess.run([firmware_vm.tool("qemu-img"), "create", "-q", "-f", "qcow2", "-F", "raw",
                        "-b", str(STOCK), str(stage / "root.qcow2")], check=True)
        # log_contexts.so shim for the AirPlay core (run_discovery.add_network_bench pattern).
        contexts = stage / "log_contexts.c"
        contexts.write_text("_Alignas(8) unsigned char dlt_context_dipo[32];\n"
                            "_Alignas(8) unsigned char dlt_context_airplay[32];\n")
        contexts_shim = stage / "log_contexts.so"
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-fPIC",
                        "-shared", str(contexts), "-o", str(contexts_shim)], check=True)
        # FEAT-001 builds against the stock libcrypto (run_bench.py build() +
        # 7z member extraction pattern).
        libcrypto = stage / "libcrypto.so.1.0.2"
        with libcrypto.open("wb") as output:
            subprocess.run([args.seven_zip, "x", "-so", str(STOCK), os.path.normpath("usr/lib64/libcrypto.so.1.0.2")],
                           stdout=output, check=True)
        mfi_shim = stage / "gr86_mfi_shim.so"
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                        "-fPIC", "-shared", "-pthread", "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
                        "-Wl,--allow-shlib-undefined", str(HERE / "gr86_mfi_shim.c"), str(libcrypto),
                        "-o", str(mfi_shim)], check=True)
        # Same source with the MFiPlatform_* fallback exports; loaded only on
        # the recorded divergence where the real plugin will not ctypes-load.
        mfi_fallback = stage / "gr86_mfi_fallback.so"
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                        "-fPIC", "-shared", "-pthread", "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
                        "-Wl,--allow-shlib-undefined", "-DGR86_MFI_FALLBACK",
                        str(HERE / "gr86_mfi_shim.c"), str(libcrypto),
                        "-o", str(mfi_fallback)], check=True)
        pair_peer = stage / "gr86_pair_peer"
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                        "-pthread", "-Wall", "-Wextra", "-Werror", "-Wl,--allow-shlib-undefined"] +
                       [str(HERE / name) for name in ("gr86_pair_peer.c", "curve25519_donna.c", "ed25519.c")] +
                       [str(libcrypto), "-o", str(pair_peer)], check=True)
        # The stock guest python has no json/hashlib; flatten the steps 1-7
        # profile to key=value and derive the WPA PSK here on the host.
        profile = json.loads((REPO / "local-files/local-data/wireless-ap-bringup/ap-profile.json").read_text())
        profile["psk"] = hashlib.pbkdf2_hmac("sha1", profile["passphrase"].encode(),
                                             profile["ssid"].encode(), 4096, 32).hex()
        profile_text = "".join("{}={}\n".format(key, profile[key])
                               for key in ("ssid", "passphrase", "channel", "psk"))
        payload = stage / "pair.tar"
        with tarfile.open(payload, "w") as archive:
            # Explicit modes: tarfile on Windows records no exec bit.
            for path, arcname in ((contexts_shim, "log_contexts.so"), (mfi_shim, "gr86_mfi_shim.so"),
                                  (mfi_fallback, "gr86_mfi_fallback.so"), (pair_peer, "gr86_pair_peer")):
                data = path.read_bytes()
                item = tarfile.TarInfo(arcname)
                item.mode, item.size = 0o755, len(data)
                archive.addfile(item, io.BytesIO(data))
            for name in ("verify_pair_session.py", "verify_ap_chain.py", "verify_discovery.py", "verify_bonjour.py"):
                archive.add(HERE / name, arcname=name)
            for name in ("mfi-cert.der", "mfi-key.der", "mfi-pub.bin", "fixture-serial.txt"):
                archive.add(FIXTURE / name, arcname="mfi-fixture/" + name)
            item = tarfile.TarInfo("ap-profile.txt")
            item.mode, item.size = 0o644, len(profile_text.encode())
            archive.addfile(item, io.BytesIO(profile_text.encode()))
            if args.srp_variant:
                item = tarfile.TarInfo("srp-variant.txt")
                item.mode, item.size = 0o644, len(args.srp_variant)
                archive.addfile(item, io.BytesIO(args.srp_variant.encode()))
            probe = REPO / "local-files/local-data/wireless-session/probe-m2.bin"
            if probe.is_file():
                archive.add(probe, arcname="probe-m2.bin")
            add_text(archive, TASK / "payload/gr86-cplay-firewall.sh", "gr86-cplay-firewall.sh")
        log = stage / "boot.log"
        devices = firmware_vm.drive(payload, "raw", "bench", "05", ",readonly=on") + [
            "-initrd", str(initrd), "-object", "rng-builtin,id=entropy", "-device", "virtio-rng-pci,rng=entropy"]
        try:
            firmware_vm.boot(stage, runtime / "vmlinuz", "console=ttyS0 rdinit=/bench-init panic=1 loglevel=3",
                             devices, log=log, snapshot=True, timeout=300)
        except subprocess.TimeoutExpired as exc:
            tail = log.read_text(errors="replace").splitlines()[-30:]
            raise RuntimeError("pair bench guest timed out\n" + "\n".join(tail)) from exc
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        # Substring match: the MFI marker line carries the shim-call counts.
        markers = {"GR86_MFI_SHIM_VERIFIED", "GR86_PAIR_SETUP_VERIFIED", "GR86_PAIR_VERIFY_VERIFIED"}
        joined = "\n".join(lines)
        boundary = [line for line in lines if "GR86_PAIR_BOUNDARY_" in line and not line.endswith("_END")]
        if "PAIR_BENCH_EXIT=0" not in lines:
            raise RuntimeError("pair bench guest failed\n" + "\n".join(lines[-65:]))
        if not all(marker in joined for marker in markers) and not boundary:
            raise RuntimeError("pair bench guest reached neither the pair markers nor a recorded boundary\n" +
                               "\n".join(lines[-65:]))
        for line in lines:
            if line.startswith(("chain ", "pair ", "peer ", "GR86_")):
                print(line)
        if boundary:
            print("pair bench stopped at a recorded stock-stack boundary: " + boundary[0])


if __name__ == "__main__":
    main()
