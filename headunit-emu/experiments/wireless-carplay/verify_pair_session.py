"""Drive the stock AirPlay core through pair-setup M1-M6 and pair-verify M1-M4.

Guest verifier for the FEAT-001 pairing bench (radio guest, stock v14
userspace, python-3.4-safe). Mirrors verify_ap_chain.py's main(): risk4 wlan0
naming check, hostapd substitute AP from the steps 1-7 profile, stock dhcpd
lease, firewall payload application, peer WPA2 association, _airplay._tcp
resolve via stock mdnsd - then the pairing half: gr86_mfi_shim.so is loaded
RTLD_GLOBAL before the AirPlay core so the stock MFiSAP -> MFiPlatform_* ->
AuthenticationGet* delegation chain executes against the bench fixture
(simulated trust anchor, documented in EVIDENCE), and gr86_pair_peer runs from
the peer namespace. Markers: GR86_MFI_SHIM_VERIFIED, GR86_PAIR_SETUP_VERIFIED,
GR86_PAIR_VERIFY_VERIFIED; a stock-stack rejection records
GR86_PAIR_BOUNDARY_<stage> (printed by the peer) and the bench stops there.
"""
import ctypes as C
import os
from pathlib import Path
import subprocess
import time

C.CDLL("./log_contexts.so", mode=C.RTLD_GLOBAL)
C.CDLL("./gr86_mfi_shim.so", mode=C.RTLD_GLOBAL)
try:
    import verify_ap_chain as chain
except OSError as error:
    # Recorded divergence: the real libcarplay-plugin.so did not ctypes-load;
    # retry with the shim's MFiPlatform_* fallback exports in the global scope
    # (plan scope decision 2; the stock delegation chain is not exercised).
    print("pair divergence: real libcarplay-plugin.so failed to load ({}); "
          "retrying against the shim MFiPlatform_* fallback set (recorded divergence)".format(error))
    C.CDLL("./gr86_mfi_fallback.so", mode=C.RTLD_GLOBAL)
    import verify_ap_chain as chain

from verify_bonjour import await_event

PEER = "10.0.0.1"
BENCH = "/opt/pair-bench"
PEER_BIN = BENCH + "/gr86_pair_peer"
FIXTURE_CERT = BENCH + "/mfi-fixture/mfi-cert.der"
FIXTURE_PUB = BENCH + "/mfi-fixture/mfi-pub.bin"


def shim_log_lines():
    path = Path("/dev/shm/gr86_mfi_shim.log")
    return path.read_text(errors="replace").splitlines() if path.exists() else []


