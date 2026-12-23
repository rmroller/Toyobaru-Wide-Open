"""Drive the deployable 0x5703 answerer binary end-to-end in the v14 guest.

Plays the iap2_service role on /tmp/iAP2_Server (SOCK_SEQPACKET, 5-I client
protocol per verify_wifi_phone.py), launches the native gr86_ap_answerer
against a synthetic profile file, and asserts: the 0x81 hello, the device
registration (0x5703 sent / 0x5702+0x4e0d received), the 0x5703 reply fields
equal the profile, a G86W update via the real gr86_ap_profile_push tool makes
the next reply carry the regenerated profile, and a repeat push is rejected
as stale. Guest verifier for run_answerer_bench.py.
"""
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from verify_wifi_phone import fields, reply_message, verify_registration

SOCK = "/tmp/iAP2_Server"
PROFILE = "answerer-profile.json"
DEVICE_ID = 101


def write_profile(ssid, passphrase, channel):
    Path(PROFILE).write_text('{\n  "ssid": "%s",\n  "passphrase": "%s",\n'
                             '  "channel": %d,\n  "preamble": 0,\n  "max_clients": 2\n}\n'
                             % (ssid.decode(), passphrase.decode(), channel))
    # Distinct mtimes keep generations ordered even within one epoch second.
    now = time.time()
    os.utime(PROFILE, (now, now))


def request(peer, device_id):
    message = struct.pack(">2sHH", b"@@", 6, 0x5702)
    peer.sendall(struct.pack("<5I", 3, device_id, len(message) + 20, 0, len(message)) + message)


def check_reply(peer, device_id, ap):
    payload = reply_message(peer, device_id)
    actual = fields(payload[6:])
    expected = {1: [ap[0] + b"\0"], 2: [ap[1] + b"\0"], 3: [b"\x02"], 4: [bytes([ap[2]])]}
    if actual != expected:
        raise AssertionError("reply fields %r != expected %r" % (actual, expected))


def main():
    ap_a = (b"GR86-Lab-AnswererA", b"SyntheticPassA", 6)
    ap_b = (b"GR86-Lab-AnswererB", b"SyntheticPassB", 11)
    write_profile(*ap_a)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    if Path(SOCK).exists():
        Path(SOCK).unlink()
    listener.bind(SOCK)
    listener.listen(1)
    answerer = subprocess.Popen(["./gr86_ap_answerer", "-p", PROFILE, "-i", str(DEVICE_ID)],
                                stderr=subprocess.STDOUT)
    try:
        listener.settimeout(60)
        peer, _ = listener.accept()
        with peer:
            peer.settimeout(30)
            hello = peer.recv(256)
            assert struct.unpack_from("<I", hello)[0] == 0x81, hello.hex()
            print("answerer verified the 0x81 client hello on /tmp/iAP2_Server")
            verify_registration(peer, DEVICE_ID, (0x5703,), (0x5702, 0x4e0d))
            print("answerer verified device registration 0x5703 sent / 0x5702+0x4e0d received")

            request(peer, DEVICE_ID)
            check_reply(peer, DEVICE_ID, ap_a)
            print("answerer verified the 0x5703 reply fields equal the startup profile")

            time.sleep(1.1)  # keep the regenerated profile's mtime generation strictly newer
            write_profile(*ap_b)
            push = subprocess.run(["./gr86_ap_profile_push", PROFILE], timeout=30,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            assert push.returncode == 0, push.stderr
            request(peer, DEVICE_ID)
            check_reply(peer, DEVICE_ID, ap_b)
            print("answerer verified the G86W update re-reads the profile file "
                  "(regenerated profile invalidates stale answers)")

            stale = subprocess.run(["./gr86_ap_profile_push", PROFILE], timeout=30,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            assert stale.returncode == 1 and b"stale" in stale.stderr, stale.stderr
            request(peer, DEVICE_ID)
            check_reply(peer, DEVICE_ID, ap_b)
            print("answerer verified a repeat push is rejected as stale")
    finally:
        answerer.terminate()
        answerer.wait(timeout=10)
        listener.close()
    print("GR86_ANSWERER_VERIFIED")


if __name__ == "__main__":
    sys.exit(main())
