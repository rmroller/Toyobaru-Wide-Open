"""Prove the wireless CarPlay session half (RTSP after pairing) in the radio guest.

Mirrors run_pair_bench.py's boot path and builds, chaining three guest
verifiers in one boot (run_bench.py start.sh chaining pattern):
verify_wireless_session.py (pairing, then RTSP OPTIONS/ANNOUNCE/SETUP/RECORD
from the peer namespace via rtsp_peer.py), verify_iap2_carplay_plugin.py
(scope decision 4 ctypes probe; the gr86_iap2_ctxt.so shim exports the
plugin's imported iAP2OverCarPlayPluginCtxt data symbol), and
verify_media_paths.py (scope decision 3 construction-level probes). Additive
bench; no shared file changes.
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


def zig_build(args, stage, sources, output, *extra):
    subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                    "-fPIC", "-shared", "-pthread", "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
                    "-Wl,--allow-shlib-undefined"] + list(extra) +
                   [str(source) for source in sources] + ["-o", str(output)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="preserve the guest boot log at this path")
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
    parser.add_argument("--seven-zip", default=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
    args = parser.parse_args()
    if not (FIXTURE / "mfi-cert.der").is_file():
        raise FileNotFoundError("MFi fixture missing; run generate_mfi_fixture.py first")
    cache = REPO / "local-files/local-data/emulation/linux-hmi/bench"
    with tempfile.TemporaryDirectory(prefix="session-bench-", dir=WORK) as tmp:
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
        files = {"bench-init": (mode | 0o755, (HERE / "start_session_bench.sh").read_bytes().replace(b"\r\n", b"\n"))}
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
        overlay = stage / "session-overlay.gz"
        radio_runtime.write_initramfs(overlay, files)
        initrd = stage / "session-initrd.gz"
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
        # The iAP2-over-CarPlay plugin imports the iAP2OverCarPlayPluginCtxt
        # data symbol (the loader, normally iap2_service, provides it).
        ctxt = stage / "gr86_iap2_ctxt.c"
        ctxt.write_text("_Alignas(8) unsigned char iAP2OverCarPlayPluginCtxt[256];\n")
        ctxt_shim = stage / "gr86_iap2_ctxt.so"
        subprocess.run([str(args.zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-fPIC",
                        "-shared", str(ctxt), "-o", str(ctxt_shim)], check=True)
        # FEAT-001 builds against the stock libcrypto (run_bench.py build() +
        # 7z member extraction pattern).
        libcrypto = stage / "libcrypto.so.1.0.2"
        with libcrypto.open("wb") as output:
            subprocess.run([args.seven_zip, "x", "-so", str(STOCK), os.path.normpath("usr/lib64/libcrypto.so.1.0.2")],
                           stdout=output, check=True)
        mfi_shim = stage / "gr86_mfi_shim.so"
        zig_build(args, stage, [HERE / "gr86_mfi_shim.c", libcrypto], mfi_shim)
        mfi_fallback = stage / "gr86_mfi_fallback.so"
        zig_build(args, stage, [HERE / "gr86_mfi_shim.c", libcrypto], mfi_fallback, "-DGR86_MFI_FALLBACK")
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
        payload = stage / "session.tar"
        with tarfile.open(payload, "w") as archive:
            # Explicit modes: tarfile on Windows records no exec bit.
            for path, arcname in ((contexts_shim, "log_contexts.so"), (ctxt_shim, "gr86_iap2_ctxt.so"),
                                  (mfi_shim, "gr86_mfi_shim.so"), (mfi_fallback, "gr86_mfi_fallback.so"),
                                  (pair_peer, "gr86_pair_peer")):
                data = path.read_bytes()
                item = tarfile.TarInfo(arcname)
                item.mode, item.size = 0o755, len(data)
                archive.addfile(item, io.BytesIO(data))
            for name in ("verify_wireless_session.py", "verify_pair_session.py", "rtsp_peer.py",
                         "verify_iap2_carplay_plugin.py", "verify_media_paths.py",
                         "verify_ap_chain.py", "verify_discovery.py", "verify_bonjour.py"):
                archive.add(HERE / name, arcname=name)
            for name in ("mfi-cert.der", "mfi-key.der", "mfi-pub.bin", "fixture-serial.txt"):
                archive.add(FIXTURE / name, arcname="mfi-fixture/" + name)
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
            raise RuntimeError("session bench guest timed out\n" + "\n".join(tail)) from exc
        lines = log.read_text(errors="replace").splitlines()
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, args.log)
            print("Guest log:", args.log)
        joined = "\n".join(lines)
        boundary = [line for line in lines if "GR86_SESSION_BOUNDARY_" in line]
        if "SESSION_BENCH_EXIT=0" not in lines:
            raise RuntimeError("session bench guest failed\n" + "\n".join(lines[-65:]))
        missing = [marker for marker in ("GR86_AIRPLAY_OPTIONS_VERIFIED", "GR86_IAP2_CARPLAY_PLUGIN_PROBED",
                                         "GR86_MEDIA_PATHS_PROBED") if marker not in joined]
        if "GR86_AIRPLAY_SESSION_VERIFIED" not in joined and not boundary:
            missing.append("GR86_AIRPLAY_SESSION_VERIFIED or a recorded GR86_SESSION_BOUNDARY_<stage>")
        if missing:
            raise RuntimeError("session bench missing markers {}\n".format(missing) +
                               "\n".join(lines[-65:]))
        for line in lines:
            if line.startswith(("chain ", "pair ", "peer ", "session ", "rtsp-peer ", "iap2 ",
                                "media ")) or "GR86_" in line:
                print(line)
        if boundary:
            print("session bench recorded a stock-stack boundary: " + boundary[0].strip())


if __name__ == "__main__":
    main()
