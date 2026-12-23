"""Generate the bench MFi fixture for the FEAT-001 pairing bench.

Stdlib only (generate_ap_profile.py pattern): a P-256 keypair, a self-signed
MFi-shaped DER certificate and a fixture serial number, written to
local-data/wireless-session/mfi-fixture/ (git-ignored). The fixture stands in
for the auth chip at the shimmed libipod-auth boundary; the trust anchor is
the documented simulation, never real MFi silicon. Prints sha256 digests of
each artifact for EVIDENCE citation. Refuses to overwrite without --force so
cited digests stay stable.
"""
import argparse
import hashlib
import json
import secrets
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
OUT = REPO / "local-files/local-data/wireless-session/mfi-fixture"
SERIAL = "GR86BENCHMFI0001"  # fixture serial, <= 0x1f bytes for AuthenticationGetSerialNumber

# NIST P-256 (secp256r1)
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


def point_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if p1 == p2:
        slope = (3 * x1 * x1 + A) * pow(2 * y1, P - 2, P) % P
    else:
        slope = (y2 - y1) * pow((x2 - x1) % P, P - 2, P) % P
    x3 = (slope * slope - x1 - x2) % P
    return x3, (slope * (x1 - x3) - y1) % P


def point_mul(k, point):
    result = None
    addend = point
    while k:
        if k & 1:
            result = point_add(result, addend)
        addend = point_add(addend, addend)
        k >>= 1
    return result


def ecdsa_sign(z, d):
    while True:
        k = secrets.randbelow(N - 1) + 1
        x, _ = point_mul(k, (GX, GY))
        r = x % N
        if not r:
            continue
        s = pow(k, N - 2, N) * (z + r * d) % N
        if s:
            return r, s


def ecdsa_verify(z, r, s, point):
    if not (0 < r < N and 0 < s < N):
        return False
    w = pow(s, N - 2, N)
    x, _ = point_add(point_mul(z * w % N, (GX, GY)), point_mul(r * w % N, point))
    return x % N == r


def der_len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def der(tag, content):
    return bytes([tag]) + der_len(len(content)) + content


def der_int(i):
    b = i.to_bytes(max(1, (i.bit_length() + 7) // 8), "big")
    return der(0x02, b"\x00" + b if b[0] & 0x80 else b)


def der_oid(*nums):
    body = bytes([40 * nums[0] + nums[1]])
    for num in nums[2:]:
        part = [num & 0x7F]
        num >>= 7
        while num:
            part.append(0x80 | (num & 0x7F))
            num >>= 7
        body += bytes(reversed(part))
    return der(0x06, body)


def seq(*parts):
    return der(0x30, b"".join(parts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="overwrite an existing fixture")
    args = parser.parse_args()
    targets = ("mfi-cert.der", "mfi-key.der", "mfi-pub.bin", "fixture-serial.txt", "manifest.json")
    if not args.force and any((OUT / name).exists() for name in targets):
        raise SystemExit("fixture already exists at {} (use --force to regenerate)".format(OUT))

    d = secrets.randbelow(N - 1) + 1
    x, y = point_mul(d, (GX, GY))
    pub = b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")

    name = seq(der(0x31, seq(der_oid(2, 5, 4, 6), der(0x13, b"US"))),
               der(0x31, seq(der_oid(2, 5, 4, 10), der(0x0C, b"Toyobaru-Open-Headunit Bench"))),
               der(0x31, seq(der_oid(2, 5, 4, 3), der(0x0C, b"GR86 Bench MFi Fixture"))))
    algorithm = seq(der_oid(1, 2, 840, 10045, 4, 3, 2))  # ecdsa-with-SHA256
    tbs = seq(der(0xA0, der_int(2)),  # v3
              der_int(0x5EC0DE),
              algorithm,
              name,
              seq(der(0x17, b"260101000000Z"), der(0x17, b"460101000000Z")),
              name,
              seq(seq(der_oid(1, 2, 840, 10045, 2, 1), der_oid(1, 2, 840, 10045, 3, 1, 7)),
                  der(0x03, b"\x00" + pub)))
    r, s = ecdsa_sign(int.from_bytes(hashlib.sha256(tbs).digest(), "big"), d)
    if not ecdsa_verify(int.from_bytes(hashlib.sha256(tbs).digest(), "big"), r, s, (x, y)):
        raise RuntimeError("fixture self-sign did not verify")
    cert = seq(tbs, algorithm, der(0x03, b"\x00" + seq(der_int(r), der_int(s))))
    key = seq(der_int(1), der(0x04, d.to_bytes(32, "big")),  # SEC1 ECPrivateKey
              der(0xA0, der_oid(1, 2, 840, 10045, 3, 1, 7)),
              der(0xA1, der(0x03, b"\x00" + pub)))

    OUT.mkdir(parents=True, exist_ok=True)
    artifacts = {"mfi-cert.der": cert, "mfi-key.der": key, "mfi-pub.bin": pub,
                 "fixture-serial.txt": (SERIAL + "\n").encode()}
    digests = {}
    for name_, content in artifacts.items():
        (OUT / name_).write_bytes(content)
        digests[name_] = hashlib.sha256(content).hexdigest()
        print("%s sha256 %s" % (name_, digests[name_]))
    manifest = {"note": "bench MFi fixture; simulated trust anchor, digests only in shared research",
                "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "serial": SERIAL, "artifacts": digests}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("manifest.json sha256 %s" % hashlib.sha256((OUT / "manifest.json").read_bytes()).hexdigest())
    print("fixture keypair self-check verified (cert signature + public key match)")


if __name__ == "__main__":
    main()