def run_stage(peer, *args, **kwargs):
    """Returns (rc, output): rc 0 = stage ok, 1 = stock-stack boundary, else raise."""
    # nsenter -r chdirs to the namespace root, so the peer binary and the
    # fixture paths must be absolute; the peer keeps its stage state in
    # /pair-state.bin (its cwd) across invocations.
    env = None
    if kwargs.get("header") or kwargs.get("srp_variant"):
        env = dict(os.environ)
        if kwargs.get("header"):
            env["GR86_PAIR_HEADER"] = kwargs["header"]
        if kwargs.get("srp_variant"):
            env["GR86_SRP_VARIANT"] = kwargs["srp_variant"]
    process = subprocess.Popen(chain.ns(peer) + [PEER_BIN] + list(args),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    output = process.communicate()[0].decode(errors="replace")
    for line in output.splitlines():
        print("peer", line)
    if process.returncode == 1 and "GR86_PAIR_BOUNDARY_" in output:
        return 1, output
    if process.returncode != 0:
        raise RuntimeError("gr86_pair_peer {} failed locally:\n{}".format(args[0], output))
    return 0, output


# ---- pure-python helpers for the oracle probe (guest python 3.4: no hashlib) ----

_SHA512_K = (
    0x428a2f98d728ae22, 0x7137449123ef65cd, 0xb5c0fbcfec4d3b2f, 0xe9b5dba58189dbbc,
    0x3956c25bf348b538, 0x59f111f1b605d019, 0x923f82a4af194f9b, 0xab1c5ed5da6d8118,
    0xd807aa98a3030242, 0x12835b0145706fbe, 0x243185be4ee4b28c, 0x550c7dc3d5ffb4e2,
    0x72be5d74f27b896f, 0x80deb1fe3b1696b1, 0x9bdc06a725c71235, 0xc19bf174cf692694,
    0xe49b69c19ef14ad2, 0xefbe4786384f25e3, 0x0fc19dc68b8cd5b5, 0x240ca1cc77ac9c65,
    0x2de92c6f592b0275, 0x4a7484aa6ea6e483, 0x5cb0a9dcbd41fbd4, 0x76f988da831153b5,
    0x983e5152ee66dfab, 0xa831c66d2db43210, 0xb00327c898fb213f, 0xbf597fc7beef0ee4,
    0xc6e00bf33da88fc2, 0xd5a79147930aa725, 0x06ca6351e003826f, 0x142929670a0e6e70,
    0x27b70a8546d22ffc, 0x2e1b21385c26c926, 0x4d2c6dfc5ac42aed, 0x53380d139d95b3df,
    0x650a73548baf63de, 0x766a0abb3c77b2a8, 0x81c2c92e47edaee6, 0x92722c851482353b,
    0xa2bfe8a14cf10364, 0xa81a664bbc423001, 0xc24b8b70d0f89791, 0xc76c51a30654be30,
    0xd192e819d6ef5218, 0xd69906245565a910, 0xf40e35855771202a, 0x106aa07032bbd1b8,
    0x19a4c116b8d2d0c8, 0x1e376c085141ab53, 0x2748774cdf8eeb99, 0x34b0bcb5e19b48a8,
    0x391c0cb3c5c95a63, 0x4ed8aa4ae3418acb, 0x5b9cca4f7763e373, 0x682e6ff3d6b2b8a3,
    0x748f82ee5defb2fc, 0x78a5636f43172f60, 0x84c87814a1f0ab72, 0x8cc702081a6439ec,
    0x90befffa23631e28, 0xa4506cebde82bde9, 0xbef9a3f7b2c67915, 0xc67178f2e372532b,
    0xca273eceea26619c, 0xd186b8c721c0c207, 0xeada7dd6cde0eb1e, 0xf57d4f7fee6ed178,
    0x06f067aa72176fba, 0x0a637dc5a2c898a6, 0x113f9804bef90dae, 0x1b710b35131c471b,
    0x28db77f523047d84, 0x32caab7b40c72493, 0x3c9ebe0a15c9bebc, 0x431d67c49c100d4c,
    0x4cc5d4becb3e42b6, 0x597f299cfc657e2a, 0x5fcb6fab3ad6faec, 0x6c44198c4a475817)

_SHA512_H0 = (0x6a09e667f3bcc908, 0xbb67ae8584caa73b, 0x3c6ef372fe94f82b, 0xa54ff53a5f1d36f1,
              0x510e527fade682d1, 0x9b05688c2b3e6c1f, 0x1f83d9abfb41bd6b, 0x5be0cd19137e2179)

_MASK64 = 0xFFFFFFFFFFFFFFFF


def _rotr(x, n):
    return ((x >> n) | (x << (64 - n))) & _MASK64


def py_sha512(msg):
    h = list(_SHA512_H0)
    ml = len(msg)
    msg = bytearray(msg)
    msg.append(0x80)
    while len(msg) % 128 != 112:
        msg.append(0)
    msg += (ml * 8).to_bytes(16, "big")
    for off in range(0, len(msg), 128):
        w = [int.from_bytes(msg[off + 8 * i:off + 8 * i + 8], "big") for i in range(16)]
        for i in range(16, 80):
            s0 = _rotr(w[i - 15], 1) ^ _rotr(w[i - 15], 8) ^ (w[i - 15] >> 7)
            s1 = _rotr(w[i - 2], 19) ^ _rotr(w[i - 2], 61) ^ (w[i - 2] >> 6)
            w.append((w[i - 16] + s0 + w[i - 7] + s1) & _MASK64)
        a, b, c, d, e, f, g, hh = h
        for i in range(80):
            s1 = _rotr(e, 14) ^ _rotr(e, 18) ^ _rotr(e, 41)
            ch = (e & f) ^ (~e & g)
            t1 = (hh + s1 + ch + _SHA512_K[i] + w[i]) & _MASK64
            s0 = _rotr(a, 28) ^ _rotr(a, 34) ^ _rotr(a, 39)
            maj = (a & b) ^ (a & c) ^ (b & c)
            t2 = (s0 + maj) & _MASK64
            hh, g, f, e, d, c, b, a = g, f, e, (d + t1) & _MASK64, c, b, a, (t1 + t2) & _MASK64
        h = [(x + y) & _MASK64 for x, y in zip(h, (a, b, c, d, e, f, g, hh))]
    return b"".join(x.to_bytes(8, "big") for x in h)


_SRP_N = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74"
    "020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B302B0A6DF25F1437"
    "4FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF05"
    "98DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552BB"
    "9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF695581718"
    "3995497CEA956AE515D2261898FA051015728E5A8AAAC42DAD33170D04507A33"
    "A85521ABDF1CBA64ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7"
    "ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6BF12FFA06D98A0864"
    "D87602733EC86A64521F2B18177B200CBBE117577A615D6C770988C0BAD946E2"
    "08E24FA074E5AB3143DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF", 16)


