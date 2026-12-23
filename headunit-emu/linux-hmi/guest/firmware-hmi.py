"""Supply offline platform inputs through the US v14 native HMI service interfaces."""
import ctypes as C
import os
import socket
import subprocess
import time
from collections import deque
from front_panel import PANEL_SOCKET
from offline_audio import OfflineRadio, UsbMedia
from offline_settings import BenchClock, WifiClientSettings, read_setting, write_setting


class Vector(C.Structure):
    _fields_ = [("begin", C.c_void_p), ("end", C.c_void_p), ("capacity", C.c_void_p)]


class VehicleParameters(C.Structure):
    # Manufacturer _STR_Param_Indata, x86-64 libstdc++ ABI.
    _fields_ = [(name, Vector) for name in ("pid", "ppw", "car_mode_year", "mac_addr", "bd_addr",
                                           "serial_no", "part_no", "ship_date", "car_name")]
    _fields_ += [("grade", C.c_int), ("dest_part_no", C.c_int), ("car_type", C.c_int),
                 ("process_assy_no", Vector)]


def function(library, symbol, result, *args):
    f = getattr(library, symbol)
    f.restype, f.argtypes = result, args
    return f


PTR = C.c_void_p
STRING = "_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE"
VEHICLE = "_ZN8nativesc17vehicle_parameter23VehicleParameterService"
VEHICLE_INFO = "_ZN8nativesc18VehicleInformation32VehicleInformationServiceService"
CLOCK = "_ZN8nativesc9clocktime19ClockSettingService"
MAINTENANCE = "_ZN8nativesc11maintenance25MaintenanceServiceService"
PERSONALIZE = "_ZN8nativesc11personalize25PersonalizeServiceService"
CONNECTION = "_ZN8nativesc10connection24ConnectionServiceService"
SYSTEM_INFO = "_ZN8nativesc10sysinfosvc24SystemInformationService"
CUSTOMIZATION = "_ZN8nativesc21vehicle_customization27VehicleCustomizationService"
METER = "_ZN8nativesc8metersvc18MeterAppSvcService"
LAYOUT = "_ZN8nativesc11viewmanager27LayoutControlServiceService"
SHORTCUT = "_ZN8nativesc8shortcut22ShortcutServiceService"
AUDIO = "_ZN8nativesc8audioapp18AudioAppsvcService"
PHONE_LAUNCHER = "_ZN8nativesc22TelApplicationLauncher36TelApplicationLauncherServiceService"
DIRECTOR = "_ZN8nativesc10directorsc19DirectorServiceUser"
STARLINK = "_ZN8nativesc12starlink_app15StarlinkService"
SYSTEM_SETTINGS = "_ZN8nativesc13SystemSetting27SystemSettingServiceService"
AIR_LAYER = 3
ADD_SHORTCUT = 12
PANEL_MODES = {
    b"HOME": b"VIEW_MODE_HOME", b"PHONE": b"VIEW_MODE_HF", b"APPS": b"VIEW_MODE_APPS",
    b"RADIO": b"VIEW_MODE_AUDIO_FM", b"DEALER": b"VIEW_MODE_SERVICE_DIAG",
    b"FACTORY": b"VIEW_MODE_FACTORY_DIAG", b"SOUND": b"VIEW_MODE_AUDIO_COMMONSETTING",
    b"SCREENOFF": b"VIEW_MODE_SCREEN_OFF",
}


class Layer(C.Structure):
    _fields_ = [("id", C.c_uint32), ("visible", C.c_bool)]


class MenuButton(C.Structure):
    _fields_ = [("func_id", C.c_uint32), ("alignment", C.c_uint32), ("name", C.c_char * 32),
                ("type", C.c_uint32), ("icon", C.c_uint32), ("removable", C.c_bool),
                ("movable", C.c_bool), ("dimmed", C.c_bool), ("padding", C.c_char * 5)]


class ButtonList(C.Structure):
    _fields_ = [("notify_type", C.c_uint32), ("buttons", Vector)]


def vector(data):
    begin = C.addressof(data)
    end = begin + C.sizeof(data)
    return Vector(begin, end, end)


