"""Run the Bluetooth phone client against stock iAP2 event dispatch in the VM."""
from contextlib import contextmanager
import ctypes as C
import errno
from pathlib import Path
import select
import socket
import struct
import sys

from verify_identification_response import INTERFACE, P, fields, function


class AccessPoint(C.Structure):
    _fields_ = [("ssid", C.c_char * 33), ("passphrase", C.c_char * 64), ("channel", C.c_uint)]


def quiet(peer):
    if select.select([peer], [], [], 0)[0]:
        raise AssertionError("unexpected outgoing service record")


def codes(packet, offset):
    size, = struct.unpack_from("<H", packet, offset)
    values = struct.unpack_from("<{}H".format(size // 2), packet, offset + 2)
    return values, offset + size + 2


def verify_registration(peer, device_id, sent, received):
    packet = peer.recv(1024)
    assert struct.unpack_from("<4I", packet) == (0x97, device_id, len(packet), 0)
    send_codes, offset = codes(packet, 16)
    receive_codes, end = codes(packet, offset)
    assert end == len(packet) and send_codes == sent and receive_codes == received


def reply_message(peer, device_id):
    packet = peer.recv(1024)
    kind, recipient, _, session, length = struct.unpack_from("<5I", packet)
    assert (kind, recipient, session, length) == (0x99, device_id, 0, len(packet) - 20)
    payload = packet[20:]
    assert struct.unpack_from(">2sHH", payload) == (b"@@", len(payload), 0x5703)
    quiet(peer)
    return payload


def read_reply(peer, device_id):
    return fields(reply_message(peer, device_id)[6:])


def check_reply(peer, device_id, ap):
    assert read_reply(peer, device_id) == {1: [ap.ssid + b"\0"], 2: [ap.passphrase + b"\0"],
                                           3: [b"\x02"], 4: [bytes([ap.channel])]}


def request(service, peer, device_id, message=None):
    # Normal service-to-client control-session event with an empty 0x5702 request.
    if message is None:
        message = struct.pack(">2sHH", b"@@", 6, 0x5702)
    peer.sendall(struct.pack("<5I", 3, device_id, len(message) + 20, 0, len(message)) + message)
    handle = function(INTERFACE, "iAP2ServiceHandleEvents", C.c_int, P)
    assert handle(C.byref(service)) >= 0


def verify_ap_config(adapter):
    format_ap = function(adapter, "gr86_format_csr_ap_config", C.c_int, C.POINTER(AccessPoint),
                         C.c_bool, C.c_uint8, P, C.c_size_t)
    for index, (profile, preamble, clients) in enumerate((
            (AccessPoint(b"IEEE", b"password", 1), False, 1),
            (AccessPoint(b"G" * 32, b"P" * 63, 11), True, 2))):
        # Exact bytes that the archived driver's SoftAP parser accepted on the host.
        expected = Path("csr-ap-%d.bin" % index).read_bytes()
        out = C.create_string_buffer(len(expected) + 1)
        assert format_ap(C.byref(profile), preamble, clients, out, len(out)) == len(expected)
        assert out.value == expected
        assert format_ap(C.byref(profile), preamble, clients, out, len(out) - 1) == -errno.ENOSPC
        assert out.value == b""
    for ssid in (b"unencodable,name", b"unencodable=name"):
        profile = AccessPoint(ssid, b"password", 6)
        assert format_ap(C.byref(profile), False, 1, out, len(out)) == -errno.EINVAL
        assert not out.value
    print("phone verified firmware WPA2 profile formatter against both stock CSR parser fixtures")


@contextmanager
def connected(adapter, service, peer, device_id, sent, received):
    create = function(adapter, "gr86_create_wifi_phone_device", P, P, C.c_uint32, P)
    connect = function(adapter, "gr86_connect_wifi_phone", C.c_int, P, P)
    destroy = function(adapter, "gr86_destroy_wifi_phone_device", None, P)
    disconnect = function(INTERFACE, "iAP2ServiceDisconnectDevice", C.c_int, P, C.c_uint32)
    params, info = C.create_string_buffer(0x148), C.create_string_buffer(0x140)
    callbacks, stack = C.create_string_buffer(0x168), C.create_string_buffer(0x30)
    token = C.c_uint32(device_id)
    P.from_buffer(params, 0x108).value = C.addressof(token)
    P.from_buffer(params, 0x118).value = C.addressof(info)
    P.from_buffer(params, 0x120).value = C.addressof(callbacks)
    P.from_buffer(params, 0x128).value = C.addressof(stack)
    # A neighboring factory callback and the original callback context must survive.
    marker = C.CFUNCTYPE(C.c_int, P, P, P)(lambda device, update, context: 0)
    P.from_buffer(callbacks, 0xb8).value = C.cast(marker, P).value
    storage = []
    for values, offset in ((sent, 0x30), (received, 0x40)):
        if values:
            data = (C.c_uint16 * len(values))(*values)
            storage.append(data)
            P.from_buffer(info, offset).value = C.addressof(data)
            C.c_uint16.from_buffer(info, offset + 8).value = C.sizeof(data)
    original = info.raw, params.raw, callbacks.raw
    device = create(C.byref(service), device_id, params)
    assert device and not create(C.byref(service), device_id, params)
    registered = False
    try:
        native_callbacks = C.string_at(device + 0x328, 0x168)
        assert native_callbacks[:0x158] == callbacks.raw[:0x158]
        assert native_callbacks[0x160:] == callbacks.raw[0x160:] and any(native_callbacks[0x158:0x160])
        assert P.from_address(device).value == C.addressof(token)
        fd, service.value = service.value, -1
        try:
            assert connect(device, params) == -errno.ENOTCONN
            quiet(peer)
        finally:
            service.value = fd
        assert connect(device, params) == 0
        registered = True
        verify_registration(peer, device_id, sent + tuple(v for v in (0x5703,) if v not in sent),
                            received + tuple(v for v in (0x5702, 0x4e0d) if v not in received))
        assert connect(device, params) == 0
        quiet(peer)
        assert original == (info.raw, params.raw, callbacks.raw)
        yield device
    finally:
        if registered:
            assert disconnect(C.byref(service), device_id) >= 0
            assert peer.recv(1024) == struct.pack("<3I", 0x98, device_id, 0)
        destroy(device)


def main(path):
    adapter = C.CDLL(path)
    verify_ap_config(adapter)
    update = function(adapter, "gr86_update_wifi_phone", C.c_int, P, C.c_bool, C.POINTER(AccessPoint))
    first_ap = AccessPoint(b"GR86-Lab-A", b"SyntheticPasswordA", 6)
    next_ap = AccessPoint(b"GR86-Lab-B", b"SyntheticPasswordB", 11)
    local, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with local, peer:
        peer.settimeout(2)
        service = C.c_int(local.fileno())
        with connected(adapter, service, peer, 101, (), ()) as first:
            with connected(adapter, service, peer, 202, (0x4e01, 0x5703), (0x5702,)) as second:
                request(service, peer, 101)
                quiet(peer)
                assert update(first, True, C.byref(first_ap)) == 0
                quiet(peer)
                request(service, peer, 101)
                check_reply(peer, 101, first_ap)
                assert update(second, True, None) == 0
                request(service, peer, 202)
                request(service, peer, 202)
                quiet(peer)
                service.value = -1
                try:
                    assert update(second, True, C.byref(next_ap)) == -errno.ENOTCONN
                    quiet(peer)
                finally:
                    service.value = local.fileno()
                assert update(second, True, C.byref(next_ap)) == 0
                check_reply(peer, 202, next_ap)
                request(service, peer, 101)
                check_reply(peer, 101, first_ap)
                print("phone verified two device registrations, stock event dispatch and device-specific 0x5703 replies")

                invalid_ap = AccessPoint(b"GR86-Lab", b"short", 6)
                assert update(first, True, C.byref(invalid_ap)) == -errno.EINVAL
                request(service, peer, 101)
                quiet(peer)
                assert update(first, False, None) == 0
                assert update(first, True, C.byref(next_ap)) == 0
                quiet(peer)
                request(service, peer, 101)
                check_reply(peer, 101, next_ap)
                print("phone verified delayed AP readiness, credential replacement and cancellation on consent withdrawal")
            assert update(second, True, C.byref(first_ap)) == -errno.ENODEV
        with connected(adapter, service, peer, 101, (), ()) as returning:
            request(service, peer, 101)
            quiet(peer)
            assert update(returning, True, C.byref(first_ap)) == 0
            quiet(peer)
            request(service, peer, 101)
            check_reply(peer, 101, first_ap)
            print("phone verified fresh consent and AP state after reconnect")
    print("GR86_WIFI_PHONE_VERIFIED")


if __name__ == "__main__":
    main(sys.argv[1])
