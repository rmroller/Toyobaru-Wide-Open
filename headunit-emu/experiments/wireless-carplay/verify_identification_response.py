"""Exercise the stock discovery IPC and identification encoder inside the v14 VM."""
import ctypes as C
import errno
import hashlib
from pathlib import Path
import socket
import struct
import sys

from verify_identification import TEST_ADDRESS


P = C.c_void_p
FACTORY = C.CDLL("/lib64/libcarplay-test-iap2-session.so", mode=C.RTLD_GLOBAL)
INTERFACE = C.CDLL("/lib64/libipod-iap2-interface.so")
SESSION = C.CDLL("/lib64/libipod-iap2-session.so")


def function(library, name, result, *arguments):
    fn = getattr(library, name)
    fn.restype = result
    fn.argtypes = arguments
    return fn


def check(status, what):
    if status < 0:
        raise RuntimeError("{} returned {}".format(what, status))


def stock_lists(eap):
    player = Path("/bin/iPodPlayerCore.out").read_bytes()
    if hashlib.sha256(player).hexdigest() != "67f05f38f37380ebf78b93e87590fbf1a5a9e86e5a63069ecb8d587705c30dec":
        raise RuntimeError("unexpected iPod player build")
    # Player selector 2 maps to iAP2 transport 4 and has two receive lists.
    received = struct.unpack_from("<6H", player, 0x9f410) if eap else struct.unpack_from("<4H", player, 0x9f420)
    return struct.unpack_from("<3H", player, 0x9f430), received


def discovery_records(params, publish=None, component_id=0x0300):
    discover = function(INTERFACE, "iAP2ServiceDeviceDiscovered", C.c_int, P, P)
    tx, rx = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with tx, rx:
        fd = C.c_int(tx.fileno())
        rx.settimeout(2)
        status = publish(C.byref(fd), params, component_id) if publish else discover(C.byref(fd), params)
        check(status, "discover")
        records = []
        while True:
            packet = rx.recv(65535)
            kind = struct.unpack_from("<I", packet)[0]
            if kind == 0x94:
                return records
            records.append((kind, packet))


ACCESSORY_RECEIVERS = {
    0x83: "recvAccessoryIdentification", 0x84: "recvMessageSentByApplication",
    0x85: "recvCallbacksExpectedFromDevice", 0x86: "recvSupportedLanguages",
    0x87: "recvSupportediOSAppInfo", 0x88: "recvSupportedAudioRates",
    0x8b: "recvBluetoothTransport", 0x8c: "recvWirelessCarPlayTransport",
    0x8d: "recvUSBHIDInformation", 0x8e: "recvUSBHostHIDInformation",
    0x8f: "recvBluetoothHIDInformation", 0x90: "recvVehicleInformation",
    0x91: "recvRouteGuidanceDisplay", 0x92: "recvVehicleStatus", 0x93: "recvLocationInformation",
}


def encode(params, records):
    config = C.create_string_buffer(0x90)
    info = C.create_string_buffer(0x140)
    for kind, packet in records:
        if kind == 0x82:
            name, destination = "recvAccessoryConfiguration", config
        else:
            name, destination = ACCESSORY_RECEIVERS[kind], info
        receive = function(INTERFACE, name, C.c_int, P, P)
        check(receive(C.create_string_buffer(packet), destination), name)
    P.from_buffer(params, 0x110).value = C.addressof(config)
    P.from_buffer(params, 0x118).value = C.addressof(info)
    initialize = function(INTERFACE, "iAP2InitDeviceStructureService", P, P)
    device = initialize(params)
    if not device:
        raise RuntimeError("service could not initialize the fixture device")
    try:
        return encode_device(device)
    finally:
        deinitialize = function(INTERFACE, "iAP2DeInitDeviceStructure", None, P)
        deinitialize(device)


def encode_device(device):
    response = C.create_string_buffer(0x1b0)
    generate = function(SESSION, "iAP2GenerateiAP2StartIdentificationResponse", C.c_int, P, P)
    check(generate(device, response), "generate")
    size = C.c_uint16()
    length = function(SESSION, "iAP2CalcLengthiAP2IdentificationInformationParameter", C.c_int, P, P)
    check(length(response, C.byref(size)), "length")
    if not size.value:
        raise ValueError("empty identification response")
    output = C.create_string_buffer(size.value)
    written = C.c_uint16()
    fill = function(SESSION, "iAP2FillMsgBufiAP2IdentificationInformationParameter", C.c_int, P, P, P)
    check(fill(output, response, C.byref(written)), "encode")
    if written.value != size.value:
        raise ValueError("identification length mismatch")
    return output.raw


def fields(packet):
    offset = 0
    result = {}
    while offset < len(packet):
        size, key = struct.unpack_from(">HH", packet, offset)
        if size < 4 or size > len(packet) - offset:
            raise ValueError("invalid identification field length")
        result.setdefault(key, []).append(packet[offset + 4:offset + size])
        offset += size
    return result