class Service:
    def __init__(self, core, library, name, client=None, storage_bytes=2048):
        self.lib = C.CDLL(library, mode=C.RTLD_GLOBAL)
        self.name = name
        # Each pinned native facade fits within this aligned allocation.
        self.storage = (C.c_uint64 * (storage_bytes // 8))()
        function(self.lib, name + "C1Ev", None, PTR)(self.storage)
        if client is None:
            initialized = function(self.lib, name + "10InitializeEv", C.c_bool, PTR)(self.storage)
        else:
            initialized = function(self.lib, name + "10InitializeEPKc", C.c_bool, PTR, C.c_char_p)(
                self.storage, client)
        if not initialized or not function(core, "_ZN2sc13ServiceFacade5StartEv", C.c_bool, PTR)(self.storage):
            raise RuntimeError("Could not register " + library)

    def operation(self, offset, symbol, *values):
        # Each offset identifies a property or method subobject in the pinned factory ABI.
        call = function(self.lib, self.name + symbol, C.c_bool, PTR, *([PTR] * len(values)))
        return call(C.byref(self.storage, offset), *(C.byref(value) for value in values))


class Listeners:
    """Keep callbacks alive for the lifetime of their native subscriptions."""
    callback_type = C.CFUNCTYPE(None, C.c_char_p)

    def __init__(self):
        self.listeners = []
        adapter = C.CDLL("/opt/gr86-bench/service-listener.so")
        self.attach = function(adapter, "attach_service_listener", PTR, PTR, self.callback_type)
        self.detach = function(adapter, "detach_service_listener", None, PTR, PTR)

    def listen(self, service, offset, receive):
        callback = self.callback_type(receive)
        operation = PTR.from_buffer(service.storage, offset + 16)
        listener = self.attach(operation, callback)
        if not listener:
            raise RuntimeError("Cannot subscribe to operation in " + service.name)
        self.listeners.append((operation, listener, callback))

    def close(self):
        for operation, listener, callback in self.listeners:
            self.detach(operation, listener)
        self.listeners.clear()


class ScrollPositions:
    """Answer the firmware's per-screen scroll-position request and save updates."""
    directory = "/data/gr86-scroll"

    def __init__(self, service, std, core, listeners):
        self.service = service
        self.events = deque()
        self.positions = {}
        self.construct = function(std, STRING + "C1Ev", None, PTR)
        self.destroy = function(std, STRING + "D1Ev", None, PTR)
        self.reply_id = function(core, "_ZN2sc26ServiceFacadeEventListener19ServiceName2ReplyIdEPKc",
                                 C.c_int, PTR, C.c_char_p)
        self.get = C.byref(service.storage, 0x3b0)
        self.reply = function(service.lib, SYSTEM_SETTINGS + "18_GetScrollPosition5ReplyEiRKi",
                              C.c_bool, PTR, C.c_int, PTR)
        self.listen(listeners, 0x3b0, "18_GetScrollPosition", True)
        self.listen(listeners, 0x380, "18_SetScrollPosition", False)

    def listen(self, listeners, offset, name, reading):
        operation = C.byref(self.service.storage, offset)
        screen_id = function(self.service.lib, SYSTEM_SETTINGS + name +
                             "11GetScreenIDERNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEE",
                             C.c_bool, PTR, PTR)
        if not reading:
            index = function(self.service.lib, SYSTEM_SETTINGS + name + "14GetScrollIndexERi", C.c_bool, PTR, PTR)

        def receive(source):
            screen = (C.c_uint64 * 4)()
            self.construct(screen)
            try:
                if not screen_id(operation, screen) or not 0 < screen[1] <= 96:
                    return
                key = C.string_at(screen[0], screen[1])
            finally:
                self.destroy(screen)
            if reading:
                value = self.reply_id(operation, source)
            else:
                position = C.c_int()
                if not index(operation, C.byref(position)):
                    return
                value = position.value
            self.events.append((reading, key, value))

        listeners.listen(self.service, offset, receive)

    def dispatch(self):
        # The service bus invokes listeners on its worker thread. Perform I/O and
        # reply on the main thread, after the factory library releases its locks.
        while self.events:
            reading, key, value = self.events.popleft()
            filename = os.path.join(self.directory, key.hex())
            if reading:
                if key not in self.positions:
                    try:
                        with open(filename, "r") as saved:
                            self.positions[key] = int(saved.read(32))
                    except (OSError, ValueError):
                        self.positions[key] = 0
                self.reply(self.get, value, C.byref(C.c_int(self.positions[key])))
            else:
                self.positions[key] = value
                try:
                    os.makedirs(self.directory, mode=0o700, exist_ok=True)
                    with open(filename + ".new", "w") as saved:
                        saved.write(str(value))
                    os.replace(filename + ".new", filename)
                except OSError as error:
                    # The firmware can remount /data read-only while the VM runs.
                    print("Scroll position retained in memory: " + str(error), flush=True)


class SettingsPreferences:
    """Keep the bench settings in sync with the factory property and setter interfaces."""
    def __init__(self, clock, maintenance, personalize, listeners):
        self.pending = deque()
        self.publishers = {}
        self.bind(listeners, clock, "clock-format", 0x140, "11_TimeSystem", 0x3c8,
                  "14_SetTimeSystem9Getformat", "NS0_6FormatE")
        self.bind(listeners, maintenance, "maintenance-reminder", 0xe0, "20_MaintenanceReminder", 0x188,
                  "23_SetMaintenanceReminder9Getstatus", "NS_18maintenanceservice15MaintFuncStatusE")
        self.bind(listeners, personalize, "birthday-reminder", 0x158, "17_BirthdayReminder", 0x290,
                  "20_SetBirthdayReminder9Getstatus", "NS_18personalizeservice14FunctionStatusE")
        self.bind(listeners, personalize, "anniversary-reminder", 0x170, "20_AnniversaryReminder", 0x2c0,
                  "23_SetAnniversaryReminder9Getstatus", "NS_18personalizeservice14FunctionStatusE")

    def bind(self, listeners, service, key, offset, prop, setter_offset, getter, enum):
        def publish(value):
            return service.operation(offset, prop + "clERK" + enum, C.c_int(value))
        self.track(listeners, key, service, setter_offset, getter + "ER" + enum, C.c_int, (0, 1), 0, publish)

    def track(self, listeners, key, service, setter_offset, getter, value_type, allowed, default, publish):
        read = function(service.lib, service.name + getter, C.c_bool, PTR, PTR)
        def receive(source):
            value = value_type()
            if read(C.byref(service.storage, setter_offset), C.byref(value)) and value.value in allowed:
                self.pending.append((key, value.value))
        listeners.listen(service, setter_offset, receive)
        self.publishers[key] = publish
        value = read_setting(key, default)
        if not publish(value if value in allowed else default):
            raise RuntimeError("Could not publish " + key)

    def dispatch(self):
        while self.pending:
            key, value = self.pending.popleft()
            if not self.publishers[key](value):
                raise RuntimeError("Could not update " + key)
            write_setting(key, value)

    def bind_language(self, settings, system_info, listeners):
        class LanguageList(C.Structure):
            _fields_ = [("count", C.c_uint8), ("languages", Vector)]

        # North American English, French and Spanish have resources in this image.
        supported = (1, 31, 32)
        languages = (C.c_int * len(supported))(*supported)
        if not settings.operation(0x350, "13_LanguageListclERKNS_20systemsettingservice13_LanguageListE",
                                  LanguageList(len(supported), vector(languages))):
            raise RuntimeError("Language catalog publication failed")
        if not settings.operation(0xe0, "13_IconLanguageclERKNS_20systemsettingservice12IconLanguageE", C.c_int(2)):
            raise RuntimeError("Language availability publication failed")
        def publish(value):
            return system_info.operation(0x158, "26_SINF_notifySystemLanguageclERKNS_17systeminformation11EnumSysLangE", C.c_int(value))
        self.track(listeners, "language", settings, 0x128, "12_SetLanguage8GetvalueERNS_20systemsettingservice8LanguageE",
                   C.c_int, supported, 1, publish)

    def bind_meter(self, custom, meter, listeners):
        # The GR86 profile displays the rev indicator in its Meter Screen menu.
        for key, offset, prop, setter, getter in (
                ("rev-indicator", 0x3e0, "16_DspInfo_RevDisp", 0xd10, "12_Set_RevDisp"),
                ("rev-buzzer", 0x410, "18_DspInfo_RevBuzzer", 0xd70, "14_Set_RevBuzzer")):
            def publish(value, offset=offset, prop=prop):
                return custom.operation(offset, prop + "clERKNS0_12EN_DspStatusERKNS0_13EN_ConnStatusERKNS0_13EN_FailStatusE",
                                        C.c_int(2 if value else 1), C.c_int(0), C.c_int(0))
            self.track(listeners, key, custom, setter, getter + "10GetsetinfoERNS0_11EN_SetOnOffE",
                       C.c_int, (0, 1), 0, publish)
        # Display, minimum and maximum use units of 100 rpm in this interface.
        minimum, maximum = 20, 74
        def publish_rpm(value):
            return custom.operation(0x3f8, "15_DspInfo_RevRpmclERKhRKNS0_13EN_ConnStatusERKNS0_13EN_FailStatusES4_S4_RKNS0_10EN_ConfirmE",
                                    C.c_uint8(value), C.c_int(0), C.c_int(0), C.c_uint8(minimum), C.c_uint8(maximum), C.c_int(0))
        self.track(listeners, "rev-rpm", custom, 0xd40, "11_Set_RevRpm10GetsetinfoERh",
                   C.c_uint8, range(minimum, maximum + 1), 60, publish_rpm)
        if not meter.operation(0x2c0, "39_StatusAreaDisplayChangeFunctionPresentclERKNS0_26STATUS_AREA_DISP_INFO_FUNCE", C.c_int(0)):
            raise RuntimeError("Meter capability publication failed")
        if not meter.operation(0x2a8, "29_StatusAreaDisplayInformationclERKNS0_21STATUS_AREA_DISP_INFOE", C.c_int(0)):
            raise RuntimeError("Meter status publication failed")


def publish_vehicle(service):
    record = VehicleParameters()
    ctor = "_ZN8nativesc17vehicle_parameter17_STR_Param_IndataC1Ev"
    function(service.lib, ctor, None, PTR)(C.byref(record))
    # The physical GR86 reported the same values to both HMI and projection services.
    record.grade, record.dest_part_no, record.car_type = 2, 1, 8
    if not service.operation(0x1d0, "21_Param_Current_IndataclERKNS0_17_STR_Param_IndataE", record):
        raise RuntimeError("VehicleParameter publication failed")


def publish_menu(service, std):
    # Built-in button types consumed by HomeMenuReorderPresenter, in bench page order.
    types = (1, 2, 3, 5, 6, 16, ADD_SHORTCUT)  # Radio, Media, Phone, Apps, Settings, Maintenance, Add Shortcut
    entries = (MenuButton * len(types))()
    for entry, button_type in zip(entries, types):
        entry.type = entry.func_id = button_type
        function(std, STRING + "C1Ev", None, PTR)(C.byref(entry, MenuButton.name.offset))
    try:
        if not service.operation(0x248, "17_NotifyButtonListclERKNS_15shortcutservice17_ButtonListInfo_tE",
                                 ButtonList(0, vector(entries))):
            raise RuntimeError("Shortcut menu publication failed")
    finally:
        for entry in entries:
            function(std, STRING + "D1Ev", None, PTR)(C.byref(entry, MenuButton.name.offset))


class AudioButton(C.Structure):
    _fields_ = [("button_id", C.c_int), ("touch_type", C.c_int)]


def listen_menu(service, listeners, modes, offset, getter, record, select_mode):
    operation = C.byref(service.storage, offset)
    get = function(service.lib, service.name + getter, C.c_bool, PTR, PTR)

    def receive(source):
        value = record()
        if get(operation, C.byref(value)):
            mode = select_mode(value)
            if mode:
                modes.append(mode)

    listeners.listen(service, offset, receive)


def audio_mode(button):
    # The offline bench starts on FM for Radio and USB for Media.
    if button.touch_type == 1:
        return {2: b"VIEW_MODE_AUDIO_FM", 3: b"VIEW_MODE_AUDIO_USB"}.get(button.button_id)


def request_mode(director, std, mode=b"VIEW_MODE_HOME", startup=False, option=b""):
    # _ModeRequestInfo contains four libstdc++ strings in this build.
    modes = (b"VIEW_MODE_STATUS_BAR", mode) if startup else (mode,)
    info = (C.c_uint64 * (16 * len(modes)))()
    construct = function(std, STRING + "C1Ev", None, PTR)
    assign = function(std, STRING + "6assignEPKc", PTR, PTR, C.c_char_p)
    destroy = function(std, STRING + "D1Ev", None, PTR)
    for index, mode in enumerate(modes):
        for offset, text in enumerate((mode, b"ModeOn", option, b"")):
            field = C.byref(info, (index * 4 + offset) * 32)
            construct(field)
            assign(field, text)
    try:
        offset, method = (0xf8, "16_RequestLastMode") if startup else (0xc8, "12_RequestMode")
        return director.operation(offset, method + "clERKSt6vectorINS_15directorservice16_ModeRequestInfoESaIS5_EE",
                                  vector(info))
    finally:
        for index in range(len(modes) * 4):
            destroy(C.byref(info, index * 32))


def main():
    core = C.CDLL("libservice_container.so", mode=C.RTLD_GLOBAL)
    std = C.CDLL("libstdc++.so.6")
    vehicle = Service(core, "libVehicleParametersvcontainer.so", VEHICLE)
    layout = Service(core, "libLayoutControlServicesvcontainer.so", LAYOUT)
    shortcut = Service(core, "libShortcutServicesvcontainer.so", SHORTCUT)
    audio = Service(core, "libAudioAppsvcsvcontainer.so", AUDIO)
    phone = Service(core, "libTelApplicationLauncherServicesvcontainer.so", PHONE_LAUNCHER)
    starlink = Service(core, "libStarlinksvcontainer.so", STARLINK)
    settings = Service(core, "libSystemSettingServicesvcontainer.so", SYSTEM_SETTINGS)
    vehicle_info = Service(core, "libVehicleInformationServicesvcontainer.so", VEHICLE_INFO)
    clock = Service(core, "libClockSettingsvcontainer.so", CLOCK)
    maintenance = Service(core, "libMaintenanceServicesvcontainer.so", MAINTENANCE)
    personalize = Service(core, "libPersonalizeServicesvcontainer.so", PERSONALIZE)
    system_info = Service(core, "libSystemInformationsvcontainer.so", SYSTEM_INFO, storage_bytes=8192)
    custom = Service(core, "libVehicleCustomizationsvcontainer.so", CUSTOMIZATION, storage_bytes=8192)
    meter = Service(core, "libMeterAppSvcsvcontainer.so", METER)
    listeners = Listeners()
    modes = deque()
    try:
        tuner = Service(core, "libUsRadioSvcsvcontainer.so", "_ZN8nativesc7usradio17UsRadioSvcService",
                        storage_bytes=8192)
        radio = OfflineRadio(tuner, listeners)
        player = Service(core, "libSolidMVSvcsvcontainer.so", "_ZN8nativesc7solidmv17SolidMVSvcService",
                         storage_bytes=4096)
        media = UsbMedia(player, listeners, std, function, STRING)
        scroll = ScrollPositions(settings, std, core, listeners)
        preferences = SettingsPreferences(clock, maintenance, personalize, listeners)
        preferences.bind_language(settings, system_info, listeners)
        preferences.bind_meter(custom, meter, listeners)
        bench_clock = BenchClock(clock, listeners, function)
        wifi = None
        with open("/proc/cmdline") as cmdline:
            if "gr86.radios=1" in cmdline.read().split():
                connection = Service(core, "libConnectionServicesvcontainer.so", CONNECTION, storage_bytes=8192)
                wifi = WifiClientSettings(connection, listeners, function, core)
        listen_menu(shortcut, listeners, modes, 0x188, "8_Execute9GetfuncIDERj", C.c_uint32,
                    lambda button: b"VIEW_MODE_SHORTCUT" if button.value == ADD_SHORTCUT else None)
        listen_menu(audio, listeners, modes, 0x158, "21_SetSWButtonTouchInfo13GetbuttonInfoERNS0_18_SWButtonTouchInfoE",
                    AudioButton, audio_mode)
        listen_menu(phone, listeners, modes, 0x1b8,
                    "27_PhoneScreenLaunch_Instruct10GetReqKindERNS_29telapplicationlauncherservice26PhoneScreenLaunchReqKind_tE",
                    C.c_int, lambda kind: b"VIEW_MODE_HF" if kind.value == 0 else None)
    except Exception:
        listeners.close()
        raise
    if not starlink.operation(0x4e8, "25_NotifyAutoConnectSettingclERKNS_8starlink19StarlinkAutoConnectE",
                              C.c_int(0)):
        raise RuntimeError("STARLINK offline status publication failed")
    publish_vehicle(vehicle)
    # The simulated vehicle is parked. The stock HMI decides which rows to enable.
    if not vehicle_info.operation(0x200, "18_DrivingRegulationclERKbS4_", C.c_bool(False), C.c_bool(False)):
        raise RuntimeError("Parked vehicle status publication failed")
    if not vehicle_info.operation(0x140, "3_IgclERKbRKNS0_11ValidStatusE", C.c_bool(True), C.c_int(1)):
        raise RuntimeError("Ignition status publication failed")
    publish_menu(shortcut, std)
    panel = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    if os.path.exists(PANEL_SOCKET):
        os.unlink(PANEL_SOCKET)
    panel.bind(PANEL_SOCKET)
    os.chmod(PANEL_SOCKET, 0o600)
    panel.settimeout(0.2)
    sd = C.CDLL("libsystemd.so.0")
    function(sd, "sd_notify", C.c_int, C.c_int, C.c_char_p)(0, b"READY=1")
    requested = Layer()
    last_visible = None
    director = None
    restored = False
    route_stamp = None
    audio_source = b"VIEW_MODE_AUDIO_FM"
    while True:
        try:
            key = panel.recv(16)
            if restored:
                if key in PANEL_MODES:
                    modes.append(PANEL_MODES[key])
                elif key.startswith(b"SEEK:"):
                    try:
                        seconds = int(key[5:])
                    except ValueError:
                        continue
                    if audio_source == b"VIEW_MODE_AUDIO_USB":
                        if abs(seconds) <= 3600:
                            media.seek(seconds, time.monotonic())
                    else:
                        radio.events.append(("FM", True))
                elif key in (b"PREV", b"NEXT", b"TUNEDOWN", b"TUNEUP"):
                    forward = key in (b"NEXT", b"TUNEUP")
                    if audio_source == b"VIEW_MODE_AUDIO_USB":
                        media.events.append(("next" if forward else "previous", ()))
                    elif key in (b"TUNEDOWN", b"TUNEUP"):
                        radio.tune(forward)
                    else:
                        radio.events.append(("FM", True))
        except socket.timeout:
            pass
        scroll.dispatch()
        preferences.dispatch()
        bench_clock.dispatch()
        if wifi is not None:
            wifi.dispatch()
        radio.dispatch()
        media.dispatch()
        while modes and restored:
            mode = modes.popleft()
            option = b"VIEW_INTENT_TUNE_SCROLL_KNOB_SETTING" if mode == PANEL_MODES[b"SOUND"] else b""
            if request_mode(director, std, mode, option=option) and mode in (b"VIEW_MODE_AUDIO_FM", b"VIEW_MODE_AUDIO_USB"):
                if mode == b"VIEW_MODE_AUDIO_FM":
                    media.release_output(time.monotonic())
                audio_source = mode
        try:
            stamp = os.stat("/run/gr86-air/routed").st_mtime_ns
        except FileNotFoundError:
            continue
        if stamp != route_stamp:
            route_stamp, last_visible, restored = stamp, None, False
        if not layout.operation(0xc8, "12_SwitchLayer8GetlayerERNS_20layoutcontrolservice17_LayerInformationE",
                                requested) or requested.id != AIR_LAYER:
            continue
        if last_visible != requested.visible:
            value = str(int(requested.visible))
            subprocess.check_call(["LayerManagerControl", "set", "layer", str(AIR_LAYER), "visibility", value])
            actual = subprocess.check_output(["LayerManagerControl", "get", "layer", str(AIR_LAYER)])
            if not any(line.split() == [b"-", b"visibility:", value.encode()] for line in actual.splitlines()):
                continue
            if not layout.operation(0xf8, "19_LayerConfigurationclERKNS_20layoutcontrolservice19_LayerConfigurationE",
                                    vector(requested)):
                continue
            last_visible = requested.visible
        # Director enters ReadyState and requests last mode before it requests the AIR layer.
        if requested.visible and not restored:
            if director is None:
                director = Service(core, "libDirectorServicesvcontainer.so", DIRECTOR, b"GR86Bench")
            restored = request_mode(director, std, startup=True)
            if restored:
                publish_menu(shortcut, std)
                function(sd, "sd_notify", C.c_int, C.c_int, C.c_char_p)(0, b"STATUS=Factory home mode requested")


if __name__ == "__main__":
    main()
