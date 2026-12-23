"""Prove the wireless CarPlay chain end to end inside the radio guest.

Runs chrooted in the stock v14 userspace on the 5.10 hwsim kernel. Chain: the
peer associates to the AP (hostapd substitute for the CSR AP), obtains a lease
from the stock dhcpd with the stock cplay-dhcpd.conf, resolves the stock
receiver's _airplay._tcp via the stock mdnsd on wlan0, and opens TCP to
10.0.0.1:7000 — with the FEAT-001 firewall payload applied, after a DROP-policy
negative control. Uses only guest-python-3.4-safe constructs (no subprocess.run,
no f-strings), like the other guest verifiers.
"""
import ctypes as C
import os
from pathlib import Path
import subprocess
import time

C.CDLL("./log_contexts.so", mode=C.RTLD_GLOBAL)
CORE = C.CDLL("/lib64/libcarplay-plugin-core.so", mode=C.RTLD_GLOBAL)
PTR = C.c_void_p
CF_STRING_ENCODING_ASCII = 0x600
IPT = "/usr/sbin/iptables"

from verify_bonjour import await_event
from verify_discovery import lease, listening_ports


def bind(name, result, *parameters):
    function = getattr(CORE, name)
    function.restype = result
    function.argtypes = parameters
    return function


create_server = bind("AirPlayReceiverServerCreate", C.c_int, C.POINTER(PTR))
server_control = bind("AirPlayReceiverServerControl", C.c_int, PTR, C.c_uint32, PTR, PTR, PTR, PTR)
make_string = bind("CFStringCreateWithCString", PTR, PTR, C.c_char_p, C.c_uint32)
release = bind("CFRelease", None, PTR)


def checked(result, operation):
    if result:
        raise RuntimeError("{} returned {}".format(operation, result))


def control(server, operation):
    name = make_string(None, operation, CF_STRING_ENCODING_ASCII)
    if not name:
        raise RuntimeError("could not create receiver command")
    try:
        checked(server_control(server, 0, name, None, None, None), operation.decode())
    finally:
        release(name)


STATE = ["-m", "state", "--state", "ESTABLISHED,RELATED"]
CONNTRACK = ["-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED"]


def carplay_rules(match):
    return [
        ["INPUT", "-i", "wlan+", "-p", "tcp", "-m", "multiport", "--dports", "5001,6030,7000", "-j", "ACCEPT"],
        ["INPUT", "-i", "wlan+", "-p", "udp", "-m", "multiport", "--dports", "5020,6000,6003,6011,6020,5353", "-j", "ACCEPT"],
        ["INPUT", "-i", "wlan+", "-p", "icmp", "-j", "ACCEPT"],
        ["OUTPUT", "-o", "wlan+", "-p", "tcp", "-m", "multiport", "--sports", "32768:61000", "-j", "ACCEPT"],
        ["OUTPUT", "-o", "wlan+", "-p", "udp", "-m", "multiport", "--sports", "5020,6000,6003,6011,6020,5353", "-j", "ACCEPT"],
        ["OUTPUT", "-o", "wlan+", "-p", "icmp", "-j", "ACCEPT"],
        ["INPUT", "-i", "wlan+", "-p", "udp", "--dport", "67", "--sport", "68", "-j", "ACCEPT"],
        ["OUTPUT", "-o", "wlan+", "-p", "udp", "--dport", "68", "--sport", "67"] + match + ["-j", "ACCEPT"],
        ["INPUT", "-i", "wlan+", "-p", "udp", "--dport", "53", "-j", "ACCEPT"],
        ["OUTPUT", "-o", "wlan+", "-p", "udp", "--sport", "53"] + match + ["-j", "ACCEPT"],
    ]


def ns(peer):
    return ["nsenter", "--no-fork", "-t", str(peer), "-m", "-n", "-u", "-r"]