def trial(profile, eap, publish=None, accessory_address=TEST_ADDRESS):
    params = C.create_string_buffer(0x500)
    build = function(FACTORY, "iap2u_InitParameter_Init", None, *([P] * 6 + [C.c_uint64, C.c_int, C.c_char_p]))
    build(params, None, None, None, None, None, int.from_bytes(accessory_address, "little"), 4, b"GR86Bench")
    config = P.from_buffer(params, 0x110).value
    info = P.from_buffer(params, 0x118).value
    # The factory session's Start method supplies the transport selector after the builder.
    C.c_uint32.from_address(config + 8).value = 4
    sent, received = stock_lists(eap)
    if profile == "configured":
        sent += (0x5703,)
        received += (0x5702, 0x4e0d)
    else:
        P.from_address(info + 0x118).value = None
        C.c_uint16.from_address(info + 0x120).value = 0
        if profile == "partial":
            received += (0x5702,)
    arrays = []
    for offset, values in ((0x30, sent), (0x40, received)):
        data = (C.c_uint16 * len(values))(*values)
        arrays.append(data)
        P.from_address(info + offset).value = C.addressof(data)
        C.c_uint16.from_address(info + offset + 8).value = C.sizeof(data)
    original = C.string_at(info, 0x140)
    records = discovery_records(params, publish, 0x0777 if profile == "configured" else 0x0300)
    if original != C.string_at(info, 0x140) or [tuple(a) for a in arrays] != [sent, received]:
        raise RuntimeError("publisher modified caller-owned profile")
    wireless = profile == "configured" or publish is not None
    if wireless:
        baseline_sent, baseline_received = stock_lists(eap)
        sent = baseline_sent + (0x5703,)
        received = baseline_received + (0x5702, 0x4e0d)
    kinds = [kind for kind, packet in records]
    if kinds.count(0x8b) != 1 or kinds.count(0x8c) != int(wireless):
        raise ValueError("unexpected transport records {!r}".format(kinds))
    packet = encode(params, records)
    decoded = fields(packet)
    for key, expected in ((6, sent), (7, received)):
        raw, = decoded[key]
        actual = struct.unpack(">{}H".format(len(raw) // 2), raw)
        if actual != expected:
            raise ValueError("field {} expected {!r}, got {!r}".format(key, expected, actual))
    if 17 not in decoded or (24 in decoded) != wireless:
        raise ValueError("unexpected transport fields {!r}".format(sorted(decoded)))
    if wireless:
        expected_component = {0: [b"\x03\x00"], 1: [b"Wireless CarPlay Transport\x00"], 2: [b""], 4: [b""]}
        if fields(decoded[24][0]) != expected_component:
            raise ValueError("wireless component differs from factory mode 4")
    return decoded, len(records), len(packet)


def invalid_profiles(publish):
    fd = C.c_int(-1)
    params = C.create_string_buffer(0x148)
    config = C.create_string_buffer(0x90)
    info = C.create_string_buffer(0x140)
    P.from_buffer(params, 0x110).value = C.addressof(config)
    P.from_buffer(params, 0x118).value = C.addressof(info)
    for mode, bt_count, size, expected in ((5, 1, 0, errno.EINVAL), (4, 0, 0, errno.EINVAL),
                                           (4, 1, 3, errno.EINVAL), (4, 1, 32768, errno.EOVERFLOW)):
        C.c_uint32.from_buffer(config, 8).value = mode
        P.from_buffer(info, 0x108).value = C.addressof(config)
        C.c_uint16.from_buffer(info, 0x110).value = bt_count
        P.from_buffer(info, 0x30).value = C.addressof(config)
        C.c_uint16.from_buffer(info, 0x38).value = size
        if publish(C.byref(fd), params, 0x0300) != -expected:
            raise RuntimeError("invalid profile was not rejected")


def main(adapter_path):
    adapter = C.CDLL(adapter_path)
    publish = function(adapter, "gr86_publish_wireless_identification", C.c_int, P, P, C.c_uint16)
    invalid_profiles(publish)
    for eap in (False, True):
        baseline, before_records, before_size = trial("baseline", eap)
        reference, after_records, after_size = trial("configured", eap)
        for profile in ("baseline", "partial", "configured"):
            decoded, records, size = trial(profile, eap, publish)
            if decoded != reference or records != after_records or size != after_size:
                raise RuntimeError("published identification differs from factory reference")
        other_fields = {k: v for k, v in reference.items() if k not in (6, 7, 24)}
        if other_fields != {k: v for k, v in baseline.items() if k not in (6, 7, 24)}:
            raise RuntimeError("unrelated identification fields changed")
        print("identification verified EAP list={} records {} to {}, payload {} to {} bytes".format(
            eap, before_records, after_records, before_size, after_size))
    print("GR86_IDENTIFICATION_RESPONSE_VERIFIED")


if __name__ == "__main__":
    main(sys.argv[1])
