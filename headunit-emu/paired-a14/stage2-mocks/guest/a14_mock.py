"""Opt-in, per-boot Stage 2 mock for the GR86 emulator's stock A14 Linux HMI (guest Python 3.5).

Ported from Toyobaru-Infotainment-Turbo tools/vm-emulation/guest/firmware-hmi.py and offline_audio.py
[community-Turbo]. The guest's libservice_container, DirectorService, UsRadioSvc, SolidMVSvc and AudioAppsvc
SHA-256 equal Turbo's hmi-libraries.sha256 pins, so its ctypes offsets apply unchanged; extra offsets are
derived from <S>ServiceC1Ev disassembly (see .agents/tasks/stage2-apps/evidence.md, Phase 3).
Runs from /tmp/gr86-mock only. Control: one datagram per key to the UNIX socket /tmp/gr86-mock/ctl.
"""
import argparse
import ast
import ctypes as C
import os
import re
import socket
import sys
import time
from collections import deque

BASE = "/tmp/gr86-mock"
PTR = C.c_void_p
DIRECTOR = "_ZN8nativesc10directorsc19DirectorServiceUser"
RADIO = "_ZN8nativesc7usradio17UsRadioSvcService"
MEDIA = "_ZN8nativesc7solidmv17SolidMVSvcService"
AUDIO = "_ZN8nativesc8audioapp18AudioAppsvcService"
PHONE_LAUNCHER = "_ZN8nativesc22TelApplicationLauncher36TelApplicationLauncherServiceService"
CONNECTION = "_ZN8nativesc10connection24ConnectionServiceService"
MODES = {
    b"HOME": b"VIEW_MODE_HOME", b"PHONE": b"VIEW_MODE_HF", b"APPS": b"VIEW_MODE_APPS",
    b"RADIO": b"VIEW_MODE_AUDIO_FM", b"FM": b"VIEW_MODE_AUDIO_FM", b"AM": b"VIEW_MODE_AUDIO_AM",
    b"MEDIA": b"VIEW_MODE_AUDIO_USB", b"USB": b"VIEW_MODE_AUDIO_USB", b"BT": b"VIEW_MODE_AUDIO_BT",
    b"IPOD": b"VIEW_MODE_AUDIO_IPOD", b"AUX": b"VIEW_MODE_AUDIO_EXT", b"SETTINGS": b"VIEW_MODE_SETTING",
    b"DEALER": b"VIEW_MODE_SERVICE_DIAG", b"FACTORY": b"VIEW_MODE_FACTORY_DIAG",
    b"SOUND": b"VIEW_MODE_AUDIO_COMMONSETTING",
}
MODE_KEY = re.compile(br"^MODE:(VIEW_MODE_[A-Z0-9_]{1,40})$")


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def function(library, symbol, result, *args):
    f = getattr(library, symbol)
    f.restype, f.argtypes = result, args
    return f


class Vector(C.Structure):
    _fields_ = [("begin", C.c_void_p), ("end", C.c_void_p), ("capacity", C.c_void_p)]


def vector(data):
    begin = C.addressof(data)
    end = begin + C.sizeof(data)
    return Vector(begin, end, end)


