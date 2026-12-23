"""Mirror the portable A14 VM's native meter scanout into a Windows window."""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time


METER_HEADER = b"P6\n480 272\n255\n"
NATIVE_HEADER = b"P6\n272 480\n255\n"
FRAME_BYTES = len(METER_HEADER) + 480 * 272 * 3
FRAME_NAME = "native-meter.ppm"
FIRST_VISIBLE_FRAME = "native-meter-first-visible.ppm"
QMP_SOCKET = "/tmp/gr86-meter.qmp"
FRAME_DISK = Path("/tmp/gr86-meter-frame.img")
DISK_MAGIC = b"GR86 native meter frame v1\0"
SECTOR = 512
RGBA_BYTES = 272 * 480 * 4


def prepare_frame_disk():
    with FRAME_DISK.open("xb") as disk:
        disk.write(DISK_MAGIC)
        disk.truncate(2 * SECTOR + 2 * RGBA_BYTES)


class RendererFrames:
    """Read complete, live EGL frames from the private guest block device."""

    def __init__(self, disk):
        self.disk = disk
        self.generation = 0
        self.slot = None
        self.frame = None
        self.updated = 0

    def read(self):
        self.disk.seek(SECTOR)
        header = self.disk.read(16)
        if len(header) != 16:
            return None
        generation, slot, width, height = struct.unpack("<4I", header)
        if not generation or slot > 1 or (width, height) != (272, 480):
            return None
        if generation == self.generation:
            return self.frame if time.monotonic() - self.updated < 15 else None
        # MIDDraw draws once, then presents the undrawn double buffer:
        # prefer the slot that carries RGB pixels, else mirror the black
        # buffer faithfully. Re-read on every generation: the same slot can
        # carry a new page.
        for candidate in (slot, slot ^ 1):
            self.disk.seek(2 * SECTOR + candidate * RGBA_BYTES)
            pixels = self.disk.read(RGBA_BYTES)
            self.disk.seek(SECTOR)
            if self.disk.read(16) != header or len(pixels) != RGBA_BYTES:
                return self.frame
            if any(pixels[channel::4].count(0) < width * height
                   for channel in range(3)):
                break
        stride = width * 4
        rgb = bytearray(width * height * 3)
        for y in range(height):
            row = pixels[(height-1-y)*stride:(height-y)*stride]
            start = y * width * 3
            end = start + width * 3
            for channel in range(3):
                rgb[start+channel:end:3] = row[channel::4]
        self.frame = NATIVE_HEADER + rgb
        self.generation, self.slot, self.updated = generation, slot, time.monotonic()
        return self.frame


def meter_pixels(data):
    return len(data) == FRAME_BYTES and data.startswith((METER_HEADER, NATIVE_HEADER))


def has_visible_pixels(frame):
    return frame.count(0, len(METER_HEADER)) != FRAME_BYTES - len(METER_HEADER)


def command(stream, name, **arguments):
    stream.write(json.dumps({"execute": name, "arguments": arguments}).encode() + b"\n")
    stream.flush()
    while True:
        line = stream.readline()
        if not line:
            raise EOFError("QNX display monitor closed")
        response = json.loads(line)
        if "error" in response:
            raise ValueError(f"{name}: {response['error']}")
        if "return" in response:
            return response["return"]


def mirror(stream, control, renderer=None):
    if "QMP" not in json.loads(stream.readline()):
        raise ValueError("Missing QEMU display monitor greeting")
    command(stream, "qmp_capabilities")
    pending = control / (FRAME_NAME + ".new")
    last = None
    seen_visible = False
    with tempfile.TemporaryDirectory() as tmp:
        sample = Path(tmp) / "scanout.ppm"
        try:
            while True:
                frame = renderer.read() if renderer else None
                if frame is None:
                    command(stream, "screendump", device="gr86paired", head=2,
                            format="ppm", filename=str(sample))
                    frame = sample.read_bytes() if sample.stat().st_size == FRAME_BYTES else None
                if frame is not None:
                    if meter_pixels(frame) and frame != last:
                        pending.write_bytes(frame)
                        # A Windows reader can briefly prevent replacement.
                        try:
                            pending.replace(control / FRAME_NAME)
                        except PermissionError:
                            pass
                        else:
                            last = frame
                            if not seen_visible and has_visible_pixels(frame):
                                pending.write_bytes(frame)
                                pending.replace(control / FIRST_VISIBLE_FRAME)
                                seen_visible = True
                time.sleep(0.12)
        finally:
            pending.unlink(missing_ok=True)


