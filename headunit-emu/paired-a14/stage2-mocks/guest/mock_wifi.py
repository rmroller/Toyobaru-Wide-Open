"""ConnectionService Wi-Fi client stand-in for Settings > Wi-Fi, ported from Turbo offline_settings.py
WifiClientSettings [community-Turbo]; libConnectionService digest equals Turbo's pin. The stock server is proc_tel
(tel.service), stopped by Start-Stage2Mocks.ps1. State is per-boot (memory only), unlike Turbo's /data store.
AP list/detail layouts come from connectionservice_s encode_WiFiAPList_t / encode_WiFiAPInformation_Notification_t
on this guest (work/bins/gr86-abi3): list element 0x50 bytes, detail 0x78 bytes.
"""
import ctypes as C
import time
from collections import deque

DEVICE_ID = 0x11000001  # the Settings client radio, distinct from the CarPlay AP [community-Turbo]
STR = C.c_uint64 * 4  # libstdc++ std::string


def log(*parts):
    print(time.strftime("%H:%M:%S"), "wifi", *parts, flush=True)


def function(library, symbol, result, *args):
    f = getattr(library, symbol)
    f.restype, f.argtypes = result, args
    return f


class Vec(C.Structure):
    _fields_ = [("begin", C.c_void_p), ("end", C.c_void_p), ("capacity", C.c_void_p)]


class APEntry(C.Structure):  # _WiFiAPList_t
    _fields_ = [("list_id", C.c_uint32), ("device", C.c_uint32), ("ssid", STR), ("mac", Vec),
                ("security", C.c_int), ("signal", C.c_int8), ("channel", C.c_uint8), ("pad", C.c_uint16),
                ("relationship", C.c_int), ("pad2", C.c_uint32)]


class APList(C.Structure):  # _WiFiAPList_Notification_t
    _fields_ = [("device", C.c_uint32), ("order", C.c_int), ("count", C.c_int), ("pad", C.c_uint32), ("array", Vec)]


class APInfo(C.Structure):  # _WiFiAPInformation_Notification_t
    _fields_ = [("device", C.c_uint32), ("pad", C.c_uint32), ("ssid", STR), ("mac", Vec), ("security", C.c_int),
                ("authentication", C.c_int), ("encryption", C.c_int), ("pad2", C.c_uint32), ("key", STR),
                ("signal", C.c_int8), ("channel", C.c_uint8), ("pad3", C.c_uint16), ("relationship", C.c_int)]


def span(array):
    begin = C.addressof(array)
    return Vec(begin, begin + C.sizeof(array), begin + C.sizeof(array))


