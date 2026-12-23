"""Drive the co-agent bench: pair with no bench-side agent, browse the stock record,
then open RFCOMM channel 18 from the peer controller and exchange payloads both ways."""
import ctypes as C
import errno
import os
import select
import socket
import struct
import subprocess
import sys
import threading
import time

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from verify_sdp_record import CHANNEL, browse

SECURITY = (274, 4)  # SOL_BLUETOOTH, BT_SECURITY


def start_agent():
    proc = subprocess.Popen([sys.executable, "-u", "gr86_iap_agent.py"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True, bufsize=1)
    lines, ready = [], threading.Event()

    def forward():
        for line in proc.stdout:
            print("  " + line, end="", flush=True)
            lines.append(line)
            if "co-agent ready" in line:
                ready.set()

    threading.Thread(target=forward, daemon=True).start()
    if not ready.wait(20):
        raise RuntimeError("co-agent did not register on the bus")
    print("radio verified co-agent registers the stock record and the default agent")
    return proc, lines


def pair():
    # No RegisterAgent here: pairing must be served by the co-agent's default agent.
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()

    def get(path):
        return bus.get_object("org.bluez", path)

    for attempt in range(50):
        if bus.name_has_owner("org.bluez"):
            manager = dbus.Interface(get("/"), "org.freedesktop.DBus.ObjectManager")
            objects = manager.GetManagedObjects()
            adapters = sorted(p for p, it in objects.items() if "org.bluez.Adapter1" in it)
            if len(adapters) == 2:
                break
        time.sleep(.1)
    else:
        raise RuntimeError("BlueZ did not expose the two simulated controllers")
    addresses = [str(objects[p]["org.bluez.Adapter1"]["Address"]) for p in adapters]
    devices = [str(adapter) + "/dev_" + remote.replace(":", "_")
               for adapter, remote in zip(adapters, reversed(addresses))]
    for path in adapters:
        props = dbus.Interface(get(path), "org.freedesktop.DBus.Properties")
        for prop in ("Powered", "Pairable", "Discoverable"):
            props.Set("org.bluez.Adapter1", prop, dbus.Boolean(True))
    head = dbus.Interface(get(adapters[0]), "org.bluez.Adapter1")
    head.StartDiscovery()
    try:
        for attempt in range(120):
            if devices[0] in manager.GetManagedObjects():
                break
            time.sleep(.1)
        else:
            raise RuntimeError("head-unit Bluetooth controller did not discover the simulated phone")
    finally:
        head.StopDiscovery()
    loop = GLib.MainLoop()
    errors = []

    def failed(error):
        errors.append(str(error))
        loop.quit()

    dbus.Interface(get(devices[0]), "org.bluez.Device1").Pair(reply_handler=loop.quit, error_handler=failed,
                                                              timeout=20)
    loop.run()
    if errors:
        raise RuntimeError("Bluetooth pairing failed: " + errors[0])
    objects = manager.GetManagedObjects()
    if not all(objects[p]["org.bluez.Device1"]["Paired"] for p in devices):
        raise RuntimeError("both Bluetooth endpoints must report pairing")
    print("radio verified BlueZ pairing on both controllers served by the co-agent's default agent")
    return addresses


def address_bytes(mac, channel):
    return struct.pack("=H6sBx", 31, bytes.fromhex(mac.replace(":", ""))[::-1], channel)


def connect_channel(addresses):
    family, rfcomm = 31, 3
    libc = C.CDLL(None, use_errno=True)

    def checked(status):
        if status < 0:
            error = C.get_errno()
            raise OSError(error, os.strerror(error))
        return status

    station = socket.socket(family, socket.SOCK_STREAM, rfcomm)
    station.settimeout(6)
    station.setsockopt(*SECURITY, bytes([2, 0]))
    bind_raw = address_bytes(addresses[1], 0)
    checked(libc.bind(station.fileno(), bind_raw, len(bind_raw)))
    target = address_bytes(addresses[0], CHANNEL)
    if libc.connect(station.fileno(), target, len(target)) < 0 and C.get_errno() == errno.EINPROGRESS:
        if not select.select([], [station], [], 6)[1]:
            raise RuntimeError("Bluetooth connection timed out")
        error = station.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if error:
            raise OSError(error, os.strerror(error))
    return station


def assert_encrypted(station, addresses):
    level, key_size = station.getsockopt(*SECURITY, 2)
    active = []
    for index in range(2):
        links = subprocess.check_output(["hcitool", "-i", "hci" + str(index), "con"]).decode().splitlines()
        active += [line for line in links if addresses[1 - index] in line and "ACL" in line.split()]
    if level < 2 or (key_size and key_size < 7) or len(active) != 2 or \
            not all("ENCRYPT" in line.split() for line in active):
        raise RuntimeError("unexpected virtual controller security state: level {}, key size {}, links {}".format(
            level, key_size, active))
    print("radio verified RFCOMM channel %d runs over an encrypted ACL link" % CHANNEL)


def exchange(station, agent_lines):
    probe = b"GR86-COAGENT-PROBE\x00\x01"
    station.sendall(probe)
    reply = bytearray()
    while len(reply) < len(probe):
        fragment = station.recv(len(probe) - len(reply))
        if not fragment:
            raise RuntimeError("co-agent closed the RFCOMM channel")
        reply.extend(fragment)
    if bytes(reply) != probe:
        raise RuntimeError("co-agent echo mismatch")
    deadline = time.monotonic() + 5
    while not any("co-agent rx=" in line for line in agent_lines):
        if time.monotonic() > deadline:
            raise RuntimeError("co-agent did not log payload receipt")
        time.sleep(.1)
    print("radio verified two-way RFCOMM payload transfer through the co-agent NewConnection fd")


def main():
    agent, agent_lines = start_agent()
    try:
        addresses = pair()
        for attempt in range(10):
            try:
                browse(1, addresses[0])
                break
            except subprocess.CalledProcessError as error:
                if attempt == 9:
                    raise RuntimeError("peer SDP browse failed: " + error.output.decode(errors="replace"))
                time.sleep(1)
        print("radio verified peer browses the co-agent record (Wireless iAP, Apple UUID, channel %d)" % CHANNEL)
        station = connect_channel(addresses)
        try:
            assert_encrypted(station, addresses)
            exchange(station, agent_lines)
        finally:
            station.close()
        print("GR86_COAGENT_RFCOMM_VERIFIED")
    finally:
        agent.terminate()
        agent.wait(timeout=5)


if __name__ == "__main__":
    main()
