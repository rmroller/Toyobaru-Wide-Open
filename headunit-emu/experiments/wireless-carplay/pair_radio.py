"""Pair the two disposable BlueZ controllers using the normal Agent1 interface."""
from pathlib import Path
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib


def pair():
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

    class Agent(dbus.service.Object):
        def allow(self, device):
            if str(device) not in devices:
                raise dbus.exceptions.DBusException("Unrecognized bench device", name="org.bluez.Error.Rejected")

        @dbus.service.method("org.bluez.Agent1", in_signature="o", out_signature="")
        def RequestAuthorization(self, device):
            self.allow(device)

        @dbus.service.method("org.bluez.Agent1", in_signature="ou", out_signature="")
        def RequestConfirmation(self, device, passkey):
            self.allow(device)

        @dbus.service.method("org.bluez.Agent1", in_signature="os", out_signature="")
        def AuthorizeService(self, device, uuid):
            self.allow(device)

        @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
        def Release(self):
            pass

        @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
        def Cancel(self):
            pass

    agent_path = "/gr86/bench/agent"
    agent = Agent(bus, agent_path)
    agents = dbus.Interface(get("/org/bluez"), "org.bluez.AgentManager1")
    agents.RegisterAgent(agent_path, "NoInputNoOutput")
    agents.RequestDefaultAgent(agent_path)
    for p in adapters:
        props = dbus.Interface(get(p), "org.freedesktop.DBus.Properties")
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
    agents.UnregisterAgent(agent_path)
    agent.remove_from_connection()
    Path("bluetooth-addresses").write_text("\n".join(addresses))
    print("radio verified BlueZ pairing on both simulated controllers")


if __name__ == "__main__":
    pair()
