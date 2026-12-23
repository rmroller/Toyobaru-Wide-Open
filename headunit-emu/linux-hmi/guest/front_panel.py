"""Draw and operate the GR86 faceplate beside the factory display in the windowed VM."""
import ctypes as C
import re
import socket
import subprocess
import time


WIDTH, HEIGHT = 240, 480
PANEL_SOCKET = "/run/gr86-air/home-button.sock"
BUTTONS = (
    ("HOME", "Home", 12, 43, 104, 34), ("RADIO", "Radio", 124, 43, 104, 34),
    ("PHONE", "Phone", 12, 83, 104, 34), ("APPS", "Apps", 124, 83, 104, 34),
    ("VOLDOWN", "−", 12, 151, 44, 35), ("POWER", "Push", 62, 151, 116, 35),
    ("VOLUP", "+", 184, 151, 44, 35),
    ("TUNEDOWN", "−", 12, 221, 44, 35), ("TUNE", "Push", 62, 221, 116, 35),
    ("TUNEUP", "+", 184, 221, 44, 35),
    ("PREV", "Seek down", 12, 276, 104, 34), ("NEXT", "Seek up", 124, 276, 104, 34),
    ("DEALER", "Dealer menu", 12, 363, 216, 36), ("FACTORY", "Factory menu", 12, 405, 216, 36),
)


def button_at(x, y):
    for key, _, left, top, width, height in BUTTONS:
        if left <= x < left + width and top <= y < top + height:
            return key


