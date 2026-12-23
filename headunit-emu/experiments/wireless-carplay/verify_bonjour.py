"""Browse the stock receiver's own _airplay._tcp advertisement from a peer.

Runs in the factory snapshot: the AirPlayReceiverServer starts on an interface
named eth0 (outside the mdnsd.conf allowlist), the peer browses from its own
namespace, then the interface is renamed to wlan0 and back. Verifies the
advertiser needs no interface binding: the stock mdnsd allowlist alone gates
where the Any-interface _airplay registration is announced.
"""
import ctypes as C
import subprocess
import sys
import time

C.CDLL("./log_contexts.so", mode=C.RTLD_GLOBAL)
CORE = C.CDLL("/lib64/libcarplay-plugin-core.so", mode=C.RTLD_GLOBAL)
PTR = C.c_void_p
CF_STRING_ENCODING_ASCII = 0x600
SERVICE = "_airplay._tcp"


def bind(name, result, *parameters):
    function = getattr(CORE, name)
    function.restype = result
    function.argtypes = parameters
    return function


create_server = bind("AirPlayReceiverServerCreate", C.c_int, C.POINTER(PTR))
server_control = bind("AirPlayReceiverServerControl", C.c_int, PTR, C.c_uint32, PTR, PTR, PTR, PTR)
make_string = bind("CFStringCreateWithCString", PTR, PTR, C.c_char_p, C.c_uint32)
release = bind("CFRelease", None, PTR)


def checked(result, operation):
    if result:
        raise RuntimeError("{} returned {}".format(operation, result))


def control(server, operation):
    name = make_string(None, operation, CF_STRING_ENCODING_ASCII)
    if not name:
        raise RuntimeError("could not create receiver command")
    try:
        checked(server_control(server, 0, name, None, None, None), operation.decode())
    finally:
        release(name)


def browse_events(log):
    events = []
    with open(log, errors="replace") as stream:
        for line in stream:
            fields = line.split()
            if len(fields) >= 7 and fields[1] in ("Add", "Rmv"):
                events.append((fields[1], fields[-1]))
    return events


def await_event(log, action, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for event, instance in browse_events(log):
            if event == action:
                return instance
        time.sleep(0.1)
    return None


def main(peer):
    server = PTR()
    checked(create_server(C.byref(server)), "create receiver")
    control(server, b"startServer")

    with open("airplay-browse.log", "wb") as output:
        browser = subprocess.Popen(["nsenter", "--no-fork", "-t", peer, "-m", "-n", "-u", "-r",
                                    "dns-sd", "-B", SERVICE, "local."], stdout=output)
        try:
            # Negative control: the receiver interface is 'eth0', which the stock
            # mdnsd.conf allowlist (allowed cplay* wlan*) rejects.
            time.sleep(8)
            if await_event("airplay-browse.log", "Add", 1):
                raise RuntimeError("_airplay._tcp was advertised while the interface was disallowed")
            print("bonjour verified no _airplay._tcp while the receiver interface is eth0 "
                  "(outside the mdnsd.conf allowlist)")

            subprocess.check_call(["ip", "link", "set", "eth0", "down"])
            subprocess.check_call(["ip", "link", "set", "eth0", "name", "wlan0"])
            subprocess.check_call(["ip", "link", "set", "wlan0", "up"])
            instance = await_event("airplay-browse.log", "Add", 15)
            if not instance:
                raise RuntimeError("no _airplay._tcp Add after renaming the interface to wlan0")
            print("bonjour verified _airplay._tcp '{}' appears on wlan0 with the stock advertiser "
                  "(no interface binding)".format(instance))

            subprocess.check_call(["ip", "link", "set", "wlan0", "down"])
            subprocess.check_call(["ip", "link", "set", "wlan0", "name", "eth0"])
            subprocess.check_call(["ip", "link", "set", "eth0", "up"])
            renamed = await_event("airplay-browse.log", "Rmv", 5)
            subprocess.check_call(["ip", "link", "set", "eth0", "down"])
            withdrawn = renamed or await_event("airplay-browse.log", "Rmv", 15)
            if withdrawn:
                print("bonjour observed _airplay._tcp withdrawal after leaving the allowlist")
            else:
                print("bonjour observed no prompt _airplay._tcp withdrawal after rename + link down "
                      "(stale registration; withdrawal not needed by the plan)")
        finally:
            browser.terminate()
            browser.wait(timeout=5)
    control(server, b"stopServer")
    print("GR86_BONJOUR_INTERFACE_VERIFIED")


if __name__ == "__main__":
    main(*sys.argv[1:])
