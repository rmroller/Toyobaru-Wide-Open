"""UsRadioSvc server with a fixture station list (stations.json).

Offsets and structure layouts are from the guest's libUsRadioSvcsvcontainer.so (Turbo-pinned digest):
member offsets from UsRadioSvcServiceC1Ev, field offsets from the usradiosvc_s::*::encode_* JSON encoders.
0xf80/0x1118/0x10e8/0x578/0x5d8/0x638/0x698 match Turbo offline_audio.py [community-Turbo].
"""
import ctypes as C
import time
from collections import deque

S = "_ZN8nativesc7usradio17UsRadioSvcService"
String = C.c_uint64 * 4
LIST_STATE = {"idle": 1, "creating": 2, "done": 3}


class StringInfo(C.Structure):      # encode_StringInfo: string_data @0, string_size @0x20
    _fields_ = [("text", String), ("size", C.c_uint8)]


class StationListInfo(C.Structure):  # encode_StationListInfo, 0x50 bytes
    _fields_ = [("name", String), ("logo", String), ("frequency", C.c_uint32), ("multicast", C.c_uint8),
                ("genre", C.c_int), ("rds_genre", C.c_int)]


class StationName(C.Structure):      # encode_StationName, 0x68 bytes
    _fields_ = [("number", C.c_uint8), ("index", C.c_uint8), ("name", String), ("name2", String), ("name3", String)]


class Preset(C.Structure):
    _fields_ = [("band", C.c_uint8), ("frequency", C.c_uint32)]


class PresetListInfo(C.Structure):   # encode_PresetListInfo: presets @0x4 step 8, names @0x38 step 0x68
    _fields_ = [("waveband", C.c_uint16), ("state", C.c_uint8), ("bank", C.c_uint8),
                ("presets", Preset * 6), ("names", StationName * 6)]


class StationStatus(C.Structure):    # encode_StationListStatus: state @0, percent @4
    _fields_ = [("state", C.c_int), ("percent", C.c_uint8)]


def log(*parts):
    print(time.strftime("%H:%M:%S"), "radio", *parts, flush=True)


