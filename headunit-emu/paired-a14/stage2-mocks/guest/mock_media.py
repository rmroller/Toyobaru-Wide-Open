"""SolidMVSvc server (USB audio) with fixture track metadata (media.json).

Port of Turbo offline_audio.UsbMedia [community-Turbo]; same offsets (re-derived from SolidMVSvcServiceC1Ev and
solidmvsvc_s::NotifyAudioFileInfoProperty::encode_FileInfo on this guest). Playback is a timer: the emulator
has no audio sink, so PlayTime advances without aplay. The WAVs on the tmpfs are what Browse/Folders show.
"""
import ctypes as C
import os
import random
import time
from collections import deque

String = C.c_uint64 * 4
ROOT = "/media/usb-gr86mock"
SONGS = 5
PLAYING, PAUSED = 2, 3


class Device(C.Structure):
    _fields_ = [("status", C.c_int), ("device_id", String), ("name", String)]


class Selection(C.Structure):
    _fields_ = [("playmode", C.c_int), ("path", C.c_void_p * 3)]


class Category(C.Structure):
    _fields_ = [("kind", C.c_int), ("index", C.c_int), ("name", String), ("count", C.c_uint32)]


class ListItem(C.Structure):
    _fields_ = [("index", C.c_uint32), ("name", String)]


class ListRequest(C.Structure):
    _fields_ = [("conditions", C.c_void_p * 3), ("kind", C.c_int), ("start", C.c_uint32),
                ("count", C.c_uint32), ("list_type", C.c_int)]


class FileInfo(C.Structure):
    _fields_ = [(name + "_valid", C.c_bool) for name in ("folder", "file", "track", "artist", "album")]
    _fields_ += [(name, String) for name in ("folder", "file", "track", "artist", "album")]
    _fields_ += [(name, C.c_uint32) for name in ("kind", "number", "title", "chapter")]
    _fields_ += [("root", C.c_bool), ("total", C.c_uint32), ("folder_number", C.c_uint32)]


class PlayTime(C.Structure):
    _fields_ = [("valid", C.c_bool), ("hours", C.c_uint16), ("minutes", C.c_uint8), ("seconds", C.c_uint8),
                ("total_hours", C.c_uint16), ("total_minutes", C.c_uint8), ("total_seconds", C.c_uint8)]


def log(*parts):
    print(time.strftime("%H:%M:%S"), "media", *parts, flush=True)


def items_vector(items):
    begin = C.addressof(items)
    return (C.c_void_p * 3)(begin, begin + C.sizeof(items), begin + C.sizeof(items))


def file_name(track):
    return "%02d %s.wav" % (track["track"], track["title"])