def capture(control):
    """Start at QEMU initialization to include any native meter opening frames."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(10)
        deadline = time.monotonic() + 10
        while True:
            try:
                sock.connect(QMP_SOCKET)
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.1)
        try:
            with sock.makefile("rwb") as stream:
                if FRAME_DISK.is_file():
                    with FRAME_DISK.open("rb", buffering=0) as disk:
                        mirror(stream, control, RendererFrames(disk))
                else:
                    mirror(stream, control)
        except (BrokenPipeError, ConnectionResetError, EOFError):
            session = control / "session.json"
            if not session.is_file() or json.loads(session.read_text())["state"] != "stopped":
                raise


def show(control):
    import tkinter as tk
    root = tk.Tk()
    root.title("GR86 Digital Cluster")
    root.geometry("480x272")
    root.resizable(False, False)
    label = tk.Label(root, bg="black", fg="white",
                     borderwidth=0, highlightthickness=0)
    label.pack(fill="both", expand=True)
    path = control / FRAME_NAME
    previous = None
    started = time.monotonic()

    def refresh():
        nonlocal previous
        if previous is None:
            elapsed = int(time.monotonic() - started)
            label.configure(text=f"Waiting for the first QNX meter frame ({elapsed // 60}:{elapsed % 60:02d})\n"
                                 "The center display opens after QNX services are ready.")
        try:
            with path.open("rb") as source:
                stamp = os.fstat(source.fileno()).st_mtime_ns
                if stamp != previous:
                    frame = source.read(FRAME_BYTES + 1)
                    if meter_pixels(frame):
                        photo = tk.PhotoImage(data=frame, format="PPM")
                        root.geometry(f"{photo.width()}x{photo.height()}")
                        label.configure(image=photo, text="")
                        label.image = photo
                        root.title("GR86 Digital Cluster" if has_visible_pixels(frame)
                                   else "GR86 Digital Cluster (QNX output is black)")
                        previous = stamp
        except (FileNotFoundError, PermissionError):
            pass
        root.after(120, refresh)

    refresh()
    root.mainloop()


def run_pair(package, check=False):
    """Use the package's paired Linux and QNX boot so both displays share vehicle services."""
    if os.name != "nt":
        raise ValueError("The portable paired launcher requires Windows.")
    package = package.resolve(strict=True)
    graphics = package / "tools" / "graphics"
    script = graphics / "start_a14_home.ps1"
    pair = graphics / "run_qnx_vmvga_emmc_dualpair.ps1"
    whpx = graphics / "run_pair_whpx.py"
    if (not pair.is_file() or "GR86_NATIVE_METER_MODULE" not in pair.read_text(encoding="utf-8-sig")
            or not whpx.is_file() or "GR86_CONTAINER_ENGINE" not in whpx.read_text(encoding="utf-8")):
        raise ValueError("Apply a14-digital-cluster.patch to the extracted A14 package first.")
    profile = package / "tmp" / "a14-home"
    args = ["powershell.exe", "-NoProfile", "-File", str(script)]
    if not (profile / "panel.json").is_file() and (profile / "projection.json").is_file():
        args.append("-ProjectionLink")
    if check:
        args.append("-CheckOnly")
    module = Path(__file__).resolve()
    env = {**os.environ, "GR86_NATIVE_METER_MODULE": str(module), "GR86_CONTAINER_ENGINE": "podman"}
    env.setdefault("GR86_PARKED_METER_INPUTS", "1")
    if sys.version_info[:2] == (3, 12):
        env["GR86_CLUSTER_PYTHON312"] = sys.executable
    viewer = None
    control = None
    with subprocess.Popen(args, cwd=package, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace") as pair_process:
        try:
            for line in pair_process.stdout:
                print(line, end="", flush=True)
                prefix = "GR86_SERIAL_RPC_CONTROL_DIR="
                if not check and viewer is None and line.startswith(prefix):
                    control = Path(line[len(prefix):].strip()).resolve(strict=True)
                    if control.parent != package / "tmp" or not control.name.startswith("qnx-serial-rpc."):
                        raise ValueError("Unexpected QNX session directory from the paired launcher")
                    viewer = subprocess.Popen([sys.executable, str(module), "show", str(control)],
                                              creationflags=subprocess.CREATE_NO_WINDOW)
            if pair_process.wait():
                raise ValueError("A14 pair did not complete. See the launcher output above.")
            if not check and (control is None or not (control / FRAME_NAME).is_file()):
                raise ValueError("The QNX session ended before it produced a native 480 × 272 meter frame.")
            if not check and not (control / FIRST_VISIBLE_FRAME).exists():
                print("QNX supplied meter frames. Every captured frame was black.", flush=True)
        finally:
            if viewer is not None:
                viewer.terminate()
                viewer.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("capture", "show"))
    parser.add_argument("control", type=Path)
    args = parser.parse_args()
    if args.mode == "capture":
        capture(args.control)
    else:
        show(args.control)
