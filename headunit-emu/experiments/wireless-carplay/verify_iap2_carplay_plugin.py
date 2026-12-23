"""ctypes activation probe of the iAP2-over-CarPlay plugin (plan scope decision 4).

Guest verifier (python-3.4-safe), run after verify_wireless_session.py in the
same boot. Loads the stock libipod-iap2-interface.so and
libipod-iap2_over_carplay_plugin.so, invokes the transport init entry
iAP2OverCarPlayComInit, and records what activates without a live session and
what the com channel expects. Static analysis of the plugin (2026-12-23): the
init entry fills a 9-pointer vtable in the caller's
iAP2OverCarPlayPluginCtxt-shaped buffer and opens an AF_UNIX socket towards
/tmp/iAPfD (the iap2_service-side forwarder); the plugin imports the
iAP2OverCarPlayPluginCtxt data symbol, so a bench shim exports it
(log_contexts.so pattern). Marker: GR86_IAP2_CARPLAY_PLUGIN_PROBED plus the
activation boundary line for EVIDENCE.
"""
import ctypes as C
import os
import socket
from pathlib import Path

C.CDLL("./log_contexts.so", mode=C.RTLD_GLOBAL)
C.CDLL("./gr86_iap2_ctxt.so", mode=C.RTLD_GLOBAL)

P = C.c_void_p
SOCK = "/tmp/iAPfD"


def function(library, name, result, *arguments):
    fn = getattr(library, name)
    fn.restype = result
    fn.argtypes = arguments
    return fn


def probe_init(plugin, label):
    init = function(plugin, "iAP2OverCarPlayComInit", P, P)
    ctxt = (P * 18)()
    result = init(C.byref(ctxt))
    installed = sum(1 for i in range(9) if ctxt[i])
    print("iap2 probe {}: iAP2OverCarPlayComInit -> {} (vtable entries installed: {}/9)".format(
        label, result if result else "NULL/failure", installed))
    return result


def main():
    interface = C.CDLL("/lib64/libipod-iap2-interface.so")
    # The wireless transport messages the session tunnel must carry.
    for name in ("sendWirelessCarPlayTransport", "recvWirelessCarPlayTransport"):
        function(interface, name, P, P, P)
        print("iap2 probe: libipod-iap2-interface.so exports {} (resolves)".format(name))
    plugin = C.CDLL("/lib64/libipod-iap2_over_carplay_plugin.so")
    print("iap2 probe: libipod-iap2_over_carplay_plugin.so ctypes-loaded")

    first = probe_init(plugin, "without a /tmp/iAPfD peer")

    boundary = ""
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        listener.bind(SOCK)
        listener.listen(1)
        listener.settimeout(5)
        second = probe_init(plugin, "with a /tmp/iAPfD listener")
        try:
            conn, _ = listener.accept()
        except socket.timeout:
            conn = None
        if conn is None:
            boundary = ("init does not connect standalone; the transport expects its peer "
                        "(iap2_service) to connect or the open vtable entry to dial /tmp/iAPfD "
                        "on a live session")
        else:
            conn.settimeout(3)
            try:
                emitted = conn.recv(256)
            except socket.timeout:
                emitted = b""
            conn.close()
            boundary = ("init connected to the /tmp/iAPfD listener; bytes emitted without a "
                        "live session: {}".format(len(emitted)))
    finally:
        listener.close()
        if Path(SOCK).exists():
            os.unlink(SOCK)

    print("iap2 activation boundary: com-init {} standalone; {}".format(
        "activated (socket/handle {})".format(first) if first else "did not activate", boundary))
    print("GR86_IAP2_CARPLAY_PLUGIN_PROBED activation-boundary: {}".format(boundary))


if __name__ == "__main__":
    main()