class Media:
    def __init__(self, service, listeners, strings, fixture):
        self.service, self.strings = service, strings
        self.tracks = [t for t in fixture["tracks"] if os.path.isfile(os.path.join(ROOT, t["album"], file_name(t)))]
        self.events = deque()
        self.ui_seen = False  # set by stock-UI transport/browse requests; a14_mock routes keys by it
        self.index, self.elapsed, self.started, self.last_time = 0, 0.0, None, None
        self.repeat = self.shuffle = 0
        self.order = list(range(len(self.tracks)))
        for offset, action in ((0x2d8, "play"), (0x308, "pause"), (0x398, "next"), (0x3c8, "previous")):
            listeners.listen(service, offset, lambda source, key=action: self.ui_request(key, ()))
        self.listen_request(listeners, 0x518, "16_RequestListData7GetinfoERNS0_16_ListRequestInfoE", "browse")
        self.listen_request(listeners, 0x548, "11_DirectPlay15Getrequest_infoERNS0_20_SelectionConditionsE", "select")
        for offset, operation, mode in ((0x4b8, "14_SetRepeatMode", "Repeat"), (0x4e8, "14_SetRandomMode", "Random")):
            self.listen_setting(listeners, offset, operation + "7GetmodeERNS0_10" + mode + "ModeE", mode)
        self.connect()

    def call(self, offset, symbol, *values):
        if not self.service.operation(offset, symbol, *values):
            log("publish FAILED", symbol[:40])

    def listen_setting(self, listeners, offset, symbol, name):
        get = getattr(self.service.lib, self.service.name + symbol)
        get.restype, get.argtypes = C.c_bool, (C.c_void_p, C.c_void_p)
        operation = C.byref(self.service.storage, offset)

        def receive(source):
            mode = C.c_int()
            if get(operation, C.byref(mode)):
                self.events.append((name, (mode.value,)))
        listeners.listen(self.service, offset, receive)

    def listen_request(self, listeners, offset, symbol, action):
        get = getattr(self.service.lib, self.service.name + symbol)
        get.restype, get.argtypes = C.c_bool, (C.c_void_p, C.c_void_p)
        operation = C.byref(self.service.storage, offset)

        def receive(source):
            record = ListRequest()
            try:
                if not get(operation, C.byref(record)):
                    return
                if action == "browse":
                    self.ui_request(action, (record.kind, record.start, record.count, record.list_type))
                else:
                    begin, end, _ = record.conditions
                    if begin and end and end - begin >= 8:
                        kind, index = (C.c_int32 * 2).from_address(end - 8)
                        self.ui_request(action, (kind, index))
            finally:
                self.strings.free(record.conditions[0])  # Getinfo copies its vector into caller storage.
        listeners.listen(self.service, offset, receive)

    def ui_request(self, action, args):
        self.ui_seen = True
        self.events.append((action, args))

    def text(self, fields):
        return self.strings.fill(fields)

    def connect(self):
        device = Device(2 if self.tracks else 1)
        done = self.text([(device.device_id, "/dev/sda1"), (device.name, "GR86 USB")])
        try:
            self.call(0x6c8, "24_NotifyDeviceConnectInfoclERKNS0_18_DeviceConnectInfoE", device)
        finally:
            self.strings.release(done)
        self.call(0x8d8, "20_NotifyLoadingStatusclERKi", C.c_int(1))
        self.call(0x8a8, "19_NotifyDeviceStatusclERKi", C.c_int(1 if self.tracks else 3))
        if self.tracks:
            self.publish_settings()
            self.publish_track()
            self.state(PAUSED)
        self.call(0x8d8, "20_NotifyLoadingStatusclERKi", C.c_int(3))
        log("connected tracks=%d" % len(self.tracks))

    def publish_settings(self):
        self.call(0x7b8, "17_NotifyRepeatModeclERKNS0_10RepeatModeE", C.c_int(self.repeat))
        self.call(0x7d0, "17_NotifyRandomModeclERKNS0_10RandomModeE", C.c_int(self.shuffle))

    def set_order(self):
        # Turbo order: the current track first, the rest shuffled when Random is on.
        self.order = [i for i in range(len(self.tracks)) if i != self.index]
        if self.shuffle:
            random.shuffle(self.order)
        self.order.insert(0, self.index)

    def step(self, delta):
        return self.order[(self.order.index(self.index) + delta) % len(self.order)]

    def state(self, value):
        self.call(0x7a0, "21_NotifyAudioPlayStateclERKNS0_9PlayStateE", C.c_int(value))

    def selection_fields(self, current, requester):
        track = self.tracks[self.index]
        current.count = len(self.tracks)
        return self.text([(current.name, track["title"]), (requester, "AUDIOHMI")])

    def publish_track(self):
        track = self.tracks[self.index]
        info = FileInfo()
        info.folder_valid = info.file_valid = info.track_valid = info.artist_valid = info.album_valid = True
        info.number, info.total, info.folder_number = track["track"], len(self.tracks), 1
        done = self.text([(info.folder, track["album"]), (info.file, file_name(track)), (info.track, track["title"]),
                          (info.artist, track["artist"]), (info.album, track["album"])])
        try:
            self.call(0x788, "20_NotifyAudioFileInfoclERKNS0_9_FileInfoE", info)
        finally:
            self.strings.release(done)
        current, requester = Category(SONGS, self.index + 1), String()
        done = self.selection_fields(current, requester)
        try:
            self.call(0x6f8, "23_NotifyPlayingSelectionclERKNS0_11_SelectionsERKNSt7__cxx1112"
                      "basic_stringIcSt11char_traitsIcESaIcEEERKNS0_6ScreenE",
                      Selection(SONGS, items_vector(current)), requester, C.c_int(0))
        finally:
            self.strings.release(done)
        self.last_time = None
        self.publish_time(self.elapsed)
        log("track", self.index + 1, track["title"], "-", track["artist"])

    def publish_time(self, elapsed):
        total = self.tracks[self.index]["duration"]
        seconds = min(int(elapsed), total)
        if seconds == self.last_time:
            return
        self.last_time = seconds
        self.call(0x770, "24_NotifyAudioPlayTimeInfoclERKNS0_13_PlayTimeInfoE",
                  PlayTime(True, seconds // 3600, seconds // 60 % 60, seconds % 60,
                           total // 3600, total // 60 % 60, total % 60))

    def browse(self, kind, start, count, list_type):
        chosen = self.tracks[start - 1:start - 1 + count] if kind == SONGS and start > 0 else []
        items = (ListItem * len(chosen))()
        for n, item in enumerate(items, start):
            item.index = n
        current, requester = Category(SONGS, self.index + 1), String()
        done = self.text([(item.name, t["title"]) for item, t in zip(items, chosen)])
        done += self.selection_fields(current, requester)
        try:
            self.call(0x830, "24_NotifyListDataExpansionclERKNS0_12ResponseCodeERKNS0_11_SelectionsE"
                      "RKNS0_9_ListDataERKNS0_8ListTypeERKjRKNSt7__cxx1112basic_stringIcSt11"
                      "char_traitsIcESaIcEEE", C.c_int(0 if chosen else 4), Selection(SONGS, items_vector(current)),
                      Selection(kind, items_vector(items)), C.c_int(list_type),
                      C.c_uint32(len(self.tracks) if kind == SONGS else 0), requester)
        finally:
            self.strings.release(done)

    def select(self, kind, index, now):
        valid = kind == SONGS and 0 < index <= len(self.tracks)
        if valid:
            self.change(index - 1, now, True)
        requester = String()
        done = self.text([(requester, "AUDIOHMI")])
        try:
            self.call(0x848, "23_NotifyDirectPlayResultclERKNS0_12ResponseCodeERKNSt7__cxx1112"
                      "basic_stringIcSt11char_traitsIcESaIcEEE", C.c_int(0 if valid else 4), requester)
        finally:
            self.strings.release(done)

    def position(self, now):
        return self.elapsed + (now - self.started if self.started is not None else 0)

    def play(self, now):
        if self.started is None:
            self.started = now
            self.state(PLAYING)

    def pause(self, now):
        if self.started is not None:
            self.elapsed, self.started = self.position(now), None
            self.state(PAUSED)

    def change(self, index, now, play):
        self.index, self.elapsed = index % len(self.tracks), 0.0
        self.started = now if play else None
        self.publish_track()
        self.state(PLAYING if play else PAUSED)

    def key(self, key):
        action = {b"PLAY": "play", b"PAUSE": "pause", b"NEXT": "next", b"PREV": "previous",
                  b"SEEKUP": "next", b"SEEKDOWN": "previous"}.get(key)
        if action:
            self.events.append((action, ()))
        return bool(action)

    def dispatch(self):
        now = time.monotonic()
        while self.events:
            action, args = self.events.popleft()
            log("request", action, args)
            if not self.tracks:
                continue
            if action == "browse":
                self.browse(*args)
            elif action == "select":
                self.select(args[0], args[1], now)
            elif action == "play":
                self.play(now)
            elif action == "pause":
                self.pause(now)
            elif action in ("next", "previous"):
                self.change(self.step(1 if action == "next" else -1), now, self.started is not None)
            elif action == "Repeat" and args[0] in (0, 1, 2):
                self.repeat = args[0]
                self.publish_settings()
            elif action == "Random" and args[0] in (0, 1):
                self.shuffle = args[0]
                self.set_order()
                self.publish_settings()
        if self.tracks and self.started is not None:
            if self.position(now) >= self.tracks[self.index]["duration"]:
                self.change(self.index if self.repeat == 1 else self.step(1), now, True)
            self.publish_time(self.position(now))
