"""Model the Bluetooth and 802.11 links while exercising the stock v14 software."""
from contextlib import contextmanager, ExitStack
import ctypes as C
import errno
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import tempfile
import time

from verify_identification import TEST_ADDRESS
from verify_identification_response import P, fields, function, trial
from verify_wifi_phone import AccessPoint, connected, quiet, reply_message, request


def management_elements(frame, offset=36):
    elements = {}
    while offset < len(frame):
        kind, size = frame[offset:offset + 2]
        end = offset + size + 2
        if end > len(frame):
            raise ValueError("incomplete management element")
        elements.setdefault(kind, []).append(frame[offset + 2:end])
        offset = end
    return elements


def radio_profile(adapter):
    config = dict(line.split("=", 1) for line in Path("/etc/hostapd/cplay-hostapd.conf").read_text().splitlines()
                  if "=" in line and not line.startswith("#"))
    vendor = bytes.fromhex(config["vendor_elements"])
    ap = AccessPoint(config["ssid"].encode(), b"SyntheticHandoff01", int(config["channel"]))
    complete = function(adapter, "gr86_complete_projection_template", C.c_int, P, C.POINTER(C.c_size_t),
                        C.c_size_t, P, C.c_size_t)
    for kind in ("Beacon", "ProbeRes"):
        original = Path(kind + ".bin").read_bytes()
        frame = C.create_string_buffer(original, len(original) + 128)
        length = C.c_size_t(len(original))
        assert complete(frame, C.byref(length), len(frame), vendor, len(vendor)) == 0
        ies = management_elements(frame.raw[:length.value])
        assert ies[0] == [ap.ssid] and ies[3] == [bytes([ap.channel])]
        assert vendor[2:] in ies[221] and ies[107] == [bytes([0, 10, 1])] and ies[127][0][3] & 128
    return ap


def private_config(text):
    with tempfile.NamedTemporaryFile(mode="w", dir=str(Path.cwd()), delete=False) as output:
        output.write(text)
        return output.name


def start_access_point():
    adapter = C.CDLL("./wifi_reply_send.so")
    ap = radio_profile(adapter)
    format_ap = function(adapter, "gr86_format_csr_ap_config", C.c_int, C.POINTER(AccessPoint),
                         C.c_bool, C.c_uint8, P, C.c_size_t)
    command = C.create_string_buffer(256)
    assert format_ap(C.byref(ap), False, 1, command, len(command)) > 0
    assert command.value == Path("csr-ap-2.bin").read_bytes()
    key = dict(field.split("=", 1) for field in command.value.decode().split(",") if "=" in field)["KEY"]
    config = [line for line in Path("/etc/hostapd/cplay-hostapd.conf").read_text().splitlines()
              if not line.startswith(("wpa_passphrase=", "wpa_psk="))]
    config += ["wpa_psk=" + key, "ctrl_interface=/var/run/hostapd"]
    path = private_config("\n".join(config) + "\n")
    try:
        subprocess.check_call(["hostapd", "-B", path])
        status = subprocess.check_output(["hostapd_cli", "-iwlan0", "status"])
        if b"state=ENABLED" not in status.splitlines():
            raise RuntimeError("simulated infrastructure access point did not enable")
    finally:
        os.unlink(path)


