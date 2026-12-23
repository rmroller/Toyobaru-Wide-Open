"""Co-agent for wireless CarPlay bring-up: registers the recovered 'Wireless iAP'
record on the stock BlueZ, owns Agent1 pairing duties and serves RFCOMM connections."""
import socket
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from verify_sdp_record import APPLE_UUID, CHANNEL, STOCK_RECORD

AGENT_PATH = "/gr86/coagent/agent"
PROFILE_PATH = "/org/bluez/iapbt"


class Agent(dbus.service.Object):
    @dbus.service.method("org.bluez.Agent1", in_signature="o", out_signature="")
    def RequestAuthorization(self, device):
        print("co-agent authorize", device, flush=True)

    @dbus.service.method("org.bluez.Agent1", in_signature="ou", out_signature="")
    def RequestConfirmation(self, device, passkey):
        print("co-agent confirm", device, flush=True)

    @dbus.service.method("org.bluez.Agent1", in_signature="os", out_signature="")
    def AuthorizeService(self, device, uuid):
        print("co-agent authorize service", device, uuid, flush=True)

    @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
    def Cancel(self):
        pass


class Profile(dbus.service.Object):
    def __init__(self, *args):
        super().__init__(*args)
        self.connections = {}

    @dbus.service.method("org.bluez.Profile1", in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method("org.bluez.Profile1", in_signature="oha{sv}", out_signature="")
    def NewConnection(self, device, fd, properties):
        raw = fd.take()
        conn = socket.socket(fileno=raw)
        conn.setblocking(False)
        self.connections[raw] = (conn, {"rx": 0, "tx": 0})
        print("co-agent connect %s fd=%d" % (device, raw), flush=True)
        GLib.io_add_watch(raw, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          lambda _fd, condition: self.service(device, raw, condition))

    @dbus.service.method("org.bluez.Profile1", in_signature="o", out_signature="")
    def RequestDisconnection(self, device):
        for raw in list(self.connections):
            self.close(device, raw)

    def service(self, device, raw, condition):
        entry = self.connections.get(raw)
        if entry is None:
            return False
        conn, count = entry
        if not condition & (GLib.IO_HUP | GLib.IO_ERR):
            try:
                data = conn.recv(4096)
            except (BlockingIOError, InterruptedError):
                return True
            except OSError:
                data = b""
            if data:
                count["rx"] += len(data)
                conn.sendall(data)
                count["tx"] += len(data)
                print("co-agent rx=%d tx=%d" % (count["rx"], count["tx"]), flush=True)
                return True
        self.close(device, raw)
        return False

    def close(self, device, raw):
        entry = self.connections.pop(raw, None)
        if entry:
            conn, count = entry
            conn.close()
            print("co-agent disconnect %s fd=%d rx=%d tx=%d" % (device, raw, count["rx"], count["tx"]),
                  flush=True)


def main():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    for attempt in range(100):
        if bus.name_has_owner("org.bluez"):
            break
        time.sleep(.1)
    else:
        raise RuntimeError("BlueZ is not running on the bus")
    Agent(bus, AGENT_PATH)
    agents = dbus.Interface(bus.get_object("org.bluez", "/org/bluez"), "org.bluez.AgentManager1")
    agents.RegisterAgent(AGENT_PATH, "NoInputNoOutput")
    agents.RequestDefaultAgent(AGENT_PATH)
    Profile(bus, PROFILE_PATH)
    manager = dbus.Interface(bus.get_object("org.bluez", "/org/bluez"), "org.bluez.ProfileManager1")
    # BlueZ 5.41 (src/profile.c ext_start_servers) only opens the RFCOMM listener
    # when the Channel option is given; the ServiceRecord alone registers no listener.
    manager.RegisterProfile(PROFILE_PATH, APPLE_UUID,
                            {"ServiceRecord": STOCK_RECORD % (APPLE_UUID, CHANNEL), "Role": "server",
                             "Channel": dbus.UInt16(CHANNEL),
                             "RequireAuthentication": False, "RequireAuthorization": False})
    print("co-agent ready", flush=True)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
