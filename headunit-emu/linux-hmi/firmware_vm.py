#!/usr/bin/env python3
"""Build and run a local GR86 Linux firmware VM with a guest-resident test display."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile

import factory_runtime
import native_meter
import radio_runtime

HERE = Path(__file__).resolve().parent
BOOT = "root=/dev/vda rootfstype=ext4 rw console=ttyS0 panic=1"
SYSTEMD = "systemd.unit=multi-user.target systemd.show_status=1"
WINDOW_TOOLS = ("scanout.py", "display.sh", "gr86-bench.service")


def tool(name):
    found = shutil.which(name)
    if not found and os.name == "nt":
        exe = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "qemu" / (name + ".exe")
        if exe.is_file():
            found = str(exe)
    if not found:
        raise ValueError(f"Install QEMU or add {name} to PATH")
    return found


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def window_revision():
    return hashlib.sha256(b"\0".join((HERE / "guest" / name).read_bytes() for name in WINDOW_TOOLS)).hexdigest()


def drive(path, fmt, name, slot, options=""):
    # QEMU's key=value parser escapes commas by doubling them.
    filename = str(path).replace(",", ",,")
    return ["-drive", f"file={filename},if=none,id={name},format={fmt}{options}",
            "-device", f"virtio-blk-pci,drive={name},addr={slot},serial={name}"]


def factory_usb(audio_config):
    # Reserve root port 1 for the head-unit media hub. Audio and pointer are bench peripherals.
    return ["-device", "qemu-xhci,id=usb,addr=0c", "-device", "usb-hub,bus=usb.0,port=1",
            "-audiodev", audio_config, "-device", "usb-audio,bus=usb.0,port=2,audiodev=hostaudio"]


def boot(vm, kernel, cmdline, extra=(), *, log=None, snapshot=False, timeout=None, window=False,
         serial_file=None):
    # The stock 4.9 kernel boots on WHPX with QEMU handling the interrupt controller.
    if os.name == "nt":
        platform = ["-machine", "q35,accel=whpx:tcg,kernel-irqchip=off", "-cpu", "qemu64,-svm"]
    else:
        platform = ["-machine", "q35", "-accel", "tcg", "-cpu", "max"]
    # The vehicle's Linux guest brought up three CPUs and about 1536 MiB of RAM.
    argv = [tool("qemu-system-x86_64"), *platform, "-smp", "3", "-m", "1536", "-kernel", str(kernel), "-append", cmdline,
            "-nic", "none", "-monitor", "none"]
    if not (window and "gr86.factory=1" in cmdline.split()):
        argv.append("-no-reboot")
    if window:
        display = "sdl,gl=off,show-cursor=on" if os.name == "nt" else "gtk,gl=off,show-menubar=off,show-cursor=on"
        argv += ["-name", "GR86 Head Unit", "-vga", "none", "-device", "bochs-display,addr=07",
                 "-display", display]
    else:
        argv += ["-display", "none"]
    argv += drive(vm / "root.qcow2", "qcow2", "gr86-root", "04", ",snapshot=on" if snapshot else "")
    argv += extra
    argv += ["-serial", "stdio"]
    if serial_file:
        argv += ["-serial", "file:" + str(serial_file)]
    if log is None:
        subprocess.run(argv, check=True)
    else:
        with log.open("wb") as serial:
            subprocess.run(argv, stdout=serial, stdin=subprocess.DEVNULL,
                           timeout=timeout, check=True)


def require_marker(log, marker):
    if marker.encode() not in log.read_bytes().splitlines():
        raise ValueError(f"Guest did not report {marker}. See {log}")


def finalize_wav(path):
    # Windows QEMU can leave both RIFF size fields zero after clean guest poweroff.
    with path.open("r+b") as output:
        header = output.read(44)
        if header[:12] != b"RIFF\0\0\0\0WAVE" or header[36:] != b"data\0\0\0\0":
            return
        length = output.seek(0, os.SEEK_END)
        if length - 8 > 0xffffffff:
            raise ValueError(f"Audio capture exceeds RIFF size limit: {path}")
        output.seek(4)
        output.write(struct.pack("<I", length - 8))
        output.seek(40)
        output.write(struct.pack("<I", length - 44))


def build(args):
    target = args.vm.resolve()
    if target.exists():
        raise ValueError(f"Build directory already exists: {target}")
    kernel = args.kernel.resolve(strict=True)
    rootfs = args.rootfs.resolve(strict=True)
    runtime = args.display_runtime.resolve(strict=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=target.name + "-build-", dir=target.parent))
    try:
        subprocess.run([tool("qemu-img"), "create", "-f", "qcow2", "-F", "raw",
                        "-b", str(rootfs), str(stage / "root.qcow2")], check=True)
        payload = stage / "setup.tar"
        with tarfile.open(payload, "w") as tar:
            for name in ("provision.sh", "console.sh", "display.sh", "scanout.py", "gr86-bench.service"):
                tar.add(HERE / "guest" / name, arcname=name)
            tar.add(runtime, arcname="display.tar.gz")
        cmdline = (BOOT + ' init=/bin/sh -- -c "mkdir -p /opt/gr86-bench && '
                   'cd /opt/gr86-bench && tar xf /dev/vdb && exec /bin/sh provision.sh"')
        log = stage / "build.log"
        boot(stage, kernel, cmdline, drive(payload, "raw", "gr86-setup", "05", ",readonly=on"),
             log=log, timeout=180)
        require_marker(log, "GR86_BUILD_OK")
        payload.unlink()
        manifest = {name: {"path": str(path), "sha256": digest(path)}
                    for name, path in (("kernel", kernel), ("rootfs", rootfs), ("display_runtime", runtime))}
        manifest["window_tools_sha256"] = window_revision()
        (stage / "inputs.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        stage.rename(target)
    except Exception:
        print(f"Partial build and diagnostics: {stage}", file=sys.stderr)
        raise
    print(f"Built {target}")


def check_frame(raw, result):
    from PIL import Image, ImageChops
    with tarfile.open(raw) as tar:
        for name in ("baseline.png", "weston-shm.png", "weston.log", "client.log",
                     "stock-background.png", "reference.png", "stock-weston.log"):
            member = tar.getmember(name)
            if not member.isfile() or member.size > raw.stat().st_size:
                raise ValueError(f"Invalid guest result: {name}")
            with tar.extractfile(member) as src, (result / name).open("wb") as dst:
                shutil.copyfileobj(src, dst)
    with Image.open(result / "baseline.png") as before, Image.open(result / "weston-shm.png") as after:
        if before.size != (800, 480) or after.size != before.size:
            raise ValueError(f"Unexpected output size: {before.size} / {after.size}")
        rgb = after.convert("RGB")
        bounds = ImageChops.difference(before.convert("RGB"), rgb).getbbox()
        if bounds != (275, 115, 525, 365) or len(rgb.getcolors(rgb.width * rgb.height)) < 3:
            raise ValueError(f"Expected the centered 250x250 SHM test pattern, found bounds {bounds}")
    with Image.open(result / "reference.png") as reference, Image.open(result / "stock-background.png") as stock:
        if stock.size != (800, 480) or reference.size != stock.size:
            raise ValueError("Stock compositor output and reference dimensions differ")
        if ImageChops.difference(reference.convert("RGB"), stock.convert("RGB")).getbbox():
            raise ValueError(f"Stock compositor pixels differ from the firmware background. See {result}")
    return bounds


def verify(vm, kernel, timeout):
    result = Path(tempfile.mkdtemp(prefix="verify-", dir=vm))
    print(f"Verification output: {result}", flush=True)
    raw = result / "capture.raw"
    with raw.open("xb") as f:
        f.truncate(8 * 1024 * 1024)
    log = result / "boot.log"
    capture = drive(raw, "raw", "gr86-bench-capture", "05")
    boot(vm, kernel, f"{BOOT} {SYSTEMD} gr86.verify=1", capture,
         log=log, snapshot=True, timeout=timeout)
    require_marker(log, "GR86_CAPTURE_OK")
    bounds = check_frame(raw, result)
    raw.unlink()
    print(f"Verified systemd and service bus. SHM client bounds: {bounds}. "
          "All 800x480 stock compositor pixels match the firmware background.")


def upgrade_window(vm, kernel, inputs):
    """Install the display scripts on an existing bench overlay before first graphical boot."""
    revision = window_revision()
    if inputs.get("window_tools_sha256") == revision:
        return
    with tempfile.TemporaryDirectory(dir=vm) as tmp:
        stage = Path(tmp)
        payload = stage / "window.tar"
        with tarfile.open(payload, "w") as tar:
            for name in WINDOW_TOOLS:
                tar.add(HERE / "guest" / name, arcname=name + ".new")
        cmdline = (BOOT + ' init=/bin/sh -- -c "cd /opt/gr86-bench && tar xf /dev/vdb && '
                   'chmod 755 display.sh.new && mv scanout.py.new scanout.py && mv display.sh.new display.sh && '
                   'mv gr86-bench.service.new /etc/systemd/system/gr86-bench.service && '
                   'sync && echo GR86_WINDOW_INSTALLED && /sbin/reboot -f"')
        log = vm / "window-upgrade.log"
        boot(vm, kernel, cmdline, drive(payload, "raw", "gr86-window-tools", "05", ",readonly=on"),
             log=log, timeout=180)
        require_marker(log, "GR86_WINDOW_INSTALLED")
        inputs["window_tools_sha256"] = revision
        manifest = stage / "inputs.json"
        manifest.write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")
        manifest.replace(vm / "inputs.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    cluster = commands.add_parser("cluster", help="open the portable A14 head unit and native QNX meter")
    cluster.add_argument("--package", type=Path,
                         default=Path(__file__).resolve().parents[2] / "local-files/local-data/emulation/paired-a14/runtime",
                         help="extracted portable emulator with the meter integration applied")
    cluster.add_argument("--check", action="store_true", help="validate the staged pair without booting")
    create = commands.add_parser("build")
    create.add_argument("vm", type=Path)
    for name in ("kernel", "rootfs", "display-runtime"):
        create.add_argument("--" + name, type=Path, required=True)
    for name in ("run", "verify", "inventory"):
        cmd = commands.add_parser(name)
        cmd.add_argument("vm", type=Path)
        if name in ("verify", "inventory"):
            cmd.add_argument("--timeout", type=int, default=600 if name == "inventory" else 300,
                             help="whole VM timeout in seconds")
        else:
            cmd.add_argument("--headless", action="store_true", help="run with just the serial console")
            cmd.add_argument("--display-test", action="store_true", help="launch the stock desktop-shell display test")
            cmd.add_argument("--full-surface", action="store_true",
                             help="show the entire 1600x480 factory surface beside the controls")
            cmd.add_argument("--mesa-cache", type=Path, help="directory for the pinned software EGL packages")
            cmd.add_argument("--audio-wav", type=Path, help="write guest PCM to a new WAV file")
            cmd.add_argument("--usb-media", type=Path, help="attach a raw USB media disk image read-only")
            cmd.add_argument("--virtual-radios", action="store_true",
                             help="attach the private simulated Wi-Fi AP, Bluetooth controller and phone")
    args = parser.parse_args()
    if args.command == "cluster":
        native_meter.run_pair(args.package, args.check)
        return
    if args.command == "build":
        build(args)
        return
    vm = args.vm.resolve()
    inputs = json.loads((vm / "inputs.json").read_text(encoding="utf-8"))
    kernel = vm / inputs["kernel"]["path"]
    if args.command == "inventory":
        directory = factory_runtime.prepare(vm, kernel, boot, drive, tool, BOOT, require_marker)
        result = Path(tempfile.mkdtemp(prefix="inventory-", dir=vm))
        archive = result / "inventory.tgz"
        log = result / "boot.log"
        extra = factory_runtime.devices(directory, drive, snapshot=True)
        extra += factory_usb("none,id=hostaudio")
        boot(directory, kernel, f"{BOOT} {SYSTEMD} gr86.factory=1 gr86.inventory=1", extra,
             log=log, serial_file=archive, snapshot=True, timeout=args.timeout)
        require_marker(log, "GR86_INVENTORY_OK")
        require_marker(log, digest(archive) + "  /run/gr86-inventory.tgz")
        print(f"Factory service inventory and IVI surface capture: {archive}")
        return
    if args.command == "run":
        window = not args.headless
        cmdline = f"{BOOT} {SYSTEMD}" + (" gr86.window=1" if window else "")
        if args.full_surface:
            if args.headless or args.display_test:
                parser.error("--full-surface requires the windowed factory display")
            cmdline += " gr86.full_surface=1"
        if args.display_test:
            if args.virtual_radios:
                parser.error("--virtual-radios requires the factory guest")
            upgrade_window(vm, kernel, inputs)
            boot(vm, kernel, cmdline, window=window)
            return
        directory = factory_runtime.prepare(vm, kernel, boot, drive, tool, BOOT, require_marker, args.mesa_cache)
        extra = factory_runtime.devices(directory, drive)
        audio = "dsound" if os.name == "nt" else "sdl"
        audio_config = audio + ",id=hostaudio"
        if args.audio_wav:
            wav = args.audio_wav.resolve()
            if wav.exists():
                raise ValueError(f"Audio capture already exists: {wav}")
            audio_config = "wav,id=hostaudio,path=" + str(wav).replace(",", ",,")
        extra += factory_usb(audio_config)
        if window:
            extra += ["-device", "usb-tablet,bus=usb.0,port=3"]
        if args.usb_media:
            media = args.usb_media.resolve(strict=True)
            if not media.is_file():
                raise ValueError(f"Expected a raw USB media image: {media}")
            filename = str(media).replace(",", ",,")
            extra += ["-drive", f"file={filename},if=none,format=raw,id=media,readonly=on",
                      "-device", "usb-storage,bus=usb.0,port=1.2,drive=media"]
        radios = nullcontext([])
        if args.virtual_radios:
            cmdline += " gr86.radios=1"
            radios = radio_runtime.companion(vm, tool("qemu-system-x86_64"))
        with radios as radio_devices:
            boot(directory, kernel, cmdline + " gr86.factory=1", extra + radio_devices, window=window)
        if args.audio_wav:
            finalize_wav(wav)
    else:
        verify(vm, kernel, args.timeout)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.SubprocessError, ImportError) as error:
        sys.exit(str(error))
