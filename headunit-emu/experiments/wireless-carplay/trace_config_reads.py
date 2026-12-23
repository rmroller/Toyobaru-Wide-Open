"""Run inside the factory guest: create the AirPlay receiver with the stock
plugin stack and let the LD_PRELOAD-style cfg_trace shim (loaded first) record
every carplay.cfg key read. Mirrors verify_discovery.py's loading order."""
import ctypes as C
import sys

C.CDLL("./cfg_trace.so", mode=C.RTLD_GLOBAL)
C.CDLL("./log_contexts.so", mode=C.RTLD_GLOBAL)
core = C.CDLL("/lib64/libcarplay-plugin-core.so", mode=C.RTLD_GLOBAL)
PTR = C.c_void_p

create = core.AirPlayReceiverServerCreate
create.restype = C.c_int
create.argtypes = [C.POINTER(PTR)]
control = core.AirPlayReceiverServerControl
control.restype = C.c_int
control.argtypes = [PTR, C.c_uint32, PTR, PTR, PTR, PTR, PTR]
make_string = core.CFStringCreateWithCString
make_string.restype = PTR
make_string.argtypes = [PTR, C.c_char_p, C.c_uint32]
release = core.CFRelease
release.argtypes = [PTR]

server = PTR()
rc = create(C.byref(server))
print("server create rc=%d" % rc)
name = make_string(None, b"startServer", 0x600)
rc = control(server, 0, name, None, None, None, None)
print("startServer rc=%d" % rc)
release(name)
name = make_string(None, b"stopServer", 0x600)
control(server, 0, name, None, None, None, None)
release(name)
print("TRACE_OBSERVED")
sys.stdout.flush()
