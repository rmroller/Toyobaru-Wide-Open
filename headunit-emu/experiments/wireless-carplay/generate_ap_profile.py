"""Generate the production SoftAP profile and validate it against the dump's own unifi_sdio.ko."""
import hashlib
import json
import secrets
import string
import struct
import tarfile
from pathlib import Path

from verify_csr_ap_config import DRIVER_HASH, decoder

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DUMP = REPO / "local-files/local-data/hu-dump-2026-12-20"
OUT = REPO / "local-files/local-data/wireless-ap-bringup"
MEMBER = "lib/modules/denso/unifi_sdio.ko"
SSID, CHANNEL, PREAMBLE, CLIENTS = "GR86-CarPlay", 6, 0, 2


def module_from_dump():
    cached = OUT / "unifi_sdio.ko"
    if cached.exists():
        data = cached.read_bytes()
        if hashlib.sha256(data).hexdigest() == DRIVER_HASH:
            return data
    with tarfile.open(DUMP / "rootfs.tar.gz", "r:gz") as tar:
        for entry in tar:
            if entry.name.lstrip("./") == MEMBER:
                data = tar.extractfile(entry).read()
                OUT.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(data)
                return data
    raise FileNotFoundError(MEMBER + " not in the dump rootfs.tar.gz")


def main():
    module = module_from_dump()
    digest = hashlib.sha256(module).hexdigest()
    if digest != DRIVER_HASH:
        raise ValueError("dump SoftAP driver does not match the bench driver")
    if "," in SSID or "=" in SSID:
        raise ValueError("SSID breaks the CSR strsep parser")
    passphrase = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
    key = hashlib.pbkdf2_hmac("sha1", passphrase.encode(), SSID.encode(), 4096, 32)
    command = ("ASCII_CMD=AP_CFG,SSID=%s,SEC=wpa2-psk,KEY=%s,CHANNEL=%d,PREAMBLE=%d,MAX_SCB=%d,END"
               % (SSID, key.hex(), CHANNEL, PREAMBLE, CLIENTS)).encode()
    state = decoder(module)(command)
    assert state[0x8d0:0x8d0 + len(SSID)] == SSID.encode() and state[0x8f0] == len(SSID)
    assert struct.unpack_from("<H", state, 0x8f2)[0] == CHANNEL
    assert state[0x895] == PREAMBLE and state[0x938] == CLIENTS
    assert state[0x90a:0x92a] == key
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "ap-profile.json": (json.dumps({"ssid": SSID, "passphrase": passphrase, "channel": CHANNEL,
                                        "preamble": PREAMBLE, "max_clients": CLIENTS}, indent=2) + "\n").encode(),
        "ap-cfg.txt": command + b"\n",
    }
    print("dump unifi_sdio.ko sha256 %s == DRIVER_HASH (dump driver byte-identical to bench driver)" % digest)
    for name, content in files.items():
        (OUT / name).write_bytes(content)
        print("%s sha256 %s" % (name, hashlib.sha256(content).hexdigest()))
    print("stock SoftAP parser accepted the production AP_CFG string "
          "(SSID, WPA2 key, channel, preamble and client limit verified at the fixture offsets)")


if __name__ == "__main__":
    main()
