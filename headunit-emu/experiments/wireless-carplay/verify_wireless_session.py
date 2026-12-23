"""Session half of the wireless-session bench: pairing, then RTSP on :7000.

Guest verifier (radio guest, stock v14 userspace, python-3.4-safe). Reuses
verify_pair_session's chain (AP, dhcpd, firewall, mdnsd, MFi shim, pair peer)
to reach a paired session, then drives RTSP from the peer namespace with
rtsp_peer.py and records how far the raw stock core negotiates without
carplayd's adapter plugins: GR86_AIRPLAY_OPTIONS_VERIFIED plus
GR86_AIRPLAY_SESSION_VERIFIED or GR86_SESSION_BOUNDARY_<stage> (printed by the
peer). The oracle probe is skipped — FEAT-001 resolved the SRP conventions.
"""
import ctypes as C
import os
from pathlib import Path
import subprocess
import time

import verify_pair_session as pair

chain = pair.chain
PEER = pair.PEER

from verify_bonjour import await_event


def drive_rtsp(peer):
    """Returns True if the full RTSP session negotiated; a stock rejection
    prints GR86_SESSION_BOUNDARY_<stage> (recorded, not fatal)."""
    process = subprocess.Popen(chain.ns(peer) + ["python3", "/opt/session-bench/rtsp_peer.py",
                                                 PEER, "7000"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output = process.communicate()[0].decode(errors="replace")
    for line in output.splitlines():
        print("rtsp-peer", line)
    if process.returncode == 1 and "GR86_SESSION_BOUNDARY_" in output:
        return False
    if process.returncode != 0:
        raise RuntimeError("rtsp_peer.py failed locally:\n" + output)
    return True


def main():
    import faulthandler
    faulthandler.enable()
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    for directory in ("/var/volatile/tmp", "/var/volatile/run", "/var/run/hostapd"):
        os.makedirs(directory, exist_ok=True)
    profile = dict(line.split("=", 1) for line in Path("ap-profile.txt").read_text().splitlines())
    subprocess.check_call(["ip", "link", "set", "lo", "up"])
    pair.enable_core_logs()
    server = chain.PTR()
    chain.checked(chain.create_server(C.byref(server)), "create receiver")
    peer = subprocess.Popen(["unshare", "-m", "-n", "-u", "sh", "-ec",
                             "mount --make-rprivate / && mount -t tmpfs tmpfs /var/run && "
                             "hostname gr86-peer && touch peer-ready && exec sleep 260"])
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

    if not Path("/sys/class/net/wlan0").is_dir():
        raise RuntimeError("HU AP interface is not named wlan0 before mdnsd starts")
    print("session verified the HU AP interface carries the wlan0 name before mdnsd starts (risk4)")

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
    print("session verified the stock AirPlay receiver listens on port 7000")

    chain.associate_station(peer.pid, profile)

    subprocess.check_call([chain.IPT, "-P", "INPUT", "DROP"])
    subprocess.check_call(chain.ns(peer.pid) + ["ip", "addr", "add", "10.0.0.9/24", "dev", "wlan0"])
    result = subprocess.call(chain.ns(peer.pid) + ["python3", "-c", chain.NEGATIVE_SNIPPET])
    if result != 2:
        raise RuntimeError("negative control failed: peer connect returned {} "
                           "(want 2 = timeout under the DROP policy)".format(result))
    subprocess.check_call(chain.ns(peer.pid) + ["ip", "addr", "flush", "dev", "wlan0"])
    print("session verified negative control: with INPUT policy DROP and no CarPlay block, "
          "the peer TCP connect to 10.0.0.1:7000 timed out")

    chain.apply_firewall_payload()

    _, address = chain.lease(str(peer.pid), True)
    print("session verified stock dhcpd lease", address,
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
    print("session verified the peer resolved _airplay._tcp instance '{}' "
          "via stock mdnsd on wlan0".format(instance))

    setup_ok, verify_ok = pair.drive_pairing(peer.pid)
    if not (setup_ok and verify_ok):
        raise RuntimeError("pairing did not complete in the session bench "
                           "(FEAT-001 proved it passes; investigate before weakening)")

    cert_calls = [line for line in pair.shim_log_lines() if "certificate=FIXTURE" in line]
    sig_calls = [line for line in pair.shim_log_lines() if "signature=FIXTURE" in line]
    if cert_calls:
        print("GR86_MFI_SHIM_VERIFIED fixture certificate consumed through the stock delegation "
              "chain (core MFiSAP -> plugin MFiPlatform_* -> shimmed AuthenticationGet*); "
              "shim calls: {} certificate, {} signature".format(len(cert_calls), len(sig_calls)))

    session_ok = drive_rtsp(peer.pid)
    print("session rtsp outcome: {}".format(
        "full session negotiated" if session_ok else "stock boundary recorded above"))
    chain.control(server, b"stopServer")


if __name__ == "__main__":
    main()
