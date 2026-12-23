"""Relay shim for the wireless CarPlay handoff: serves /tmp/AAAM_plugin_sock with the
interface libaaam's gateway presents (one client, raw stream, <=0x3f3 chunks) and pumps
bytes raw between the accepted plugin client and the co-agent's NewConnection fd."""
import os
import socket
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from gr86_iap_agent import AGENT_PATH, PROFILE_PATH, Agent
from verify_sdp_record import APPLE_UUID, CHANNEL, STOCK_RECORD

SOCKET_PATH = "/tmp/AAAM_plugin_sock"
MAX_CHUNK = 0x3f3  # libaaam RfcomGw_socketcom_read/write size cap


class RelayProfile(dbus.service.Object):
    def __init__(self, *args):
        super().__init__(*args)
        self.phone = None    # (raw fd, socket) of the active RFCOMM connection
        self.client = None   # accepted plugin-side socket client

    @dbus.service.method("org.bluez.Profile1", in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method("org.bluez.Profile1", in_signature="oha{sv}", out_signature="")
    def NewConnection(self, device, fd, properties):
        raw = fd.take()
        conn = socket.socket(fileno=raw)
        conn.setblocking(False)
        if self.phone is not None:
            self.drop_phone(device)
        self.phone = (raw, conn)
        print("relay phone connect %s fd=%d" % (device, raw), flush=True)
        GLib.io_add_watch(raw, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          lambda _fd, condition: self.phone_data(device, condition))

    @dbus.service.method("org.bluez.Profile1", in_signature="o", out_signature="")
    def RequestDisconnection(self, device):
        self.drop_phone(device)

    def phone_data(self, device, condition):
        if self.phone is None:
            return False
        if not condition & (GLib.IO_HUP | GLib.IO_ERR):
            try:
                data = self.phone[1].recv(MAX_CHUNK)
            except (BlockingIOError, InterruptedError):
                return True
            except OSError:
                data = b""
            if data:
                if self.client is not None:
                    self.client.sendall(data)
                    print("relay phone->client %d bytes" % len(data), flush=True)
                else:
                    print("relay drop phone->client %d bytes (no plugin client)" % len(data), flush=True)
                return True
        self.drop_phone(device)
        return False

    def drop_phone(self, device):
        if self.phone is not None:
            raw, conn = self.phone
            self.phone = None
            conn.close()
            print("relay phone disconnect %s fd=%d" % (device, raw), flush=True)

    def client_data(self, client, condition):
        if client is not self.client:
            return False
        if not condition & (GLib.IO_HUP | GLib.IO_ERR):
            try:
                data = client.recv(MAX_CHUNK)
            except (BlockingIOError, InterruptedError):
                return True
            except OSError:
                data = b""
            if data:
                if self.phone is not None:
                    self.phone[1].sendall(data)
                    print("relay client->phone %d bytes" % len(data), flush=True)
                else:
                    print("relay drop client->phone %d bytes (no phone)" % len(data), flush=True)
                return True
        self.client = None
        client.close()
        print("relay plugin client disconnect", flush=True)
        return False

    def accept_client(self, listener, _condition):
        client, _ = listener.accept()
        client.setblocking(False)
        if self.client is not None:
            # One active client, like RfcomGw_socketmng_main's force-close on a new accept.
            self.client.close()
            print("relay force-close previous plugin client", flush=True)
        self.client = client
        print("relay plugin client connect fd=%d" % client.fileno(), flush=True)
        GLib.io_add_watch(client.fileno(), GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          lambda _fd, condition: self.client_data(client, condition))
        return True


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
    profile = RelayProfile(bus, PROFILE_PATH)
    manager = dbus.Interface(bus.get_object("org.bluez", "/org/bluez"), "org.bluez.ProfileManager1")
    manager.RegisterProfile(PROFILE_PATH, APPLE_UUID,
                            {"ServiceRecord": STOCK_RECORD % (APPLE_UUID, CHANNEL), "Role": "server",
                             "Channel": dbus.UInt16(CHANNEL),
                             "RequireAuthentication": False, "RequireAuthorization": False})
    if os.path.exists(SOCKET_PATH):
        os.unlink(SOCKET_PATH)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(SOCKET_PATH)
    listener.listen(1)
    listener.setblocking(False)
    GLib.io_add_watch(listener.fileno(), GLib.IO_IN,
                      lambda _fd, condition: profile.accept_client(listener, condition))
    print("relay ready", flush=True)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