class Radio:
    BANDS = {"FM": (87900, 107900, 200), "AM": (530, 1710, 10)}

    def __init__(self, service, listeners, strings, fixture, core):
        self.service, self.strings, self.fixture = service, strings, fixture
        self.events = deque()
        self.ui_seen = False  # set by stock-UI tune/seek/scan/select requests; a14_mock routes keys by it
        self.current = "FM"
        self.freq = {"FM": fixture["presets"]["fm"][0], "AM": fixture["presets"]["am"][0]}
        self.scan_until = None
        self.replies = {}
        self.reply_id = getattr(core, "_ZN2sc26ServiceFacadeEventListener19ServiceName2ReplyIdEPKc")
        self.reply_id.restype, self.reply_id.argtypes = C.c_int, (C.c_void_p, C.c_char_p)
        for offset, event in ((0x158, "tuneup"), (0x188, "tunedown"), (0x1e8, "seekup"), (0x218, "seekdown"),
                              (0x3f8, "scan"), (0x428, "stopscan")):
            self.listen_reply(listeners, offset, event, "5ReplyEiRKh")
        for offset, event in ((0x638, "fm-list"), (0x668, "fm-list"), (0x578, "am-list"), (0x5a8, "am-list"),
                              (0x698, "fm-cancel"), (0x5d8, "am-cancel"), (0x6f8, "fm-data"), (0x608, "am-data"),
                              (0x248, "stopseek"), (0x278, "stopseek")):
            listeners.listen(service, offset, lambda source, e=event: self.events.append((e, None)))
        get_freq = self.getter("20_FMStationListSelect12GetfrequencyERj")
        def select(source):
            self.ui_seen = True
            self.events.append(("select", get_freq(0xb18, C.c_uint32)))
        listeners.listen(service, 0xb18, select)
        self.publish_all()

    def getter(self, symbol):
        f = getattr(self.service.lib, S + symbol)
        f.restype, f.argtypes = C.c_bool, (C.c_void_p, C.c_void_p)

        def read(offset, kind):
            value = kind()
            return value.value if f(C.byref(self.service.storage, offset), C.byref(value)) else None
        return read

    def listen_reply(self, listeners, offset, event, reply_symbol):
        # The HMI waits for a reply on these methods; reply 0 (accepted) on the main thread.
        def receive(source):
            self.ui_seen = True
            self.events.append((event, self.reply_id(C.byref(self.service.storage, offset), source)))
        listeners.listen(self.service, offset, receive)
        f = getattr(self.service.lib, S + {0x158: "7_TuneUp", 0x188: "9_TuneDown", 0x1e8: "7_SeekUp",
                                          0x218: "9_SeekDown", 0x3f8: "5_Scan", 0x428: "9_StopScan"}[offset] + reply_symbol)
        f.restype, f.argtypes = C.c_bool, (C.c_void_p, C.c_int, C.c_void_p)
        self.replies[event] = (offset, f)

    def op(self, offset, symbol, *values):
        ok = self.service.operation(offset, symbol, *values)
        if not ok:
            log("publish FAILED", symbol)
        return ok

    def stations(self, band):
        return self.fixture[band.lower()]

    def station(self, band, freq):
        for entry in self.stations(band):
            if entry["freq"] == freq:
                return entry

    def text(self, offset, symbol, value):
        info = StringInfo()
        done = self.strings.fill([(info.text, value)])
        info.size = len(value.encode("utf-8"))
        try:
            return self.op(offset, symbol + "clERKNS0_11_StringInfoE", info)
        finally:
            self.strings.release(done)

    def publish_frequency(self):
        band, freq = self.current, self.freq[self.current]
        if band == "FM":
            self.op(0xf80, "12_FMFrequencyclERKjRKh", C.c_uint32(freq), C.c_uint8(0))
        else:
            self.op(0xf50, "12_AMFrequencyclERKj", C.c_uint32(freq))
        entry = self.station(band, freq) or {}
        rds = self.fixture["rds"] if band == "FM" and entry else {}
        self.text(0xfe0, "12_StationName", entry.get("call", ""))
        self.text(0x10a0, "15_ProgramService", entry.get("ps", ""))
        self.text(0x1058, "6_Genre", entry.get("genre", ""))
        self.text(0x1010, "10_SongTitle", rds.get("song", ""))
        self.text(0x1028, "7_Artist", rds.get("artist", ""))
        self.text(0x1040, "11_AlbumTitle", rds.get("album", ""))
        log("tuned", band, freq, entry.get("call", "-"))

    def publish_list(self, band):
        entries = self.stations(band)
        items = (StationListInfo * len(entries))()
        fields = []
        for item, entry in zip(items, entries):
            item.frequency = entry["freq"]
            fields += [(item.name, entry["ps"]), (item.logo, "")]
        done = self.strings.fill(fields)
        begin = C.addressof(items)
        vec = (C.c_void_p * 3)(begin, begin + C.sizeof(items), begin + C.sizeof(items))
        try:
            if band == "FM":
                self.op(0x1148, "16_FMFrequencyListclERKSt6vectorINS0_16_StationListInfoESaIS4_EERKhSA_RKNS0_12PTYGenreTypeE",
                        vec, C.c_uint8(len(entries)), C.c_uint8(0), C.c_int(0))
            else:
                self.op(0x1100, "16_AMFrequencyListclERKSt6vectorINS0_16_StationListInfoESaIS4_EERKhSA_",
                        vec, C.c_uint8(len(entries)), C.c_uint8(0))
        finally:
            self.strings.release(done)
        self.status(band, "done")

    def status(self, band, state):
        offset, name = (0x1118, "20_FMStationListStatus") if band == "FM" else (0x10e8, "20_AMStationListStatus")
        self.op(offset, name + "clERKNS0_18_StationListStatusE", StationStatus(LIST_STATE[state], 100))

    def publish_presets(self):
        for band, waveband in (("FM", 1), ("AM", 0)):
            info = PresetListInfo(waveband, 1, 1)
            fields = []
            for n, freq in enumerate(self.fixture["presets"][band.lower()]):
                info.presets[n] = Preset(waveband, freq)
                info.names[n].number, info.names[n].index = 1, n
                entry = self.station(band, freq) or {}
                fields += [(info.names[n].name, entry.get("ps", "")), (info.names[n].name2, ""), (info.names[n].name3, "")]
            done = self.strings.fill(fields)
            try:
                self.op(0xf68, "21_PresetListInfoNotifyclERKNS0_15_PresetListInfoE", info)
            finally:
                self.strings.release(done)

    def publish_all(self):
        self.op(0x1358, "25_AvaliableStationListDataclERKNS0_6StatusE", C.c_int(1))
        for band in ("FM", "AM"):
            self.publish_list(band)
        self.publish_presets()
        self.publish_frequency()

    def band(self, name):
        name = name.decode() if isinstance(name, bytes) else name
        if name != self.current:
            self.current = name
            self.publish_frequency()

    def tune(self, forward):
        first, last, step = self.BANDS[self.current]
        span = last - first + step
        self.freq[self.current] = first + (self.freq[self.current] - first + (step if forward else -step)) % span
        self.publish_frequency()

    def seek(self, forward):
        freqs = sorted(e["freq"] for e in self.stations(self.current))
        now = self.freq[self.current]
        ahead = [f for f in freqs if (f > now if forward else f < now)]
        self.freq[self.current] = (ahead[0] if forward else ahead[-1]) if ahead else (freqs[0] if forward else freqs[-1])
        self.publish_frequency()

    def preset(self, number):
        self.freq[self.current] = self.fixture["presets"][self.current.lower()][number - 1]
        self.publish_frequency()

    def key(self, key):
        actions = {b"TUNEUP": lambda: self.tune(True), b"TUNEDOWN": lambda: self.tune(False),
                   b"SEEKUP": lambda: self.seek(True), b"SEEKDOWN": lambda: self.seek(False),
                   b"NEXT": lambda: self.seek(True), b"PREV": lambda: self.seek(False)}
        actions.update({("PRESET%d" % n).encode(): (lambda n=n: self.preset(n)) for n in range(1, 7)})
        if key not in actions:
            return False
        actions[key]()
        return True

    def dispatch(self):
        while self.events:
            event, arg = self.events.popleft()
            log("request", event, arg)
            if event in self.replies:
                offset, reply = self.replies[event]
                reply(C.byref(self.service.storage, offset), arg, C.byref(C.c_uint8(0)))
            if event in ("tuneup", "tunedown"):
                self.tune(event == "tuneup")
            elif event in ("seekup", "seekdown"):
                self.seek(event == "seekup")
            elif event == "scan":
                self.scan_until = time.monotonic()
            elif event in ("stopscan", "stopseek"):
                self.scan_until = None
            elif event in ("fm-list", "fm-data"):
                self.publish_list("FM")
            elif event in ("am-list", "am-data"):
                self.publish_list("AM")
            elif event in ("fm-cancel", "am-cancel"):
                self.status(event[:2].upper(), "idle")
            elif event == "select" and arg:
                self.current, self.freq["FM"] = "FM", arg
                self.publish_frequency()
        if self.scan_until is not None and time.monotonic() >= self.scan_until:
            self.seek(True)
            self.scan_until = time.monotonic() + 5  # Scan previews each station for 5 s, like the stock tuner.
