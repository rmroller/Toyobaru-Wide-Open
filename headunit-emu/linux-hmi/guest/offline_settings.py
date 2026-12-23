"""Local time and Wi-Fi client settings for the simulated head unit."""
import ctypes as C
import os
import time
from collections import deque


DIRECTORY = "/data/gr86-settings"


def read_setting(name, default):
    try:
        with open(os.path.join(DIRECTORY, name)) as saved:
            return int(saved.read(32))
    except (OSError, ValueError):
        return default


def write_setting(name, value):
    path = os.path.join(DIRECTORY, name)
    try:
        os.makedirs(DIRECTORY, mode=0o700, exist_ok=True)
        with open(path + ".new", "w") as saved:
            saved.write(str(value))
        os.replace(path + ".new", path)
    except OSError as error:
        print("Settings retained in memory: " + str(error), flush=True)


class ClockTime(C.Structure):
    _fields_ = [(name, C.c_int16) for name in ("sec", "minute", "hour", "day", "month", "year", "weekday")]


class BenchClock:
    def __init__(self, service, listeners, function):
        self.service = service
        self.events = deque()
        self.adjustment = 1 if read_setting("clock-adjustment", 2) == 1 else 2
        self.offset = read_setting("clock-offset", 0)
        if abs(self.offset) > 100 * 366 * 86400:
            self.offset = 0
        self.last_minute = None
        def listen(offset, symbol, value_type, action):
            read = function(service.lib, service.name + symbol, C.c_bool, C.c_void_p, C.c_void_p)
            def receive(source):
                value = value_type()
                if read(C.byref(service.storage, offset), C.byref(value)):
                    self.events.append((action, value))
            listeners.listen(service, offset, receive)
        listen(0x428, "19_SetClockAdjustment7GettypeERNS0_10AdjustmentE", C.c_int, "adjustment")
        listen(0x338, "13_SetLocalTime5GettmERNS0_8_ClkTimeE", ClockTime, "time")
        if not service.operation(0x128, "10_ClockModeclERKNS0_4ModeE", C.c_int(0)):
            raise RuntimeError("Clock mode publication failed")
        self.publish_adjustment()
        self.dispatch()

    def publish_adjustment(self):
        ok = self.service.operation(0xe0, "13_ClkTzofsInfoclERKNS0_10TimeZoneIDERKsRKNS0_10SummerTimeERKtRKiRKNS0_10AdjustmentERKNS0_10TimeStatusE",
                                    C.c_int(0), C.c_int16(0), C.c_int(0), C.c_uint16(0),
                                    C.c_int(0), C.c_int(self.adjustment), C.c_int(0))
        if not ok:
            raise RuntimeError("Clock adjustment publication failed")

    def dispatch(self):
        now = time.time()
        while self.events:
            action, value = self.events.popleft()
            if action == "adjustment" and value.value in (1, 2):
                self.adjustment = value.value
                write_setting("clock-adjustment", self.adjustment)
                self.publish_adjustment()
                self.last_minute = None
            elif action == "time" and self.adjustment == 1 and 2000 <= value.year <= 2099:
                fields = (value.year, value.month, value.day, value.hour, value.minute, value.sec)
                try:
                    stamp = time.mktime(fields + (0, 0, -1))
                    if time.localtime(stamp)[:6] != fields:
                        continue
                except (OverflowError, ValueError):
                    continue
                self.offset = round(stamp - now)
                write_setting("clock-offset", self.offset)
                self.last_minute = None
        stamp = now + (self.offset if self.adjustment == 1 else 0)
        minute = int(stamp // 60)
        if minute != self.last_minute:
            t = time.localtime(stamp)
            value = ClockTime(t.tm_sec, t.tm_min, t.tm_hour, t.tm_mday, t.tm_mon, t.tm_year, (t.tm_wday + 1) % 7)
            if not self.service.operation(0x158, "10_LocalTimeclERKNS0_8_ClkTimeE", value):
                raise RuntimeError("Clock time publication failed")
            self.last_minute = minute


class WifiClientSettings:
    # The Settings client radio is distinct from the CarPlay AP.
    device_id = 0x11000001

    def __init__(self, service, listeners, function, core):
        self.service = service
        self.events = deque()
        self.order = 0
        self.power = int(read_setting("wifi-client", 0) == 1)
        reply_id = function(core, "_ZN2sc26ServiceFacadeEventListener19ServiceName2ReplyIdEPKc",
                            C.c_int, C.c_void_p, C.c_char_p)
        self.replies = {}
        for action, offset, name, result in (
                ("set", 0xed8, "25_LocalWiFiDevicePower_Set", None),
                ("power", 0xea8, "30_LocalWiFiDevicePower_Instruct", None),
                ("scan", 0x9e0, "25_SearchWiFiAP_SubmitOrder", "27_SearchWiFiAP_SubmitOrder_t"),
                ("count", 0xa70, "25_NumberOfWiFiAPList_Query", "34_NumberOfWiFiAPList_Notification_t"),
                ("saved", 0xb00, "34_NumberOfPreferredWiFiAPList_Query", "43_NumberOfPreferredWiFiAPList_Notification_t")):
            op = C.byref(service.storage, offset)
            get_device = function(service.lib, service.name + name + "11GetDeviceIDERj", C.c_bool, C.c_void_p, C.c_void_p)
            param = {"set": "8GetPowerERNS_17connectionservice11WiFiPower_tE",
                     "count": "15GetSortingOrderERNS_17connectionservice24WiFiAPListSortingOrder_tE",
                     "saved": "15GetSortingOrderERNS_17connectionservice33PreferredWiFiAPListSortingOrder_tE"}.get(action)
            getter = function(service.lib, service.name + name + param, C.c_bool, C.c_void_p, C.c_void_p) if param else None
            if result:
                reply = function(service.lib, service.name + name + "5ReplyEiRKNS_17connectionservice" + result + "E",
                                 C.c_bool, C.c_void_p, C.c_int, C.c_void_p)
                self.replies[action] = (op, reply)
            def receive(source, action=action, op=op, get_device=get_device, getter=getter):
                device, value = C.c_uint32(), C.c_int()
                if get_device(op, C.byref(device)) and device.value == self.device_id and (not getter or getter(op, C.byref(value))):
                    ident = reply_id(op, source) if action in self.replies else 0
                    self.events.append((action, ident, value.value))
            listeners.listen(service, offset, receive)
        self.publish_power()

    def publish_power(self):
        value = (C.c_uint32 * 2)(self.device_id, self.power)
        if not self.service.operation(0xf08, "34_LocalWiFiDevicePower_NotificationclERKNS_17connectionservice36_LocalWiFiDevicePower_Notification_tE", value):
            raise RuntimeError("Wi-Fi client power publication failed")

    def dispatch(self):
        while self.events:
            action, ident, value = self.events.popleft()
            if action in ("power", "set"):
                if action == "set" and value in (0, 1):
                    self.power = value
                    write_setting("wifi-client", value)
                self.publish_power()
            else:
                op, reply = self.replies[action]
                if action == "scan":
                    self.order = self.order % 0x7fffffff + 1
                    response = (C.c_uint32 * 2)(self.device_id, self.order)
                    if reply(op, ident, C.byref(response)):
                        report = (C.c_int * 3)(self.order, 0, 0)
                        self.service.operation(0xa58, "20_SearchWiFiAP_ReportclERKNS_17connectionservice22_SearchWiFiAP_Report_tE", report)
                else:
                    # The isolated bench has no external APs or registered client networks.
                    count = (C.c_uint32 * 3)(self.device_id, value, 0)
                    reply(op, ident, C.byref(count))