def quiet(*command):
    return subprocess.call(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


NEGATIVE_SNIPPET = ("import socket, sys\n"
                    "s = socket.socket()\n"
                    "s.settimeout(5)\n"
                    "try:\n"
                    "    s.connect(('10.0.0.1', 7000))\n"
                    "except socket.timeout:\n"
                    "    sys.exit(2)\n"
                    "except OSError:\n"
                    "    sys.exit(1)\n"
                    "sys.exit(0)\n")

CONNECT_SNIPPET = ("import socket\n"
                   "s = socket.create_connection(('10.0.0.1', 7000), 5)\n"
                   "print('connected from', s.getsockname())\n"
                   "s.close()\n")


def start_access_point(profile):
    # hostapd/hwsim substitute for the CSR AP (verify_handoff.start_access_point
    # pattern): stock cplay-hostapd.conf template plus the FEAT-001 profile's
    # SSID/channel and the WPA PSK derived from its passphrase (derived on the
    # host — the stock guest python has no hashlib).
    config = [line for line in Path("/etc/hostapd/cplay-hostapd.conf").read_text().splitlines()
              if not line.startswith(("ssid=", "channel=", "wpa_passphrase=", "wpa_psk="))]
    config += ["ssid=" + profile["ssid"], "channel=" + profile["channel"],
               "wpa_psk=" + profile["psk"], "ctrl_interface=/var/run/hostapd"]
    Path("chain-hostapd.conf").write_text("\n".join(config) + "\n")
    subprocess.check_call(["hostapd", "-B", "chain-hostapd.conf"])
    status = subprocess.check_output(["hostapd_cli", "-iwlan0", "status"])
    if b"state=ENABLED" not in status.splitlines():
        raise RuntimeError("hostapd substitute AP did not enable")
    print("chain verified hostapd AP ENABLED, ssid {}, channel {} "
          "(hostapd/hwsim substitute for the CSR AP, which is not emulable)".format(
              profile["ssid"], profile["channel"]))


def associate_station(peer, profile):
    # verify_handoff.associate_station pattern: derive the station key from the
    # profile passphrase and assert the completed association's SSID.
    password = profile["passphrase"].replace("\\", "\\\\").replace('"', '\\"')
    config = ('ctrl_interface=/var/run/wpa_supplicant\nnetwork={\nssid=%s\n'
              'key_mgmt=WPA-PSK\nproto=RSN\npairwise=CCMP\npsk="%s"\n}\n') % (
                  profile["ssid"].encode().hex(), password)
    Path("chain-wpa.conf").write_text(config)
    subprocess.check_call(ns(peer) + ["ip", "link", "set", "wlan0", "up"])
    supplicant = subprocess.Popen(ns(peer) + ["wpa_supplicant", "-Dnl80211", "-iwlan0", "-c",
                                              str(Path.cwd() / "chain-wpa.conf")])
    state = {}
    deadline = time.monotonic() + 15
    while supplicant.poll() is None and time.monotonic() < deadline:
        try:
            output = subprocess.check_output(ns(peer) + ["wpa_cli", "-iwlan0", "status"],
                                             stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            output = b""
        state = dict(line.split("=", 1) for line in output.decode().splitlines() if "=" in line)
        if state.get("wpa_state") == "COMPLETED":
            break
        time.sleep(0.2)
    if state.get("wpa_state") != "COMPLETED":
        raise RuntimeError("station did not complete WPA2 association")
    if (state.get("ssid"), state.get("key_mgmt"), state.get("pairwise_cipher")) != (
            profile["ssid"], "WPA2-PSK", "CCMP"):
        raise RuntimeError("unexpected association state {!r}".format(state))
    print("chain verified peer WPA2-PSK/CCMP association to SSID", profile["ssid"])


def apply_firewall_payload():
    # The payload keeps the stock '-m state' match; the 5.10 radio kernel may
    # lack xt_state, in which case only the guest copy is translated.
    probe = subprocess.Popen([IPT, "-A", "OUTPUT", "-o", "wlan+", "-p", "udp", "--dport", "68",
                              "--sport", "67"] + STATE + ["-j", "ACCEPT"], stderr=subprocess.PIPE)
    _, stderr = probe.communicate()
    match, script = STATE, "gr86-cplay-firewall.sh"
    if probe.returncode == 0:
        subprocess.check_call([IPT, "-D", "OUTPUT", "-o", "wlan+", "-p", "udp", "--dport", "68",
                               "--sport", "67"] + STATE + ["-j", "ACCEPT"])
    else:
        match = CONNTRACK
        script = "gr86-cplay-firewall-guest.sh"
        Path(script).write_text(Path("gr86-cplay-firewall.sh").read_text().replace(
            "-m state --state", "-m conntrack --ctstate"))
        print("chain divergence: the 5.10 radio kernel rejected the stock '-m state' match ({}); "
              "the guest copy uses '-m conntrack --ctstate' — the payload script keeps the stock rule".format(
                  stderr.decode(errors="replace").strip()))
    with open("firewall.log", "wb") as output:
        firewall = subprocess.Popen(["sh", script], stdout=output, stderr=subprocess.STDOUT)
    want = carplay_rules(match)
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if firewall.poll() is not None:
            break
        if all(quiet(IPT, "-C", *rule) == 0 for rule in want):
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("the firewall payload did not apply the CarPlay block: " +
                           Path("firewall.log").read_text(errors="replace"))
    if firewall.poll() is not None or not all(quiet(IPT, "-C", *rule) == 0 for rule in want):
        raise RuntimeError("the firewall payload did not apply the CarPlay block: " +
                           Path("firewall.log").read_text(errors="replace"))
    applied = [line for line in subprocess.check_output([IPT, "-S"]).decode().splitlines()
               if "wlan+" in line]
    for line in applied:
        print("chain firewall rule:", line)
    print("chain verified the FEAT-001 payload gr86-cplay-firewall.sh applied the CarPlay block "
          "({} wlan+ rules)".format(len(applied)))


def main():
    import faulthandler
    faulthandler.enable()
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    for directory in ("/var/volatile/tmp", "/var/volatile/run", "/var/run/hostapd"):
        os.makedirs(directory, exist_ok=True)
    profile = dict(line.split("=", 1) for line in Path("ap-profile.txt").read_text().splitlines())
    # start_discovery.sh/start_bonjour.sh bring lo up before the AirPlay core
    # is touched; with no IPv4 interface up, create_server faults.
    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    server = PTR()
    checked(create_server(C.byref(server)), "create receiver")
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
    subprocess.check_call(ns(peer.pid) + ["ip", "link", "set", "wlan1", "name", "wlan0"])
    subprocess.check_call(ns(peer.pid) + ["ip", "link", "set", "lo", "up"])

    # risk4 sequencing: the HU AP interface must carry its wlan0 name before
    # mdnsd registers it (this mdnsd build never re-checks the allowlist).
    if not Path("/sys/class/net/wlan0").is_dir():
        raise RuntimeError("HU AP interface is not named wlan0 before mdnsd starts")
    print("chain verified the HU AP interface carries the wlan0 name before mdnsd starts (risk4)")

    start_access_point(profile)
    subprocess.check_call(["ip", "addr", "add", "10.0.0.1/24", "dev", "wlan0"])
    subprocess.check_call(["ip", "link", "set", "wlan0", "up"])
    os.makedirs("/var/ADIT/persistent/carplay", exist_ok=True)
    Path("/var/ADIT/persistent/carplay/dhcpd.leases").touch()
    subprocess.check_call(["/usr/sbin/dhcpd", "-cf", "/etc/hostapd/cplay-dhcpd.conf",
                           "-lf", "/var/ADIT/persistent/carplay/dhcpd.leases", "-q", "wlan0"])

    # Stock mDNS responder and the stock AirPlay receiver on :7000.
    subprocess.check_call(["/usr/bin/mdnsd"])
    previous_ports = listening_ports()
    control(server, b"startServer")
    receiver_ports = listening_ports() - previous_ports
    if receiver_ports != {7000}:
        raise RuntimeError("receiver listens on unexpected ports {}".format(sorted(receiver_ports)))
    print("chain verified the stock AirPlay receiver listens on port 7000")

    associate_station(peer.pid, profile)

    # Negative control: DROP policy with no CarPlay block. The receiver is
    # listening, so a timeout (not a refusal) proves the packets were dropped.
    subprocess.check_call([IPT, "-P", "INPUT", "DROP"])
    subprocess.check_call(ns(peer.pid) + ["ip", "addr", "add", "10.0.0.9/24", "dev", "wlan0"])
    result = subprocess.call(ns(peer.pid) + ["python3", "-c", NEGATIVE_SNIPPET])
    if result != 2:
        raise RuntimeError("negative control failed: peer connect returned {} "
                           "(want 2 = timeout under the DROP policy)".format(result))
    subprocess.check_call(ns(peer.pid) + ["ip", "addr", "flush", "dev", "wlan0"])
    print("chain verified negative control: with INPUT policy DROP and no CarPlay block, "
          "the peer TCP connect to 10.0.0.1:7000 timed out")

    apply_firewall_payload()

    _, address = lease(str(peer.pid), True)
    print("chain verified stock dhcpd lease", address,
          "from cplay-dhcpd.conf recorded in /var/ADIT/persistent/carplay/dhcpd.leases")

    with open("airplay-browse.log", "wb") as output:
        browser = subprocess.Popen(ns(peer.pid) + ["/usr/bin/dns-sd", "-B", "_airplay._tcp", "local."],
                                   stdout=output)
        try:
            instance = await_event("airplay-browse.log", "Add", 20)
            if not instance:
                raise RuntimeError("no _airplay._tcp Add observed by the peer")
        finally:
            browser.terminate()
            browser.wait(timeout=5)
    print("chain verified the peer resolved _airplay._tcp instance '{}' "
          "via stock mdnsd on wlan0".format(instance))

    if subprocess.call(ns(peer.pid) + ["python3", "-c", CONNECT_SNIPPET]) != 0:
        raise RuntimeError("the peer could not open TCP to 10.0.0.1:7000")
    print("chain verified the peer opened TCP to 10.0.0.1:7000 through the CarPlay firewall block")
    control(server, b"stopServer")
    print("GR86_AP_CHAIN_VERIFIED")


if __name__ == "__main__":
    main()
