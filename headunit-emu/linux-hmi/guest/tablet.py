"""Forward reports from QEMU's USB tablet to the guest Xvfb pointer."""
import ctypes as C
import struct
import sys
from front_panel import FrontPanel, WIDTH, HEIGHT, button_at


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


def main(panel_x):
    usb = C.CDLL("libusb-1.0.so.0")
    x11 = C.CDLL("libX11.so.6")
    test = C.CDLL("libXtst.so.6")
    handle = C.c_void_p
    ctx = handle()
    init = bind(usb, "libusb_init", C.c_int, C.POINTER(handle))
    open_tablet = bind(usb, "libusb_open_device_with_vid_pid", handle, handle, C.c_uint16, C.c_uint16)
    claim = bind(usb, "libusb_claim_interface", C.c_int, handle, C.c_int)
    transfer = bind(usb, "libusb_interrupt_transfer", C.c_int, handle, C.c_ubyte, handle,
                    C.c_int, C.POINTER(C.c_int), C.c_uint)
    display_open = bind(x11, "XOpenDisplay", handle, C.c_char_p)
    motion = bind(test, "XTestFakeMotionEvent", C.c_int, handle, C.c_int, C.c_int, C.c_int, C.c_ulong)
    button = bind(test, "XTestFakeButtonEvent", C.c_int, handle, C.c_uint, C.c_int, C.c_ulong)
    flush = bind(x11, "XFlush", C.c_int, handle)
    if init(C.byref(ctx)) != 0:
        raise RuntimeError("libusb initialization failed")
    tablet = open_tablet(ctx, 0x0627, 0x0001)
    if not tablet or claim(tablet, 0) != 0:
        raise RuntimeError("QEMU USB tablet interface unavailable")
    display = display_open(b":84")
    if not display:
        raise RuntimeError("Cannot connect to Xvfb :84")
    previous = 0
    panel = FrontPanel(x11, display, bind, panel_x)
    stock_drag = False
    side_press = False
    report = C.create_string_buffer(8)
    length = C.c_int()
    print("GR86 USB tablet ready", flush=True)
    while True:
        result = transfer(tablet, 0x81, report, len(report), C.byref(length), 1000)
        if result == -7:  # LIBUSB_ERROR_TIMEOUT while idle
            continue
        if result != 0 or length.value != 6:
            raise RuntimeError("Unexpected tablet transfer: %d, %d bytes" % (result, length.value))
        buttons, x, y, wheel = struct.unpack("<BHHb", report.raw[:6])
        x = x * (panel_x + WIDTH - 1) // 32767
        y = y * (HEIGHT - 1) // 32767
        in_panel = x >= panel_x
        key = button_at(x - panel_x, y) if in_panel else None
        motion(display, 0, min(x, panel_x - 1) if stock_drag else x, y, 0)
        if (previous ^ buttons) & 1:
            if buttons & 1:
                side_press, stock_drag = in_panel, not in_panel
                if side_press:
                    panel.press(key)
                else:
                    button(display, 1, 1, 0)
            else:
                if side_press:
                    panel.release(key)
                elif stock_drag:
                    button(display, 1, 0, 0)
                side_press = stock_drag = False
        if buttons & 2 and not previous & 2:
            if in_panel:
                panel.latch(key)
            else:
                panel.send("HOME")
        if (previous ^ buttons) & 4:
            button(display, 2, int(bool(buttons & 4)), 0)
        if wheel and in_panel and key in ("VOLDOWN", "VOLUP", "POWER", "TUNEDOWN", "TUNEUP", "TUNE"):
            prefix = "VOL" if key in ("VOLDOWN", "VOLUP", "POWER") else "TUNE"
            for _ in range(abs(wheel)):
                panel.activate(prefix + ("UP" if wheel > 0 else "DOWN"))
            panel.draw()
        elif wheel and not in_panel:
            code = 4 if wheel > 0 else 5
            for _ in range(abs(wheel)):
                button(display, code, 1, 0)
                button(display, code, 0, 0)
        flush(display)
        previous = buttons


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 800)