class Wifi:
    def __init__(self, service, listeners, core, strings, fixture, power=1):
        self.service = service
        self.strings = strings
        self.networks = fixture["networks"]
        self.macs = [(C.c_uint8 * 6)(*(int(b, 16) for b in n["mac"].split(":"))) for n in self.networks]
        self.events = deque()
        self.order = 0
        self.power = power
        reply_id = function(core, "_ZN2sc26ServiceFacadeEventListener19ServiceName2ReplyIdEPKc",
                            C.c_int, C.c_void_p, C.c_char_p)
        self.replies = {}
        params = {"set": ["8GetPowerERNS_17connectionservice11WiFiPower_tE"],
                  "count": ["15GetSortingOrderERNS_17connectionservice24WiFiAPListSortingOrder_tE"],
                  "list": ["15GetSortingOrderERNS_17connectionservice24WiFiAPListSortingOrder_tE",
                           "14GetStartListIDERj", "12GetEndListIDERj"],
                  "saved": ["15GetSortingOrderERNS_17connectionservice33PreferredWiFiAPListSortingOrder_tE"]}
        for action, offset, name, result in (
                ("set", 0xed8, "25_LocalWiFiDevicePower_Set", None),
                ("power", 0xea8, "30_LocalWiFiDevicePower_Instruct", None),
                ("scan", 0x9e0, "25_SearchWiFiAP_SubmitOrder", "27_SearchWiFiAP_SubmitOrder_t"),
                ("count", 0xa70, "25_NumberOfWiFiAPList_Query", "34_NumberOfWiFiAPList_Notification_t"),
                ("list", 0xaa0, "17_WiFiAPList_Query", "26_WiFiAPList_Notification_t"),
                ("info", 0xad0, "24_WiFiAPInformation_Query", "33_WiFiAPInformation_Notification_t"),
                ("saved", 0xb00, "34_NumberOfPreferredWiFiAPList_Query", "43_NumberOfPreferredWiFiAPList_Notification_t")):
            op = C.byref(service.storage, offset)
            get_device = function(service.lib, service.name + name + "11GetDeviceIDERj", C.c_bool, C.c_void_p, C.c_void_p)
            getters = [function(service.lib, service.name + name + p, C.c_bool, C.c_void_p, C.c_void_p)
                       for p in params.get(action, [])]
            if result:
                reply = function(service.lib, service.name + name + "5ReplyEiRKNS_17connectionservice" + result + "E",
                                 C.c_bool, C.c_void_p, C.c_int, C.c_void_p)
                self.replies[action] = (op, reply)

            def receive(source, action=action, op=op, get_device=get_device, getters=getters):
                device, values = C.c_uint32(), [C.c_uint32() for _ in getters]
                if not get_device(op, C.byref(device)) or not all(g(op, C.byref(v)) for g, v in zip(getters, values)):
                    return
                # The detail query carries the AP's ListID in DeviceID; every other query names the client radio.
                if action == "info" or device.value == DEVICE_ID:
                    ident = reply_id(op, source) if action in self.replies else 0
                    self.events.append((action, ident, device.value, [v.value for v in values]))
            listeners.listen(service, offset, receive)
        self.publish_power()

    def publish_power(self):
        value = (C.c_uint32 * 2)(DEVICE_ID, self.power)
        ok = self.service.operation(0xf08, "34_LocalWiFiDevicePower_NotificationclERKNS_17connectionservice"
                                    "36_LocalWiFiDevicePower_Notification_tE", value)
        log("power", self.power, "ok" if ok else "FAILED")

    def key(self, key):
        if key not in (b"WIFION", b"WIFIOFF"):
            return False
        self.power = int(key == b"WIFION")
        self.publish_power()
        return True

    def reply_list(self, op, reply, ident, order, start, end):
        ids = [i for i in range(1, len(self.networks) + 1) if start <= i <= end] or list(range(1, len(self.networks) + 1))
        entries = (APEntry * len(ids))()
        done = self.strings.fill([(e.ssid, self.networks[i - 1]["ssid"]) for e, i in zip(entries, ids)])
        try:
            for e, i in zip(entries, ids):
                n = self.networks[i - 1]
                e.list_id, e.device, e.mac = i, DEVICE_ID, span(self.macs[i - 1])
                e.security, e.signal, e.channel = n["security"], n["signal"], n["channel"]
            return reply(op, ident, C.byref(APList(DEVICE_ID, order, len(ids), 0, span(entries))))
        finally:
            self.strings.release(done)

    def reply_info(self, op, reply, ident, list_id):
        i = list_id if 1 <= list_id <= len(self.networks) else 1
        n = self.networks[i - 1]
        info = APInfo(device=DEVICE_ID, mac=span(self.macs[i - 1]), security=n["security"],
                      signal=n["signal"], channel=n["channel"])
        done = self.strings.fill([(info.ssid, n["ssid"]), (info.key, "")])
        try:
            return reply(op, ident, C.byref(info))
        finally:
            self.strings.release(done)

    def dispatch(self):
        while self.events:
            action, ident, device, values = self.events.popleft()
            log("request", action, hex(device), values)
            if action in ("power", "set"):
                if action == "set" and values[0] in (0, 1):
                    self.power = values[0]
                self.publish_power()
                continue
            op, reply = self.replies[action]
            if action == "scan":
                self.order = self.order % 0x7fffffff + 1
                if reply(op, ident, C.byref((C.c_uint32 * 2)(DEVICE_ID, self.order))):
                    self.service.operation(0xa58, "20_SearchWiFiAP_ReportclERKNS_17connectionservice22_SearchWiFiAP_Report_tE",
                                           (C.c_int * 3)(self.order, 0, 0))
            elif action == "count":
                reply(op, ident, C.byref((C.c_uint32 * 3)(DEVICE_ID, values[0], len(self.networks))))
            elif action == "list":
                log("list reply", self.reply_list(op, reply, ident, *values))
            elif action == "info":
                log("info reply", self.reply_info(op, reply, ident, device))
            else:
                reply(op, ident, C.byref((C.c_uint32 * 3)(DEVICE_ID, values[0], 0)))
