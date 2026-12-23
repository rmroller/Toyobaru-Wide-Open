"""Contextual A14 front-panel shortcuts, limited to verified UI surfaces.

The physical Home switch travels through QNX, independently of this module.
These shortcuts use a fresh QEMU frame and the same virtual USB tablet as
the main window. They never accept VM commands; the only free coordinate is an
explicit, screen-bounded TAP:x,y written to the local navigation inbox.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import subprocess
import time


def start_panel(root, run, control, guest):
    """Compile once per disposable visible session. No persisted UI setting."""
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    target = run / "A14Panel.exe"
    if target.exists() or not compiler.is_file():
        raise FileNotFoundError("A14 panel compiler or fresh staging folder unavailable")
    env = dict(os.environ, TEMP=str(run), TMP=str(run), TMPDIR=str(run))
    subprocess.run([str(compiler), "/nologo", "/target:winexe", "/optimize+", "/codepage:65001",
                    "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
                    "/out:" + str(target), str(root / "tools/graphics/A14Panel.cs")],
                   cwd=root, stdin=subprocess.DEVNULL, capture_output=True, env=env,
                   creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    return subprocess.Popen([str(target), str(control), str(guest.pid)], cwd=root, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def patch_hash(rgb, x, y, w, h):
    digest = hashlib.sha256()
    for row in range(y, y + h):
        begin = (row * 800 + x) * 3
        digest.update(rgb[begin:begin + 3*w])
    return digest.hexdigest()


# English A14 mode heading including the complete top-left house button.
# Do not match the button alone, a submenu, or a dimmed modal background.
MODE_HEADERS = {
    "e40b3d12a3124f9dff709345772e6e2e00291f0cc5d65d16810d46510f31fc16": "factory",
    "446c6fb69c92a4884c2f038f8acda93782ba6646ee94c9e1cd848ec0c6ac39a3": "dealer",
}


# Settings/Maintenance submenu title bars (same 280,45 240x45 patch as
# maintenance/display/clock), each hash stable across 1-8 captures in Stage 2
# FEAT-003. Checked before the generic close glyph so each gets its own rows.
SUBMENU_TITLES = {
    "29fd4ab780b94bc683d441a71ab40b6ca9a994acc69d2568168bbe0950042023": "wifi",
    "c8641522bcdc9e192fcdc45b2dc6476fc7d79272f45c15a7e7877051328ebb41": "wifi-available",
    "dc67f4c977419e2f30f66094f2deb0cd118f0e955e10ceac315cf289adf56291": "wifi-wps",
    "72432b3bfe71e84493fdb6d67411422b5ae96d29db1da881ae37cad7627fc5d5": "time-setting",
    "98d1902b1dd0240200ec04ff59d9b5f2e855b795ae742d9fb4327b0d2a733529": "bright-contrast",
    "6b546cd3f7ac5c9382a34d66edf9e35f705553a71d575937bfbda51efc31c3d1": "reminder",
    "7461742aa74c1da6a91a2273c8196958f1861a74f0e40a75e61e480231d2ad09": "software-update",
    "76b06d42362d8f6749bb37ee8aecab601a7d861154f6628eefbb504ce4d0bc67": "foss",
    "8e7c4e61292938b62e7eca493c64cca979a795b2b734d870d0ff023036badabc": "audio-settings",
    "57e6f07a213e624c9a585ed2713fa2451f1ea0cfae88a22c35239747d58150dc": "engine-oil",
    "eee61e1b99f7b451bbbe5f038797e8b87998379d51139ea060842640c5d9cf81": "tires",
    "0d37364b7bc6d091fec3f39d255622863f35898065a57d0963afe326f4745d58": "oil-filter",
    "52753eb4c87e21e1c65fca70469f4a5a91f4a1da03a5a641c87512e559cc2b0c": "maint-schedule",
    "b9bbee763659268574d7a61ffc0b2950253542e0743eae2f331f2fe72f03d40d": "notify-date",
    "aa04c18a611f06fa525a79616f91cc4393e5e5fb1f5b599fe6b85a708a320049": "notify-distance",
    # Dealership Mode nested screens (Stage 2 FEAT-004). Their "< BACK" sits at
    # the upper left. Dealer > Software Update shares the Settings title hash.
    "ead98231eaea79fa8a26ed06a6a484d125b91564d96fea8d5b3ea65e5112870b": "dealer-connection",
    "57fd9478307e1f8a5853be73798932886d9d1324089099c83f303d60fe669a3c": "dealer-function-check",
    "937a0fcf46fcb9e49f455d0fcd3854eea2306da5520ed04d6f15fe73e285e04b": "dealer-panel-switch",
    "b76412a059d93e10277bcf465f4fc9faeeb622a812d0ec9e1dd5d9cb3e6c447a": "dealer-touch-switch",
    "7edcb4cab900af636db91c37faa8240e863304633eab2484ee5b34a2fee5d88b": "dealer-microphone",
    "d5c2b8b1b4c2c06b559f344c52e3edfe3889e15dbc49b598e08115723a5c5426": "dealer-nav-sensor",
    "ba571a14ef441a0218588522b78f5e2ab3ff9794be65cdb28618e2abbb362993": "dealer-sensors-check",
    "93ef08ace570ce511518f8be0d22c6f15d0ac7ae13844e34dfc3b4cb727259c9": "product-info",
    "44424e028422eb5405c9c52794716ed31ff493386273986a2ff1840e0747a384": "dealer-vehicle-signal",
    "856e2211f113da67eb8950bca3762c78a15e179845a52bc303f99d7588f0157e": "dealer-diag-recorder",
    "2275722165e386d8ddfd6c7d64fef68b94a0cb519e8417c593030fc7ddb6b36b": "dealer-settings",
    "6cb8eb0b275a6c4cff8bdc3e8cbc997215101a6052fbc88dd6d43c3de2e6fbf8": "dealer-camera",
}
DEALER_SUB = {b"SUB_BACK": (87, 65)}
TAP_REFUSED = {"software-update", "update-initializing", "dealer-settings"}
MAINT_ITEM = {b"BACK": (723, 65), b"SUB_BACK": (87, 64), b"NOTIFY_DATE": (400, 131),
              b"NOTIFY_DISTANCE": (400, 200), b"UPDATE": (653, 420)}


def identify(data, home):
    if not data or not data.startswith(b"P6\n800 480\n255\n") or len(data) != 1152015:
        return "other"
    if home:
        return "home"
    rgb = memoryview(data)[-800 * 480 * 3:]
    mode = MODE_HEADERS.get(patch_hash(rgb, 43, 35, 521, 58))
    if mode:
        return mode
    # A14 English "No Device Connected" / "Do you want to add a device?"
    # Include both answers and the complete prompt. No clock or contacts.
    if patch_hash(rgb, 50, 162, 700, 158) == "d4749656e14a22abb44090dfc7e34a179fed9e3ef0c41ac9ff101b377e347413":
        return "phone-add"
    # "Add Device" button glyph+label only. The dialog title region above it
    # was found to vary hash between otherwise-identical captures (likely an
    # animated "Please wait." glyph in that band) and is not a reliable key.
    if patch_hash(rgb, 50, 434, 170, 35) == "b7160b07b464a5cff8089e5d73343a88951eb2dc05c8a8a55c64eee4107b141b":
        return "phone-wait"
    # Maintenance's own title bar (CARINF004 scene). Check before the
    # generic close glyph so its four row gears and Reset get their own
    # coordinates instead of falling back to only a working Back.
    if patch_hash(rgb, 280, 45, 240, 45) == "83860c769296f0ce74e4a1f8945cfb77781f33a4cf2fcc7f0182e344c5aa3e8c":
        return "maintenance"
    # Settings > Display submenu title bar. Check before the generic close
    # glyph so Brightness/Contrast gets its own coordinate.
    if patch_hash(rgb, 280, 45, 240, 45) == "a65b0f8b55060196831d8e57d7e1cbbb1de20fdfe7ab0339e907b6c368b8f692":
        return "display"
    # Settings > Clock submenu title bar. Check before the generic close
    # glyph so Time Setting gets its own coordinate.
    if patch_hash(rgb, 280, 45, 240, 45) == "18ab794ec3ac7fa7a9d5d5de18e2ed13153ea125d5bcf4816c268c7af6491fc0":
        return "clock"
    # Apps grid modal (Travel Link tile region). Check before the generic
    # close glyph so its three icons get their own coordinates.
    if patch_hash(rgb, 47, 98, 166, 165) == "4b2b463878da5427050091f99379620442c3b15e6bcb67021789593a66e2957b":
        return "apps"
    # Settings' Sound tab (its own tab strip, Audio row in the Clock row's
    # position). Settings reopens to whichever tab was last visited, so a
    # way back to the General tab strip from here is needed in the same
    # session, not just a fresh General-top open.
    if patch_hash(rgb, 29, 131, 154, 45) == "e576926420b119cc912a5c75ff80f228613883dfe6015cc5b1dd38a3a2471b5c":
        return "sound"
    # Dealership Mode > System Information. This nested Dealer screen has no
    # close-X and the Dealer chord does not reset to Dealer's own top list
    # once already inside Dealer mode, so its "< BACK" text button needs its
    # own coordinate rather than the (723, 65) close-X every other screen
    # shares.
    if patch_hash(rgb, 280, 45, 240, 45) == "26400cff19931ebe10d95cc239316e1c70337b370bcb1fd6c6e35db57d5a0b69":
        return "system-info"
    # System Information > Version Information. Same nested-Dealer "< BACK"
    # text button pattern as system-info; this screen also scrolls (MSOC,
    # V-CPU, SXM_SW, RAD_SW, CID rows), so only BACK is cataloged for now.
    if patch_hash(rgb, 280, 45, 240, 45) == "375abc5d3ff456b114283dc4bd6990853fd8d9ea6d609aae21910101b6a79c59":
        return "version-info"
    view = SUBMENU_TITLES.get(patch_hash(rgb, 280, 45, 240, 45))
    if view:
        return view
    # The stock dialog's close glyph is a separate control from its
    # navigation arrow. Never click a generic upper-left tab or a blank.
    if patch_hash(rgb, 702, 43, 43, 43) == "75bdc441e0b964aadac1703743a5d97035ef190b422dec498f66ca722bb97ab4":
        return "close"
    # A14 General tab strip. Check Clock separately, since the list scrolls.
    if patch_hash(rgb, 0, 60, 800, 50) == "0face36340f7ec25c60ac6978e7b3e2971ede8dbbd43dd83a84c79520b8f8881":
        if patch_hash(rgb, 29, 131, 154, 45) == "3b373529407cb575a6ae4163b708f8917c857aab809ebcd64bd36229704bf975":
            return "general-top"
        return "general"
    return "other"


TARGETS = {
    "home": {b"RADIO": (130, 141), b"MEDIA": (309, 141), b"PHONE": (488, 141),
             b"APPS": (668, 141), b"SETTINGS": (130, 322), b"MAINTENANCE": (309, 322)},
    "general-top": {b"CLOCK": (315, 153), b"DRIVER_PROFILES": (315, 222), b"DISPLAY": (315, 291),
                     b"WIFI": (315, 360), b"REMINDER": (315, 429),
                     b"SOUND_TAB": (400, 86), b"PHONE_TAB": (605, 86)},
    "close": {b"BACK": (723, 65)},
    "maintenance": {b"BACK": (723, 65), b"ENGINE_OIL": (367, 119), b"TIRES": (693, 119),
                     b"OIL_FILTER": (367, 267), b"SCHEDULE": (693, 267), b"RESET": (400, 420)},
    "display": {b"BACK": (723, 65), b"BRIGHT_CONTRAST": (400, 270)},
    "clock": {b"BACK": (723, 65), b"TIME_SETTING": (400, 131)},
    "phone-wait": {b"ADD_DEVICE": (176, 454), b"KEYPAD": (605, 454)},
    "apps": {b"BACK": (723, 65), b"TRAVEL_LINK": (130, 175), b"CARPLAY": (311, 175),
             b"ANDROID_AUTO": (489, 175)},
    "sound": {b"GENERAL_TAB": (193, 86), b"PHONE_TAB": (605, 86)},
    # Tab positions are for the unscrolled strip (Vehicle Signal, Camera Setting, Audio Check);
    # TAB_RIGHT shifts it to Audio Check, Microphone, Connection.
    "factory": {b"FACTORY_EXIT": (87, 65), b"VEHICLE_SIGNAL": (202, 134), b"CAMERA_SETTING": (400, 134),
                b"AUDIO_CHECK": (596, 134), b"TAB_LEFT": (70, 134), b"TAB_RIGHT": (730, 134)},
    # Rows for the unscrolled list; Settings and Software Update need LIST_DOWN first.
    "dealer": {b"DEALER_EXIT": (87, 65), b"CONNECTION": (310, 131), b"FUNCTION_CHECK": (310, 200),
               b"SYSTEM_INFO": (370, 269), b"VEHICLE_SIGNAL": (310, 338), b"DIAG_RECORDER": (310, 408),
               b"LIST_UP": (725, 134), b"LIST_DOWN": (725, 403)},
    "dealer-connection": DEALER_SUB, "dealer-panel-switch": DEALER_SUB, "dealer-microphone": DEALER_SUB,
    "dealer-sensors-check": DEALER_SUB, "product-info": DEALER_SUB, "dealer-vehicle-signal": DEALER_SUB,
    "dealer-diag-recorder": DEALER_SUB, "dealer-camera": DEALER_SUB,
    "dealer-function-check": {**DEALER_SUB, b"PANEL_SWITCH": (310, 131), b"TOUCH_SWITCH": (310, 200),
                              b"MICROPHONE": (310, 270), b"NAV_SENSOR": (310, 339)},
    "dealer-touch-switch": {b"SUB_BACK": (87, 32)},
    "dealer-nav-sensor": {**DEALER_SUB, b"SENSORS_CHECK": (310, 131)},
    # Memory Initialization (row 1) is deliberately not cataloged: it erases settings.
    "dealer-settings": {**DEALER_SUB, b"CAMERA_SETTING": (310, 200)},
    "system-info": {b"SI_BACK": (87, 65), b"PRODUCT_INFO": (370, 131), b"VERSION_INFO": (370, 200)},
    "version-info": {b"VI_BACK": (87, 65), b"LIST_UP": (725, 134), b"LIST_DOWN": (725, 403)},
    "wifi": {b"BACK": (723, 65), b"WIFI_POWER": (678, 131), b"AVAILABLE": (400, 270),
             b"WPS": (400, 339), b"REGISTERED": (400, 408)},
    "wifi-available": {b"BACK": (723, 65), b"SUB_BACK": (87, 64), b"NETWORK1": (400, 131), b"ADD": (650, 420)},
    "wifi-wps": {b"BACK": (723, 65), b"SUB_BACK": (87, 64), b"PIN_SETUP": (400, 131), b"PUSH_BUTTON": (400, 200)},
    "time-setting": {b"BACK": (723, 65), b"SUB_BACK": (87, 64), b"MANUAL": (127, 233)},
    "bright-contrast": {b"BACK": (723, 65), b"SUB_BACK": (87, 64), b"DEFAULT": (400, 420)},
    "reminder": {b"BACK": (723, 65), b"REM_MAINT": (678, 131), b"REM_BIRTHDAY": (678, 200),
                 b"REM_ANNIV": (678, 270)},
    "software-update": {b"BACK": (723, 65)},
    "foss": {b"BACK": (723, 65)},
    "audio-settings": {b"BACK": (723, 65)},
    "engine-oil": MAINT_ITEM, "tires": MAINT_ITEM, "oil-filter": MAINT_ITEM, "maint-schedule": MAINT_ITEM,
    "notify-date": {b"BACK": (723, 65), b"SUB_BACK": (87, 64), b"SET": (400, 420)},
    "notify-distance": {b"BACK": (723, 65), b"SUB_BACK": (87, 64), b"SET": (544, 420)},
}


class Navigation:
    def __init__(self, control: Path, *, virtual_controller=False):
        self.virtual_controller = virtual_controller is True
        self.stock_usb = False
        self.directory = control / "navigation"
        self.directory.mkdir(mode=0o700)
        self.inbox = self.directory / "tap"
        self.panel = control / "panel"
        self.claimed = False
        self.previous = None
        self.pending = None
        self.publish("waiting")

    def publish(self, view):
        if view == self.previous:
            return
        try:
            path = self.directory / "state.tmp"
            path.write_text(view + "\n", encoding="ascii")
            os.replace(path, self.directory / "state")
            self.previous = view
        except PermissionError:
            # Windows may have the file open. The next frame refreshes it.
            pass

    def prepare(self):
        # Read requests *before* the next screendump so a shortcut cannot act
        # on a frame left over from the previous page. Keep the tap in place
        # through USB release so the panel can't start a concurrent gesture.
        self.pending = None
        if self.claimed:
            self.complete()
            if self.claimed:
                return
        if self.inbox.is_symlink() or not self.inbox.is_file():
            return
        try:
            with self.inbox.open("rb") as f:
                self.pending = f.read(16)
            self.claimed = True
        except OSError:
            self.pending = None

    def complete(self):
        if self.claimed:
            try:
                self.inbox.unlink(missing_ok=True)
            except PermissionError:
                return  # retry on the next frame without redispatch
            self.claimed = False

    def panel_idle(self):
        try:
            if (self.panel / "tap").exists():
                return False
            return (self.panel / "state").read_bytes().strip() in (b"ready", b"consumed")
        except OSError:
            return False

    def observe(self, data, home):
        view = identify(data, home)
        if (self.stock_usb and view == "other" and
                hashlib.sha256(data).hexdigest() ==
                "709c0cb7d1223b4c65ee676c2f0355ec58d242bfe18f88f1ad17ef4961b6f2fb"):
            # A14 English scene 806, initialization wording only. The
            # enabled action is Back, never a confirmation or install.
            view = "update-initializing"
        self.publish(view)
        action, self.pending = self.pending, None
        if action is None or (self.claimed and not self.panel_idle()):
            return
        point = TARGETS.get(view, {}).get(action)
        if self.stock_usb and view == "update-initializing" and action == b"UPDATE_BACK":
            point = (87, 65)
        # Stock USB tests can select an inspected dealer list row or scroll.
        # Bind the one-shot request to the exact rendered page. The title and
        # visible row text must still match when QMP takes the next frame.
        if self.stock_usb and view == "dealer" and len(action) == 16:
            target = {b'DN': (725, 403), b'UP': (725, 134),
                      **{f'R{i}'.encode(): (310, 130 + (i-1)*69) for i in range(1, 6)}}
            if action[2:] == hashlib.sha256(data).hexdigest()[:14].encode():
                point = target.get(action[:2])
        if view == "phone-add" and self.virtual_controller and action == b"ADD_DEVICE":
            point = (215, 292)
        if view == "phone-wait" and self.virtual_controller and action == b"CANCEL_ADD":
            point = (400, 420)
        # Stage 2 Tap.ps1: one explicit "TAP:x,y" from the navigation inbox, for screens TARGETS
        # does not catalog yet. The guest has no touch evdev node to inject into instead.
        # Refused where one raw tap could start an update, Memory Initialization or a data reset.
        tap = re.fullmatch(rb"TAP:(\d{1,3}),(\d{1,3})", action)
        if tap and view in TAP_REFUSED:
            (self.directory / "tap-refused").write_text(f"{action.decode()} {view}\n", encoding="ascii")
        elif tap and int(tap.group(1)) < 800 and int(tap.group(2)) < 480:
            point = (int(tap.group(1)), int(tap.group(2)))
        if point:
            self.publish("waiting")
        return point

    def wait(self, seconds):
        until = time.monotonic() + seconds
        while not self.inbox.exists():
            left = until - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(0.05, left))