def tlv_put(tag, value):
    out = b""
    while True:
        chunk, value = value[:255], value[255:]
        out += bytes([tag, len(chunk)]) + chunk
        if not value:
            return out


def tlv_parse(data):
    entries = []
    off = 0
    while off + 2 <= len(data):
        tag, ln = data[off], data[off + 1]
        off += 2
        if off + ln > len(data):
            break
        if entries and entries[-1][0] == tag:
            entries[-1][1] += data[off:off + ln]
        else:
            entries.append([tag, bytearray(data[off:off + ln])])
        off += ln
    return entries


def srp_oracle_probe():
    """Test SRP convention candidates against an in-process stock pair-setup
    server session (no network, no throttle): each candidate gets a fresh
    PairingSession server, and the M3 proof is computed in pure python."""
    if py_sha512(b"abc") != bytes.fromhex(
            "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
            "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"):
        print("probe oracle: pure-python sha512 self-check FAILED")
        return
    print("probe oracle: pure-python sha512 self-check ok")
    create = chain.bind("PairingSessionCreate", C.c_int, C.POINTER(chain.PTR), chain.PTR, C.c_int)
    set_code = chain.bind("PairingSessionSetSetupCode", None, chain.PTR, C.c_char_p, C.c_long)
    set_max = chain.bind("PairingSessionSetMaxTries", None, chain.PTR, C.c_int)
    exchange = chain.bind("PairingSessionExchange", C.c_int, chain.PTR, C.c_char_p, C.c_size_t,
                          C.POINTER(chain.PTR), C.POINTER(C.c_size_t), C.POINTER(C.c_uint32))

    def H(*parts):
        return py_sha512(b"".join(parts))

    N = _SRP_N
    N384 = N.to_bytes(384, "big")
    g384 = (5).to_bytes(384, "big")
    g1 = b"\x05"
    pad = lambda x: x.to_bytes(384, "big")
    a = int.from_bytes(b"\x11" * 32, "big")
    A = pow(5, a, N)

    def try_candidate(k_g, xor_g, trim_s, ab_trim, password, method, label):
        session = chain.PTR()
        if create(C.byref(session), None, 2):
            print("probe oracle: server create failed")
            return False
        set_max(session, 0x10000)
        set_code(session, password, -1)
        out, outlen, flags = chain.PTR(), C.c_size_t(), C.c_uint32()
        m1 = tlv_put(0, bytes([method])) + tlv_put(6, b"\x01")
        rv = exchange(session, m1, len(m1), C.byref(out), C.byref(outlen), C.byref(flags))
        m2 = C.string_at(out, outlen.value) if out else b""
        fields = {t: bytes(v) for t, v in tlv_parse(m2)}
        if rv or 2 not in fields:
            print("probe oracle: server M1 exchange rv=%d m2=%s" % (rv, m2.hex() if m2 else "none"))
            return False
        salt, B = fields[2], int.from_bytes(fields[3], "big")
        k = int.from_bytes(H(N384 + k_g), "big")
        x = int.from_bytes(H(salt + H(b"Pair-Setup:" + password)), "big")
        a_bytes = pad(A).lstrip(b"\x00") if ab_trim else pad(A)
        b_bytes = pad(B).lstrip(b"\x00") if ab_trim else pad(B)
        u = int.from_bytes(H(a_bytes + b_bytes), "big")
        S = pow((B - k * pow(5, x, N)) % N, a + u * x, N)
        s_bytes = S.to_bytes(384, "big")
        if trim_s:
            s_bytes = s_bytes.lstrip(b"\x00") or b"\x00"
        K = H(s_bytes)
        xor = bytes(p ^ q for p, q in zip(H(N384), H(xor_g)))
        proof = H(xor + H(b"Pair-Setup") + salt + a_bytes + b_bytes + K)
        m3 = tlv_put(6, b"\x03") + tlv_put(3, pad(A)) + tlv_put(4, proof)
        out, outlen = chain.PTR(), C.c_size_t()
        rv = exchange(session, m3, len(m3), C.byref(out), C.byref(outlen), C.byref(flags))
        m4 = C.string_at(out, outlen.value) if out else b""
        fields4 = {t: bytes(v) for t, v in tlv_parse(m4)}
        error = fields4.get(7)
        ok = rv == 0 and error is None and 4 in fields4
        print("probe oracle candidate %s: rv=%d m4-keys=%s m4-error=%s -> %s" % (
            label, rv, sorted(fields4), error.hex() if error else "none",
            "PROOF ACCEPTED" if ok else "rejected"))
        return ok

    g4 = (5).to_bytes(4, "big")
    candidates = []
    for k_g, xor_g, klabel, xlabel in ((g384, g1, "g384", "g1"), (g384, g384, "g384", "g384"),
                                       (g1, g1, "g1", "g1"), (g1, g384, "g1", "g384")):
        for trim_s in (False, True):
            candidates.append((k_g, xor_g, trim_s, False, b"3939", 1,
                               "k=%s xor=%s K=%s" % (klabel, xlabel, "trim" if trim_s else "pad384")))
    for args in candidates:
        if try_candidate(*args):
            print("probe oracle: MATCH " + args[-1])
            return
    print("probe oracle: no candidate accepted (%d rejected)" % len(candidates))