@contextmanager
def associate_station(peer, offered):
    ns = ["nsenter", "--no-fork", "-t", peer, "-m", "-n", "-u", "-r"]
    cli = ns + ["wpa_cli", "-iwlan0"]
    # WPA supplicant derives the station key from the actual decoded iAP2 passphrase.
    password = offered.passphrase.decode("ascii").replace("\\", "\\\\").replace('"', '\\"')
    config = ('ctrl_interface=/var/run/wpa_supplicant\nnetwork={\nssid=%s\n'
              'key_mgmt=WPA-PSK\nproto=RSN\npairwise=CCMP\npsk="%s"\n}\n') % (offered.ssid.hex(), password)
    path = private_config(config)
    proc = None
    try:
        subprocess.check_call(ns + ["ip", "link", "set", "wlan0", "up"])
        proc = subprocess.Popen(ns + ["wpa_supplicant", "-Dnl80211", "-iwlan0", "-c", path])
        deadline = time.monotonic() + 15
        while proc.poll() is None and time.monotonic() < deadline:
            probe = subprocess.Popen(cli + ["status"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            output, _ = probe.communicate(timeout=2)
            state = dict(l.split("=", 1) for l in output.decode().splitlines() if "=" in l)
            if state.get("wpa_state") == "COMPLETED":
                break
            time.sleep(.2)
        else:
            raise RuntimeError("station did not complete WPA2 association")
        assert (state["ssid"].encode(), state["key_mgmt"], state["pairwise_cipher"]) == (offered.ssid, "WPA2-PSK", "CCMP")
        scan = subprocess.check_output(cli + ["bss", state["bssid"]]).decode().splitlines()
        props = dict(l.split("=", 1) for l in scan if "=" in l)
        assert int(props["freq"]) == 2407 + 5 * offered.channel
        vendor = next(line.split("=", 1)[1] for line in Path("/etc/hostapd/cplay-hostapd.conf").read_text().splitlines()
                      if line.startswith("vendor_elements="))
        ies = management_elements(bytes.fromhex(props["ie"]), 0)
        assert bytes.fromhex(vendor)[2:] in ies[221] and bytes([0, 10, 1]) in ies[107] and ies[127][0][3] & 128
        print("radio verified WPA2-PSK/CCMP association and advertised Apple and Interworking elements on channel",
              offered.channel)
        yield
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=5)
        os.unlink(path)


@contextmanager
def bluetooth_channel(addresses):
    # Linux BT_SECURITY_MEDIUM requires link encryption using the paired link key.
    security_option = (274, 4)
    # The firmware's Python omits sockaddr_rc. Use Linux's standard Bluetooth
    # socket ABI for address operations and keep Python's stream I/O and timeouts.
    family, rfcomm = 31, 3
    libc = C.CDLL(None, use_errno=True)
    bind_fd = function(libc, "bind", C.c_int, C.c_int, P, C.c_uint)
    connect_fd = function(libc, "connect", C.c_int, C.c_int, P, C.c_uint)
    accept_fd = function(libc, "accept", C.c_int, C.c_int, P, C.POINTER(C.c_uint))

    def address_bytes(mac, channel):
        return struct.pack("=H6sBx", family, bytes.fromhex(mac.replace(":", ""))[::-1], channel)

    def checked_errno(status):
        if status < 0:
            error = C.get_errno()
            raise OSError(error, os.strerror(error))
        return status

    with ExitStack() as stack:
        listener, station = [stack.enter_context(socket.socket(family, socket.SOCK_STREAM, rfcomm)) for i in range(2)]
        for endpoint, address, channel in ((listener, addresses[0], 18), (station, addresses[1], 0)):
            endpoint.settimeout(6)
            raw = address_bytes(address, channel)
            checked_errno(bind_fd(endpoint.fileno(), raw, len(raw)))
            endpoint.setsockopt(*security_option, bytes([2, 0]))
        listener.listen(1)
        target = address_bytes(addresses[0], 18)
        status = connect_fd(station.fileno(), target, len(target))
        if status < 0 and C.get_errno() == errno.EINPROGRESS:
            if not select.select([], [station], [], 6)[1]:
                raise RuntimeError("Bluetooth connection timed out")
            error = station.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if error:
                raise OSError(error, os.strerror(error))
        else:
            checked_errno(status)
        if not select.select([listener], [], [], 6)[0]:
            raise RuntimeError("receiver did not accept the paired Bluetooth connection")
        remote = C.create_string_buffer(len(target))
        size = C.c_uint(len(remote))
        fd = checked_errno(accept_fd(listener.fileno(), remote, C.byref(size)))
        receiver = stack.enter_context(socket.socket(family, socket.SOCK_STREAM, rfcomm, fileno=fd))
        receiver.settimeout(6)
        assert remote.raw[2:8] == address_bytes(addresses[1], 0)[2:8]
        for index, endpoint in enumerate((receiver, station)):
            level, key_size = endpoint.getsockopt(*security_option, 2)
            # Some kernels leave key_size unset on RFCOMM sockets. Verify the
            # live ACL encryption flag at each controller independently.
            links = subprocess.check_output(["hcitool", "-i", "hci" + str(index), "con"]).decode().splitlines()
            active = [line for line in links if addresses[1 - index] in line and "ACL" in line.split()]
            if level < 2 or (key_size and key_size < 7) or len(active) != 1 or "ENCRYPT" not in active[0].split():
                raise RuntimeError("unexpected virtual controller security state: level {}, key size {}, links {}".format(
                    level, key_size, active))
        yield station, receiver


def transfer(sender, receiver, payload):
    sender.sendall(payload)
    packet = bytearray()
    while len(packet) < len(payload):
        fragment = receiver.recv(len(payload) - len(packet))
        if not fragment:
            raise RuntimeError("Bluetooth control link closed")
        packet.extend(fragment)
    return bytes(packet)


@contextmanager
def authorize_handoff(path, bt_addresses=None):
    adapter = C.CDLL(path)
    publish = function(adapter, "gr86_publish_wireless_identification", C.c_int, P, P, C.c_uint16)
    accessory_address = bytes.fromhex(bt_addresses[0].replace(":", "")) if bt_addresses else TEST_ADDRESS
    trial("baseline", False, publish, accessory_address)
    ap = radio_profile(adapter)
    expected = Path("csr-ap-2.bin").read_bytes()  # accepted by the original CSR driver parser
    format_ap = function(adapter, "gr86_format_csr_ap_config", C.c_int, C.POINTER(AccessPoint),
                         C.c_bool, C.c_uint8, P, C.c_size_t)
    update = function(adapter, "gr86_update_wifi_phone", C.c_int, P, C.c_bool, C.POINTER(AccessPoint))
    local, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    service = C.c_int(local.fileno())
    with local, peer, connected(adapter, service, peer, 101, (), ()) as device, ExitStack() as stack:
        peer.settimeout(2)
        link = stack.enter_context(bluetooth_channel(bt_addresses)) if bt_addresses else None
        query = struct.pack(">2sHH", b"@@", 6, 0x5702)
        request(service, peer, 101, transfer(*link, query) if link else query)
        quiet(peer)
        assert update(device, True, None) == 0
        request(service, peer, 101, transfer(*link, query) if link else query)
        quiet(peer)
        assert update(device, True, C.byref(ap)) == 0
        payload = reply_message(peer, 101)
        if link:
            payload = transfer(link[1], link[0], payload)
        received = fields(payload[6:])
        ssid, password = received[1][0], received[2][0]
        assert ssid.endswith(b"\0") and password.endswith(b"\0") and received[3] == [b"\x02"]
        offered = AccessPoint(ssid[:-1], password[:-1], received[4][0][0])
        command = C.create_string_buffer(256)
        assert format_ap(C.byref(offered), False, 1, command, len(command)) == len(expected)
        if command.value != expected:
            raise RuntimeError("peer refused to join: iAP2 offer differs from the radio configuration")
        print("phone verified identification and Wi-Fi reply match the CSR profile and both AP frames")
        try:
            yield offered, link
        finally:
            assert update(device, False, None) == 0


if __name__ == "__main__" and sys.argv[1:] == ["start-ap"]:
    start_access_point()
