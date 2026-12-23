"""Answer the 0x5702 WiFi-configuration request with the real steps 1-7 AP profile in the VM."""
import ctypes as C
import hashlib
import re
import socket
import sys
from pathlib import Path

from verify_identification_response import P
from verify_wifi_phone import AccessPoint, connected, fields, function, reply_message, request


def profile(path):
    pairs = re.findall(r'"(\w+)":\s*(?:"([^"]*)"|(\d+))', Path(path).read_text())
    return {name: text or int(number) for name, text, number in pairs}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(adapter_path, profile_path, cfg_path):
    data = profile(profile_path)
    print("credential verified ap-profile.json sha256 " + digest(profile_path))
    print("credential verified ap-cfg.txt sha256 " + digest(cfg_path))
    ap = AccessPoint(data["ssid"].encode(), data["passphrase"].encode(), data["channel"])
    adapter = C.CDLL(adapter_path)

    format_ap = function(adapter, "gr86_format_csr_ap_config", C.c_int, C.POINTER(AccessPoint),
                         C.c_bool, C.c_uint8, P, C.c_size_t)
    expected = Path(cfg_path).read_bytes()
    assert expected.endswith(b"\n")
    body = expected[:-1]
    out = C.create_string_buffer(len(body) + 1)
    assert format_ap(C.byref(ap), bool(data["preamble"]), data["max_clients"], out, len(out)) == len(body)
    assert out.value == body
    print("credential verified AP_CFG formatter output equals ap-cfg.txt byte-for-byte")

    update = function(adapter, "gr86_update_wifi_phone", C.c_int, P, C.c_bool, C.POINTER(AccessPoint))
    local, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with local, peer:
        peer.settimeout(2)
        service = C.c_int(local.fileno())
        with connected(adapter, service, peer, 101, (), ()) as device:
            assert update(device, True, C.byref(ap)) == 0
            request(service, peer, 101)
            payload = reply_message(peer, 101)
            assert fields(payload[6:]) == {1: [ap.ssid + b"\0"], 2: [ap.passphrase + b"\0"],
                                           3: [b"\x02"], 4: [bytes([ap.channel])]}
    print("credential verified the 0x5703 reply fields equal the AP profile byte-for-byte "
          "(reply sha256 " + hashlib.sha256(payload).hexdigest() + ")")
    print("GR86_AP_CREDENTIAL_VERIFIED")


if __name__ == "__main__":
    main(*sys.argv[1:])