class Service:
    def __init__(self, core, library, name, client=None, storage_bytes=2048):
        self.lib = C.CDLL(library, mode=C.RTLD_GLOBAL)
        self.name = name
        self.storage = (C.c_uint64 * (storage_bytes // 8))()
        function(self.lib, name + "C1Ev", None, PTR)(self.storage)
        if client is None:
            ok = function(self.lib, name + "10InitializeEv", C.c_bool, PTR)(self.storage)
        else:
            ok = function(self.lib, name + "10InitializeEPKc", C.c_bool, PTR, C.c_char_p)(self.storage, client)
        if not ok or not function(core, "_ZN2sc13ServiceFacade5StartEv", C.c_bool, PTR)(self.storage):
            raise RuntimeError("Could not register " + library)
        log("REGISTERED", library)

    def operation(self, offset, symbol, *values):
        call = function(self.lib, self.name + symbol, C.c_bool, PTR, *([PTR] * len(values)))
        return call(C.byref(self.storage, offset), *(C.byref(value) for value in values))


class Listeners:
    callback_type = C.CFUNCTYPE(None, C.c_char_p)

    def __init__(self):
        self.listeners = []
        adapter = C.CDLL(BASE + "/service-listener.so")
        self.attach = function(adapter, "attach_service_listener", PTR, PTR, self.callback_type)

    def listen(self, service, offset, receive):
        callback = self.callback_type(receive)
        listener = self.attach(PTR.from_buffer(service.storage, offset + 16), callback)
        if not listener:
            raise RuntimeError("Cannot subscribe to operation in " + service.name)
        self.listeners.append((listener, callback))


class Strings:
    """libstdc++ (C++11 ABI) std::string fields built by hand around each publish.

    This guest's libstdc++.so.6 does not export basic_string's C1Ev constructor that Turbo's port calls,
    so the 32-byte layout {char *data; size_t size; char local[16] | size_t capacity} is written directly,
    with heap storage from the library's own operator new/delete.
    """
    def __init__(self, std):
        self.new = function(std, "_Znwm", PTR, C.c_size_t)
        self.free = function(std, "_ZdlPv", None, PTR)

    def fill(self, fields):
        done = []
        for field, text in fields:
            raw = text.encode("utf-8", "replace")
            words = (C.c_uint64 * 4).from_address(C.addressof(field))
            local = C.addressof(words) + 16
            data = local if len(raw) < 16 else self.new(len(raw) + 1)
            C.memmove(data, raw + b"\0", len(raw) + 1)
            words[0], words[1] = data, len(raw)
            if data != local:
                words[2] = len(raw)
            done.append(words)
        return done

    def release(self, done):
        for words in done:
            if words[0] != C.addressof(words) + 16:
                self.free(words[0])


def request_mode(director, std, mode, option=b""):
    # _ModeRequestInfo is four libstdc++ strings: mode, "ModeOn", option, "" [community-Turbo].
    info = (C.c_uint64 * 16)()
    strings = Strings(std)
    done = strings.fill([((C.c_uint64 * 4).from_buffer(info, i * 32), t.decode())
                         for i, t in enumerate((mode, b"ModeOn", option, b""))])
    try:
        return director.operation(0xc8, "12_RequestModeclERKSt6vectorINS_15directorservice16_ModeRequestInfoESaIS5_EE",
                                  vector(info))
    finally:
        strings.release(done)


class AudioButton(C.Structure):
    _fields_ = [("button_id", C.c_int), ("touch_type", C.c_int)]


class TileMenu:
    """AudioAppsvc server: the Home Radio/Media tiles arrive as _SetSWButtonTouchInfo (0x158) [community-Turbo]."""
    def __init__(self, service, listeners, modes):
        get = function(service.lib, AUDIO + "21_SetSWButtonTouchInfo13GetbuttonInfoERNS0_18_SWButtonTouchInfoE",
                       C.c_bool, PTR, PTR)
        operation = C.byref(service.storage, 0x158)

        def receive(source):
            button = AudioButton()
            if get(operation, C.byref(button)) and button.touch_type == 1:
                mode = {2: b"VIEW_MODE_AUDIO_FM", 3: b"VIEW_MODE_AUDIO_USB"}.get(button.button_id)
                log("TILE", button.button_id, mode)
                if mode:
                    modes.append(mode)

        listeners.listen(service, 0x158, receive)


def load_json(name):
    # The guest's Python has no json module; the fixtures are JSON without true/false/null.
    with open(os.path.join(BASE, name)) as f:
        return ast.literal_eval(f.read())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--features", default="director")
    features = set(parser.parse_args().features.split(",")) | {"director"}
    core = C.CDLL("libservice_container.so", mode=C.RTLD_GLOBAL)
    std = C.CDLL("libstdc++.so.6")
    listeners = Listeners()
    modes = deque()
    director = Service(core, "libDirectorServicesvcontainer.so", DIRECTOR, b"GR86Stage2")
    radio = media = phone = wifi = None
    if "radio" in features:
        from mock_radio import Radio
        radio = Radio(Service(core, "libUsRadioSvcsvcontainer.so", RADIO, storage_bytes=8192),
                      listeners, Strings(std), load_json("stations.json"), core)
    if "media" in features:
        from mock_media import Media
        media = Media(Service(core, "libSolidMVSvcsvcontainer.so", MEDIA, storage_bytes=4096),
                      listeners, Strings(std), load_json("media.json"))
    if "audioapp" in features:
        TileMenu(Service(core, "libAudioAppsvcsvcontainer.so", AUDIO), listeners, modes)
    if "phone" in features:
        from mock_phone import Phone
        phone = Phone(Service(core, "libTelApplicationLauncherServicesvcontainer.so", PHONE_LAUNCHER),
                      listeners, modes)
    if "wifi" in features:
        from mock_wifi import Wifi
        wifi = Wifi(Service(core, "libConnectionServicesvcontainer.so", CONNECTION, storage_bytes=8192), listeners, core,
                    Strings(std), load_json("wifi.json"))
    path = BASE + "/ctl"
    if os.path.exists(path):
        os.unlink(path)
    ctl = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    ctl.bind(path)
    os.chmod(path, 0o600)
    ctl.settimeout(0.2)
    log("READY features=" + ",".join(sorted(features)))
    source = b"VIEW_MODE_AUDIO_FM"
    while True:
        try:
            key = ctl.recv(64).strip()
            log("KEY", key.decode("ascii", "replace"))
            match = MODE_KEY.match(key)
            if key == b"QUIT":
                break
            if key in MODES or match:
                modes.append(MODES.get(key) or match.group(1))
            elif phone and phone.key(key):
                pass
            elif wifi and wifi.key(key):
                pass
            elif radio and source in (b"VIEW_MODE_AUDIO_FM", b"VIEW_MODE_AUDIO_AM") and radio.key(key):
                pass
            elif media and media.key(key):
                pass
        except socket.timeout:
            pass
        while modes:
            mode = modes.popleft()
            option = b"VIEW_INTENT_TUNE_SCROLL_KNOB_SETTING" if mode == MODES[b"SOUND"] else b""
            ok = request_mode(director, std, mode, option)
            log("MODE", mode.decode(), "ok" if ok else "FAILED")
            if ok and mode.startswith(b"VIEW_MODE_AUDIO_") and mode != MODES[b"SOUND"]:
                source = mode
                if radio:
                    radio.band(b"AM" if mode == b"VIEW_MODE_AUDIO_AM" else b"FM")
        # A source picked in the stock UI (USB tab, station list) moves key routing with it.
        picked = source
        if media and media.ui_seen:
            media.ui_seen, picked = False, b"VIEW_MODE_AUDIO_USB"
        if radio and radio.ui_seen:
            radio.ui_seen = False
            picked = b"VIEW_MODE_AUDIO_AM" if radio.current == "AM" else b"VIEW_MODE_AUDIO_FM"
        if picked != source:
            source = picked
            log("SOURCE", source.decode(), "from stock UI")
        if radio:
            radio.dispatch()
        if media:
            media.dispatch()
        if wifi:
            wifi.dispatch()
    log("STOPPED")


if __name__ == "__main__":
    sys.path.insert(0, BASE)
    main()
