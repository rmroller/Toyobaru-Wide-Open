"""TelApplicationLauncherService server standing in for the stock proc_tel (tel.service).

proc_tel never leaves "Phone is initializing..." in the emulator because its CSR hydra Bluetooth chip
(tel.service After=hydra_*_load) is absent. Offsets come from TelApplicationLauncherServiceServiceC1Ev on this
guest (work/bins/gr86-abi2); PhoneScreenLaunch 0x1b8 -> VIEW_MODE_HF is Turbo's listen_menu [community-Turbo].
ProcTelState values are not named anywhere in the guest, so PROCTEL<n> keys publish raw values.
"""
import ctypes as C
import re
import time

PROCTEL_KEY = re.compile(br"^PROCTEL(\d)$")


def log(*parts):
    print(time.strftime("%H:%M:%S"), "phone", *parts, flush=True)


class Phone:
    def __init__(self, service, listeners, modes):
        self.service = service
        get = getattr(service.lib, service.name + "27_PhoneScreenLaunch_Instruct10GetReqKindERNS_29"
                      "telapplicationlauncherservice26PhoneScreenLaunchReqKind_tE")
        get.restype, get.argtypes = C.c_bool, (C.c_void_p, C.c_void_p)
        operation = C.byref(service.storage, 0x1b8)

        def receive(source):
            kind = C.c_int()
            if get(operation, C.byref(kind)):
                log("PhoneScreenLaunch kind=%d" % kind.value)
                if kind.value == 0:
                    modes.append(b"VIEW_MODE_HF")
        listeners.listen(service, 0x1b8, receive)

    def proctel(self, value):
        ok = self.service.operation(0x158, "26_ProcTelState_NotificationclERKNS_29telapplicationlauncherservice"
                                    "12ProcTelStateE", C.c_int(value))
        log("ProcTelState", value, "ok" if ok else "FAILED")

    def key(self, key):
        match = PROCTEL_KEY.match(key)
        if match:
            self.proctel(int(match.group(1)))
        return bool(match)