def drive_pairing(peer):
    """Returns (setup_ok, verify_ok). A stock rejection prints GR86_PAIR_BOUNDARY_<stage>.

    Probed constraints (logs pair-2026-12-22-b/c/d/e): /pair-setup and
    /pair-verify 403 without an X-Apple-HKP header (handler disassembly
    confirmed); M3 on a new connection is rejected 470 (Connection
    Authorization Required) and the server throttles retries for the rest of
    the boot, so the pairing drive uses the peer's single-connection
    setup/verify modes and the oracle-proven stock SRP convention.
    """
    header = {"header": "X-Apple-HKP: 1"}
    rc, _ = run_stage(peer, "setup1", PEER, "1", "3939")
    if rc != 1:
        print("pair note: /pair-setup without X-Apple-HKP was not 403 (unexpected)")
    variant_file = Path("srp-variant.txt")
    parts = variant_file.read_text().split() if variant_file.exists() else []
    variant = parts[0] if parts else "stock"
    method = parts[1] if len(parts) > 1 else "1"
    print("pair using SRP convention variant: {} method {}".format(variant, method))
    rc, _ = run_stage(peer, "setup", PEER, method, "3939", FIXTURE_CERT, FIXTURE_PUB,
                      srp_variant=variant, **header)
    if rc:
        return False, False
    print("GR86_PAIR_SETUP_VERIFIED")
    rc, _ = run_stage(peer, "verify", PEER, **header)
    if rc:
        return True, False
    print("GR86_PAIR_VERIFY_VERIFIED")
    return True, True


def enable_core_logs():
    """Crank the core's internal logging so the pairing failure reasons reach the serial log."""
    log_control = chain.bind("LogControl", C.c_int, C.c_char_p)
    for control in (b"level=100", b"all:level=100", b"Pairing:level=100", b"Pairing*:level=100"):
        print("pair LogControl({!r}) -> {}".format(control, log_control(control)))


