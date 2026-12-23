"""Run inside the original US v14 guest. Only generated Wi-Fi credentials enter the test."""
import binascii
import ctypes as C
import errno
import hashlib
import os
import struct
from pathlib import Path


def fields(packet):
    result = {}
    position = 0
    while position < len(packet):
        length, identifier = struct.unpack_from(">HH", packet, position)
        if length < 4 or position + length > len(packet) or identifier in result:
            raise ValueError("invalid or duplicate parameter")
        result[identifier] = packet[position + 4:position + length]
        position += length
    return result


def verify_templates(adapter):
    complete = adapter.gr86_complete_projection_template
    complete.argtypes = [C.c_void_p, C.POINTER(C.c_size_t), C.c_size_t, C.c_void_p, C.c_size_t]
    complete.restype = C.c_int
    config = Path("/etc/hostapd/cplay-hostapd.conf").read_text().splitlines()
    vendor = bytes.fromhex(next(line.split("=", 1)[1] for line in config if line.startswith("vendor_elements=")))
    ext = bytes([127, 4, 0, 0, 0, 128])
    venue = bytes([107, 3, 0, 10, 1])
    for kind in ["Beacon", "ProbeRes"]:
        baseline = Path(kind + ".bin").read_bytes()
        if not baseline.endswith(vendor):
            raise RuntimeError("CSR fixture missing the factory vendor element")
        prefix = baseline[:-len(vendor)]

        def check(original, expected, status=0, capacity=512):
            data = C.create_string_buffer(512)
            C.memmove(data, original, len(original))
            length = C.c_size_t(len(original))
            result = complete(data, C.byref(length), capacity, vendor, len(vendor))
            if result != status or length.value != len(expected) or data.raw[:length.value] != expected:
                raise RuntimeError("{} template check failed, status {}".format(kind, result))

        projected = prefix + ext + venue + vendor
        check(baseline, projected)
        check(prefix, projected)
        check(projected, projected)
        check(baseline, baseline, -errno.ENOSPC, len(projected) - 1)
        short_ext = bytes([127, 2, 0x11, 0x22])
        unrelated = bytes([221, 4, 0x00, 0x50, 0xf2, 0x02])
        original = prefix + short_ext + unrelated
        check(original, prefix + bytes([127, 4, 0x11, 0x22, 0, 128]) + venue + unrelated + vendor)
        # Include a pre-existing Extended Capabilities IE beyond the first vendor IE.
        original = baseline + short_ext
        check(original, prefix + venue + vendor + bytes([127, 4, 0x11, 0x22, 0, 128]))
        hessid = bytes([107, 9, 0, 10, 1, 2, 0, 0, 0, 0, 3])
        check(prefix + hessid, prefix + hessid + ext + vendor)
        conflicting = prefix + bytes([107, 3, 0, 10, 2])
        check(conflicting, conflicting, -errno.EEXIST)
        conflicting = baseline[:-1] + bytes([baseline[-1] ^ 1])
        check(conflicting, conflicting, -errno.EEXIST)
        truncated = baseline[:-1]
        check(truncated, truncated, -errno.EINVAL)
        print("factory {} template completed: {} bytes, Apple IE preserved, Interworking bit and venue verified"
              .format(kind, len(projected)))


def main():
    session_path = Path("/lib64/libipod-iap2-session.so")
    expected = "3924544edf5f054c824a9502435800c3cd9f088e445b9ec6f59c931850b4f501"
    if hashlib.sha256(session_path.read_bytes()).hexdigest() != expected:
        raise RuntimeError("unexpected iAP2 session library")

    factory = C.CDLL("/lib64/libcarplay-test-iap2-session.so", mode=C.RTLD_GLOBAL)
    factory.ExtractParameters.argtypes = [C.c_void_p, C.POINTER(C.c_int32)]
    factory.ExtractParameters.restype = C.c_bool
    parsed = C.create_string_buffer(2048)
    security = C.c_int32()
    if not factory.ExtractParameters(parsed, C.byref(security)) or security.value != 2:
        raise RuntimeError("factory Wi-Fi profile did not parse as WPA2")
    if C.c_uint32.from_buffer(parsed, 100).value != 6:
        raise RuntimeError("unexpected factory Wi-Fi channel")

    reply = C.CDLL("./wifi_reply.so")
    encode = reply.gr86_bench_encode
    encode.argtypes = [C.c_char_p, C.c_char_p, C.c_uint, C.c_void_p, C.c_size_t]
    encode.restype = C.c_int
    adapter = C.CDLL("./wifi_reply_send.so")
    send = adapter.gr86_send_wifi_reply
    send.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, C.c_uint]
    send.restype = C.c_int
    data = C.create_string_buffer(256)
    for ssid, pass_length, channel in [(b"G", 8, 1), (b"GR86 bench", 32, 6), (b"S" * 32, 63, 11)]:
        password = binascii.hexlify(os.urandom(32))[:pass_length]
        count = encode(ssid, password, channel, data, len(data))
        if count <= 0:
            raise RuntimeError("factory encoding failed with status {}".format(count))
        actual = fields(data.raw[:count])
        expected_fields = {1: ssid + b"\0", 2: password + b"\0",
                           3: bytes([security.value]), 4: bytes([channel])}
        if actual != expected_fields:
            sizes = {identifier: len(value) for identifier, value in actual.items()}
            raise RuntimeError("encoded field mismatch, lengths {}".format(sizes))
        if encode(ssid, password, channel, data, count - 1) != -errno.ENOSPC:
            raise RuntimeError("short buffer accepted")
        print("factory codec verified ssid_bytes={} passphrase_bytes={} channel={} encoded_bytes={}"
              .format(len(ssid), pass_length, channel, count))
    for ssid, password, ch in [(None, b"A" * 8, 1), (b"", b"A" * 8, 1),
                               (b"S" * 33, b"A" * 8, 6), (b"S", None, 6),
                               (b"S", b"A" * 7, 6), (b"S", b"A" * 64, 6),
                               (b"S", b"A" * 7 + b"\n", 6), (b"S", b"A" * 8, 0),
                               (b"S", b"A" * 8, 12)]:
        if encode(ssid, password, ch, data, len(data)) != -errno.EINVAL:
            raise RuntimeError("invalid configuration accepted")
    if send(None, b"S", b"A" * 8, 6) != -errno.EINVAL:
        raise RuntimeError("missing session accepted")
    verify_templates(adapter)
    print("GR86_WIFI_REPLY_VERIFIED")


if __name__ == "__main__":
    main()
