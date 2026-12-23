"""Register the stock iAP2 service record through the stock BlueZ and browse it from the peer.

The ServiceRecord template below is copied verbatim from the stock
lib64/libcarplay-test-iap2-session.so (file offsets 0x17370-0x182f8, including the
%s UUID slot and the %02x RFCOMM channel slot) with whitespace normalized. The
Apple 128-bit UUID and the channel match the same library (0x18348) and the
existing handoff bench (RFCOMM channel 18).
"""
from pathlib import Path
import subprocess
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop

from pair_radio import pair

STOCK_RECORD = ('<?xml version="1.0" encoding="UTF-8" ?><record>'
                '<attribute id="0x0001"><sequence><uuid value="%s" /></sequence></attribute>'
                '<attribute id="0x0002"><uint32 value="0x00000000" /></attribute>'
                '<attribute id="0x0004"><sequence><sequence><uuid value="0x0100" /></sequence>'
                '<sequence><uuid value="0x0003" /><uint8 value="0x%02x" /></sequence></sequence></attribute>'
                '<attribute id="0x0005"><sequence><uuid value="0x1002" /></sequence></attribute>'
                '<attribute id="0x0006"><sequence><uint16 value="0x656e" /><uint16 value="0x006a" />'
                '<uint16 value="0x0100" /><uint16 value="0x6672" /><uint16 value="0x006a" />'
                '<uint16 value="0x0110" /><uint16 value="0x6465" /><uint16 value="0x006a" />'
                '<uint16 value="0x0120" /><uint16 value="0x6a61" /><uint16 value="0x006a" />'
                '<uint16 value="0x0130" /></sequence></attribute>'
                '<attribute id="0x0008"><uint8 value="0xff" /></attribute>'
                '<attribute id="0x0009"><sequence><sequence><uuid value="0x1101" />'
                '<uint16 value="0x0100" /></sequence></sequence></attribute>'
                '<attribute id="0x0100"><text value="Wireless iAP" /></attribute></record>')
APPLE_UUID = "2d8d2466-e14d-451c-88bc-7301abea291a"
CHANNEL = 18


class Profile(dbus.service.Object):
    @dbus.service.method("org.bluez.Profile1", in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method("org.bluez.Profile1", in_signature="oha{sv}", out_signature="")
    def NewConnection(self, device, fd, properties):
        pass

    @dbus.service.method("org.bluez.Profile1", in_signature="o", out_signature="")
    def RequestDisconnection(self, device):
        pass


def browse(adapter_index, address):
    output = subprocess.check_output(["sdptool", "-i", "hci%d" % adapter_index, "browse", address],
                                     stderr=subprocess.STDOUT).decode(errors="replace")
    assert "Wireless iAP" in output, "stock service name missing from peer SDP browse"
    assert APPLE_UUID in output, "Apple iAP2 UUID missing from peer SDP browse"
    assert "Channel: %d" % CHANNEL in output, "RFCOMM channel missing from peer SDP browse"
    return output


def main():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    profile_path = "/org/bluez/iapbt"
    profile = Profile(bus, profile_path)
    manager = dbus.Interface(bus.get_object("org.bluez", "/org/bluez"),
                             "org.bluez.ProfileManager1")
    record = STOCK_RECORD % (APPLE_UUID, CHANNEL)
    manager.RegisterProfile(profile_path, APPLE_UUID,
                            {"ServiceRecord": record, "Role": "server",
                             "RequireAuthentication": False, "RequireAuthorization": False})
    pair()
    addresses = Path("bluetooth-addresses").read_text().splitlines()
    for attempt in range(10):
        try:
            output = browse(1, addresses[0])
            break
        except subprocess.CalledProcessError as error:
            if attempt == 9:
                raise RuntimeError("peer SDP browse failed: " + error.output.decode(errors="replace"))
            time.sleep(1)
    profile.remove_from_connection()
    print("radio verified stock iAP2 SDP record registers on stock BlueZ and browses from the peer:")
    for line in output.splitlines():
        if any(key in line for key in ("Service Name", "Service Class", "Service RecHandle",
                                       APPLE_UUID, "Channel", "Protocol")):
            print("  " + line)
    print("GR86_SDP_RECORD_VERIFIED")


if __name__ == "__main__":
    main()