def main():
    import faulthandler
    faulthandler.enable()
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    for directory in ("/var/volatile/tmp", "/var/volatile/run", "/var/run/hostapd"):
        os.makedirs(directory, exist_ok=True)
    profile = dict(line.split("=", 1) for line in Path("ap-profile.txt").read_text().splitlines())
    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    enable_core_logs()
    server = chain.PTR()
    chain.checked(chain.create_server(C.byref(server)), "create receiver")
    peer = subprocess.Popen(["unshare", "-m", "-n", "-u", "sh", "-ec",
                             "mount --make-rprivate / && mount -t tmpfs tmpfs /var/run && "
                             "hostname gr86-peer && touch peer-ready && exec sleep 220"])
    deadline = time.monotonic() + 10
    while not Path("peer-ready").exists():
        if time.monotonic() > deadline:
            raise RuntimeError("peer namespace did not start")
        time.sleep(0.2)
    Path("peer-ready").unlink()
    if not Path("ip").exists():
        os.symlink("/sbin/ip.iproute2", "ip")
    subprocess.check_call(["iw", "phy", "phy1", "set", "netns", str(peer.pid)])
    subprocess.check_call(chain.ns(peer.pid) + ["ip", "link", "set", "wlan1", "name", "wlan0"])
    subprocess.check_call(chain.ns(peer.pid) + ["ip", "link", "set", "lo", "up"])

    # risk4 sequencing: the HU AP interface must carry its wlan0 name before
    # mdnsd registers it (this mdnsd build never re-checks the allowlist).
    if not Path("/sys/class/net/wlan0").is_dir():
        raise RuntimeError("HU AP interface is not named wlan0 before mdnsd starts")
    print("pair verified the HU AP interface carries the wlan0 name before mdnsd starts (risk4)")

    chain.start_access_point(profile)
    subprocess.check_call(["ip", "addr", "add", "10.0.0.1/24", "dev", "wlan0"])
    subprocess.check_call(["ip", "link", "set", "wlan0", "up"])
    os.makedirs("/var/ADIT/persistent/carplay", exist_ok=True)
    Path("/var/ADIT/persistent/carplay/dhcpd.leases").touch()
    subprocess.check_call(["/usr/sbin/dhcpd", "-cf", "/etc/hostapd/cplay-dhcpd.conf",
                           "-lf", "/var/ADIT/persistent/carplay/dhcpd.leases", "-q", "wlan0"])

    subprocess.check_call(["/usr/bin/mdnsd"])
    previous_ports = chain.listening_ports()
    chain.control(server, b"startServer")
    receiver_ports = chain.listening_ports() - previous_ports
    if receiver_ports != {7000}:
        raise RuntimeError("receiver listens on unexpected ports {}".format(sorted(receiver_ports)))
    print("pair verified the stock AirPlay receiver listens on port 7000")

    chain.associate_station(peer.pid, profile)

    # Negative control (verify_ap_chain.main pattern): DROP policy with no
    # CarPlay block; a timeout (not a refusal) proves the packets were dropped.
    subprocess.check_call([chain.IPT, "-P", "INPUT", "DROP"])
    subprocess.check_call(chain.ns(peer.pid) + ["ip", "addr", "add", "10.0.0.9/24", "dev", "wlan0"])
    result = subprocess.call(chain.ns(peer.pid) + ["python3", "-c", chain.NEGATIVE_SNIPPET])
    if result != 2:
        raise RuntimeError("negative control failed: peer connect returned {} "
                           "(want 2 = timeout under the DROP policy)".format(result))
    subprocess.check_call(chain.ns(peer.pid) + ["ip", "addr", "flush", "dev", "wlan0"])
    print("pair verified negative control: with INPUT policy DROP and no CarPlay block, "
          "the peer TCP connect to 10.0.0.1:7000 timed out")

    chain.apply_firewall_payload()

    _, address = chain.lease(str(peer.pid), True)
    print("pair verified stock dhcpd lease", address,
          "from cplay-dhcpd.conf recorded in /var/ADIT/persistent/carplay/dhcpd.leases")

    with open("airplay-browse.log", "wb") as output:
        browser = subprocess.Popen(chain.ns(peer.pid) + ["/usr/bin/dns-sd", "-B", "_airplay._tcp", "local."],
                                   stdout=output)
        try:
            instance = await_event("airplay-browse.log", "Add", 20)
            if not instance:
                raise RuntimeError("no _airplay._tcp Add observed by the peer")
        finally:
            browser.terminate()
            browser.wait(timeout=5)
    print("pair verified the peer resolved _airplay._tcp instance '{}' "
          "via stock mdnsd on wlan0".format(instance))

    srp_oracle_probe()
    drive_pairing(peer.pid)

    cert_calls = [line for line in shim_log_lines() if "certificate=FIXTURE" in line]
    sig_calls = [line for line in shim_log_lines() if "signature=FIXTURE" in line]
    if cert_calls:
        print("GR86_MFI_SHIM_VERIFIED fixture certificate consumed through the stock delegation "
              "chain (core MFiSAP -> plugin MFiPlatform_* -> shimmed AuthenticationGet*); "
              "shim calls: {} certificate, {} signature".format(len(cert_calls), len(sig_calls)))
    else:
        print("pair note: the stock delegation chain never called AuthenticationGetCertificate; "
              "GR86_MFI_SHIM_VERIFIED withheld")
    chain.control(server, b"stopServer")


if __name__ == "__main__":
    main()