class FrontPanel:
    def __init__(self, x11, display, bind, panel_x):
        ptr, num, xid = C.c_void_p, C.c_int, C.c_ulong
        root = bind(x11, "XDefaultRootWindow", xid, ptr)(display)
        screen = bind(x11, "XDefaultScreen", num, ptr)(display)
        visual = bind(x11, "XDefaultVisual", ptr, ptr, num)(display, screen)
        create = bind(x11, "XCreateSimpleWindow", xid, ptr, xid, num, num, C.c_uint, C.c_uint,
                      C.c_uint, xid, xid)
        window = create(display, root, panel_x, 0, WIDTH, HEIGHT, 0, 0, 0x161C25)
        cursor = bind(x11, "XCreateFontCursor", xid, ptr, C.c_uint)(display, 68)  # XC_left_ptr
        bind(x11, "XDefineCursor", num, ptr, xid, xid)(display, window, cursor)
        bind(x11, "XMapRaised", num, ptr, xid)(display, window)
        self.flush = lambda: x11.XFlush(display)
        cairo = C.CDLL("libcairo.so.2")
        # The stock Cairo ships the image backend. Send its RGB24 pixels to Xvfb.
        surface = bind(cairo, "cairo_image_surface_create", ptr, num, num, num)
        self.surface = surface(1, WIDTH, HEIGHT)
        pixels = bind(cairo, "cairo_image_surface_get_data", ptr, ptr)(self.surface)
        create_image = bind(x11, "XCreateImage", ptr, ptr, ptr, C.c_uint, num, num,
                            ptr, C.c_uint, C.c_uint, num, num)
        image = create_image(display, visual, 24, 2, 0, pixels, WIDTH, HEIGHT, 32, WIDTH * 4)
        gc = bind(x11, "XDefaultGC", ptr, ptr, num)(display, screen)
        blit = bind(x11, "XPutImage", num, ptr, xid, ptr, ptr, num, num, num, num, C.c_uint, C.c_uint)
        self.blit = lambda: blit(display, window, gc, image, 0, 0, 0, 0, WIDTH, HEIGHT)
        self.context = bind(cairo, "cairo_create", ptr, ptr)(self.surface)
        real = C.c_double
        self.rgb = bind(cairo, "cairo_set_source_rgb", None, ptr, real, real, real)
        self.rectangle = bind(cairo, "cairo_rectangle", None, ptr, real, real, real, real)
        self.fill = bind(cairo, "cairo_fill", None, ptr)
        self.move = bind(cairo, "cairo_move_to", None, ptr, real, real)
        self.font = bind(cairo, "cairo_select_font_face", None, ptr, C.c_char_p, num, num)
        self.size = bind(cairo, "cairo_set_font_size", None, ptr, real)
        self.show = bind(cairo, "cairo_show_text", None, ptr, C.c_char_p)
        self.extents = bind(cairo, "cairo_text_extents", None, ptr, C.c_char_p, C.POINTER(real))
        self.finish_frame = bind(cairo, "cairo_surface_flush", None, ptr)
        self.sender = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sender.setblocking(False)
        self.pressed = None
        self.press_at = 0
        self.held_seek = set()
        self.tune_pushes = 0
        self.status = ""
        self.audio_off = False
        self.muted_before_off = False
        self.draw()

    def block(self, color, x, y, width, height):
        self.rgb(self.context, *color)
        self.rectangle(self.context, x, y, width, height)
        self.fill(self.context)

    def text(self, value, x, baseline, size=14, bold=False, center=False, dim=False):
        data = value.encode("utf-8")
        self.font(self.context, b"Roboto", 0, int(bold))
        self.size(self.context, size)
        if center:
            extent = (C.c_double * 6)()
            self.extents(self.context, data, extent)
            x -= extent[0] + extent[2] / 2
        self.rgb(self.context, *((0.69, 0.75, 0.81) if dim else (0.96, 0.97, 0.99)))
        self.move(self.context, x, baseline)
        self.show(self.context, data)

    def draw(self):
        self.block((0.08, 0.10, 0.14), 0, 0, WIDTH, HEIGHT)
        self.block((0.33, 0.37, 0.43), 0, 0, 1, HEIGHT)
        self.text("Head unit controls", 12, 28, 19, True)
        self.text("Power / Volume", 12, 142, 14, True)
        self.text("Tune / Scroll", 12, 212, 14, True)
        self.text("Right-click Seek to hold", 12, 329, 12, dim=True)
        self.text("Menu shortcuts", 12, 355, 14, True)
        for key, label, x, y, w, h in BUTTONS:
            color = (0.18, 0.22, 0.28)
            if key in ("DEALER", "FACTORY"):
                color = (0.16, 0.27, 0.37)
            if key == self.pressed or key in self.held_seek:
                color = (0.10, 0.40, 0.52)
            self.block(color, x, y, w, h)
            self.text(label, x + w / 2, y + h / 2 + 5, 15, center=True)
        self.text(self.status, 12, 465, 12, dim=True)
        self.finish_frame(self.surface)
        self.blit()
        self.flush()

    def send(self, key):
        try:
            self.sender.sendto(key.encode("ascii"), PANEL_SOCKET)
        except OSError:
            self.status = "HMI is unavailable"
            return False
        return True

    def latch(self, key):
        if key in ("PREV", "NEXT"):
            self.held_seek.symmetric_difference_update([key])
            self.tune_pushes = 0
            self.status = "Seek held" if self.held_seek else "Seek released"
            self.draw()

    def press(self, key):
        self.pressed = key
        self.press_at = time.monotonic()
        self.draw()

    def release(self, key):
        pressed, self.pressed = self.pressed, None
        if key and key == pressed:
            self.activate(key, time.monotonic() - self.press_at)
        self.draw()

    def mixer(self, value=None):
        control = "Audio Output Volume Control"
        command = ["amixer", "-c", "Audio"]
        command += ["sget", control] if value is None else ["sset", control, value]
        try:
            output = subprocess.check_output(command, stderr=subprocess.STDOUT).decode("ascii", "replace")
        except (OSError, subprocess.CalledProcessError):
            self.status = "Audio mixer unavailable"
            return None
        muted = "[off]" in output
        percent = re.search(r"\[(\d+%)\]", output)
        self.status = "Muted" if muted else "Volume " + (percent.group(1) if percent else "on")
        return muted

    def activate(self, key, duration=0):
        self.status = ""
        if key in ("VOLUP", "VOLDOWN"):
            self.mixer("5%+" if key == "VOLUP" else "5%-")
        elif key == "POWER":
            if duration >= 10:
                if subprocess.call(["systemctl", "--no-block", "reboot"]) == 0:
                    self.status = "Restarting the emulator"
                else:
                    self.status = "Restart request failed"
            elif duration >= 1 or self.audio_off:
                if self.audio_off:
                    if self.mixer("mute" if self.muted_before_off else "unmute") is not None:
                        self.audio_off = False
                        self.send("HOME")
                else:
                    muted = self.mixer()
                    if muted is not None and self.mixer("mute") is not None:
                        self.muted_before_off = muted
                        self.audio_off = True
                        self.send("SCREENOFF")
            else:
                self.mixer("toggle")
        elif key == "TUNE" and len(self.held_seek) == 2:
            self.tune_pushes += 1
            self.status = "Tune press %d of 6" % self.tune_pushes
            if self.tune_pushes == 6:
                self.held_seek.clear()
                self.tune_pushes = 0
                self.send("DEALER")
        elif key == "TUNE":
            if duration >= 1:
                self.send("SOUND")
            else:
                self.status = "Tune pressed"
        elif key in ("PREV", "NEXT") and duration >= 1:
            delta = min(3600, round(duration * 4))
            self.send("SEEK:%d" % (-delta if key == "PREV" else delta))
        else:
            self.send(key)
