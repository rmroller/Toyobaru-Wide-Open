"""Mirror the guest Xvfb screen to the QEMU Bochs display's linear framebuffer."""
import ctypes
import os
import struct
import sys
import time
from contextlib import contextmanager
from pathlib import Path

# The window launcher assigns bochs-display to this slot. Avoid physical GPUs.
DEVICE = Path("/sys/bus/pci/devices/0000:00:07.0")
HEIGHT = 480
FRAME_INTERVAL = 1.0 / 30


def pixels_offset(source, screen_width=800):
    # XWD v7 uses a big-endian 25-word header and 12-byte colormap entries.
    header = struct.unpack(">25I", source.read(100))
    size, version, image_format, depth, width, height, xoffset, byte_order = header[:8]
    bpp, stride, visual, red, green, blue = header[11:17]
    if (version, image_format, depth, width, height, xoffset, byte_order) != (7, 2, 24, screen_width, HEIGHT, 0, 0):
        raise ValueError("Unexpected Xvfb screen format or dimensions")
    if (bpp, stride, visual, red, green, blue) != (32, width * 4, 4, 0xff0000, 0xff00, 0xff):
        raise ValueError("Xvfb must supply packed, little-endian TrueColor pixels")
    offset = size + 12 * header[19]
    if size < 100 or offset + stride * height > os.fstat(source.fileno()).st_size:
        raise ValueError("Truncated Xvfb framebuffer")
    return offset


@contextmanager
def pci_bar(resource, length):
    # The firmware's Python omits the mmap module. Use its existing libc binding.
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_long)
    libc.munmap.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
    with (DEVICE / resource).open("r+b", buffering=0) as bar:
        address = libc.mmap(None, length, 3, 1, bar.fileno(), 0)  # READ | WRITE, MAP_SHARED
        if address == ctypes.c_void_p(-1).value:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), str(DEVICE / resource))
        try:
            yield address
        finally:
            libc.munmap(address, length)


def mirror(path, width=800, visible_width=None):
    if visible_width is None:
        visible_width = width
    if (width, visible_width) not in ((800, 800), (1040, 1040), (1600, 1040), (1840, 1840)):
        raise ValueError("Unsupported bench framebuffer and window dimensions")
    frame_bytes = width * HEIGHT * 4
    if [(DEVICE / key).read_text().strip() for key in ("vendor", "device", "class")] != [
            "0x1234", "0x1111", "0x038000"]:
        raise ValueError("Expected a QEMU Bochs display at PCI slot 07")
    # PCI sysfs balances writes to enable. Firmware may already have enabled memory decoding.
    with (DEVICE / "enable").open("w") as enable:
        enable.write("1")
    try:
        with path.open("rb", buffering=0) as source, pci_bar("resource2", 4096) as control, \
                pci_bar("resource0", frame_bytes) as fb:
            offset = pixels_offset(source, width)
            # QEMU's flat Bochs DISPI register bank starts at BAR2 + 0x500.
            # Set virtual width after enabling the mode, which resets the stride.
            for index, value in ((4, 0), (1, visible_width), (2, HEIGHT), (3, 32),
                                 (4, 0x41), (6, width), (8, 0), (9, 0)):
                ctypes.c_uint16.from_address(control + 0x500 + 2 * index).value = value
            print("GR86 live framebuffer ready (%dx480)" % visible_width, flush=True)
            previous = None
            while True:
                frame = os.pread(source.fileno(), frame_bytes, offset)
                if len(frame) != frame_bytes:
                    raise ValueError("Incomplete Xvfb frame")
                if frame != previous:
                    ctypes.memmove(fb, frame, frame_bytes)
                    previous = frame
                time.sleep(FRAME_INTERVAL)
    finally:
        with (DEVICE / "enable").open("w") as enable:
            enable.write("0")


if __name__ == "__main__":
    mirror(Path(sys.argv[1]), *(int(value) for value in sys.argv[2:]))
