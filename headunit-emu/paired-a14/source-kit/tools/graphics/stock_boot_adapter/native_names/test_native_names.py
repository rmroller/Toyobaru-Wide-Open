"""Offline decision and forwarding checks. No guest, NIC or adapter is executed.

Run python3 -IB test_native_names.py under Linux. The shell receives only an
in-memory copy with external operations replaced by built-in assertions.
The test never installs a substitute executable, provides a service or
invokes any network utility. Its fixtures have no role in the guest.
"""

from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ADAPTER = "/dev/shmem/loaderfat/adapter"
BASE = "/usr/local/base/usr/bin"
BUS = "-n vp0 -d dlt -b 0 -a 172.16.21.3 -r 128".split()
ADDRESS = "vp0 172.16.21.2 netmask 255.255.255.0 up".split()
OPTIONS = "vp0 tcp4csum udp4csum tcp6csum udp6csum tso4 tso6".split()
QVM = [
    "-dvdevpeer",
    "peer=/dev/qvm/guest_vm/p2p_1,bind=/dev/vp0,mac=a0b0c0d0e0f0,"
    "peer=/dev/qvm/guest_vm/p2p_2,bind=/dev/vp1,mac=a0b0c0d0e0ff",
    "-ptcpip", "pkt_typed_mem=below4G,num_tun_control_interface=0",
]
PROBES = {
    "bus_proxy": "libgr86-busproxy-socket-probe.so",
    "CANMID_UART": "libgr86-canmid-observe.so",
    "SlaveController": "libgr86-sc-observe.so",
    "stc": "libgr86-stc-observe.so",
    "windowrouter": "libgr86-windowrouter-spawn-probe.so",
}
LAUNCH = "launch-stock.sh"
PREFLIGHT = "gr86-native-vp0.sh"
STACK = "io-pkt-v6-hc"
IFCONFIG = "ifconfig"
FILES = (LAUNCH, PREFLIGHT, STACK, IFCONFIG)
ARGV = r"""
gr86_test_terminal() {
    printf '%s\0' "$PATH" "${LD_PRELOAD-}" "$@"
    exit 37
}
"""
PREPARE = r"""
moves=0
if test "$1" = verify; then on_vp=yes; else on_vp=no; fi
trap 'echo "moves=$moves" >&2' EXIT
gr86_test_lookup() {
    case "$*" in
        'vt0 name vp0')
            moves=$((moves+1))
            test "$condition" != rejected || return 1
            on_vp=yes
            return 0 ;;
        vt0)
            test "$condition" != missing || return 1
            if test "$on_vp" = yes && test "$condition" != stale; then return 1; fi ;;
        vp0)
            if test "$on_vp" = no && test "$condition" != occupied; then return 1; fi
            test "$condition" != post_missing || return 1 ;;
        *) return 98 ;;
    esac
    label=$1
    flags=UP,BROADCAST,RUNNING
    link=a0:b0:c0:d0:e0:f0
    ipv4=172.16.21.2
    mask=0xffffff00
    case "$condition" in
        name) label=vp1 ;;
        down) flags=BROADCAST ;;
        wrong_link) link=a0:b0:c0:d0:e0:f1 ;;
        ipv4) ipv4=172.16.21.20 ;;
        prefix) mask=0xffffff000 ;;
        post_down) if test "$on_vp" = yes; then flags=BROADCAST; fi ;;
        post_mismatch) if test "$on_vp" = yes; then link=a0:b0:c0:d0:e0:f1; fi ;;
        alternate) link=A0:B0:C0:D0:E0:F0; mask=255.255.255.0 ;;
    esac
    printf '%s: flags=8<%s> mtu 1500\n\taddress: %s\n\tinet %s netmask %s\n' \
        "$label" "$flags" "$link" "$ipv4" "$mask"
}
"""


def script(name):
    return (HERE / name).read_text(encoding="ascii")


def offline_copy(name):
    text = script(name)
    if name == PREFLIGHT:
        text = text.replace('test -f "$adapter/gr86-native-vp0.sh"',
                            'test "$condition" != no_board')
        text = text.replace("test -x /sbin/ifconfig", 'test "$condition" != no_tool')
        text = PREPARE + text.replace("/sbin/ifconfig", "gr86_test_lookup")
    else:
        text = text.replace('test -f "$base/$service"', 'test "$condition" != missing')
        text = text.replace('test -x "$base/$service"', 'test "$condition" != no_execute')
        text = text.replace('test -r "$adapter/$probe"', 'test "$condition" != no_probe')
        text = text.replace("/bin/sh " + ADAPTER + "/" + PREFLIGHT + " verify",
                            'test "$condition" = ok')
        text = text.replace('>> "$log"', '>&2')
        text = text.replace(">> /dev/shmem/platform/gr86_network_adapter.log", '>&2')
        text = ARGV + text.replace("\nexec ", "\ngr86_test_terminal ")
    assert ">>" not in text
    operations = text.replace("gr86_test_terminal /sbin/", "gr86_test_terminal ")
    assert not re.search(r"(?:^|[\s(])(?:exec\s|/bin/sh\s|/sbin/(?:ifconfig|io-pkt))", operations)
    return text


def checks(shell):
    snippets = {name: offline_copy(name) for name in FILES}
    for name in FILES:
        subprocess.run([*shell, "-n", str(HERE / name)], check=True)
    tests = 0

    def run(name, args, condition="ok", as_name=None):
        nonlocal tests
        tests += 1
        return subprocess.run(
            [*shell, "-c", snippets[name], ADAPTER + "/" + (as_name or name), *args],
            env={"PATH": "/no-tools", "condition": condition, "LC_ALL": "C"},
            capture_output=True, text=True, timeout=3,
        )

    def terminal(result, name, argv, probe=None):
        assert result.returncode == 37
        path, library, *rest = result.stdout.split("\0")
        assert rest == [name, *argv, ""]
        if name in PROBES:
            dirs = path.split(":")
            assert dirs[0] == BASE and ADAPTER not in dirs
            assert all(d.startswith("/") and d != "." for d in dirs)
        assert library == (ADAPTER + "/" + probe if probe else "")

    for name, probe in PROBES.items():
        normal = BUS if name == "bus_proxy" else []
        r = run(LAUNCH, normal, as_name=name)
        terminal(r, name, normal, probe)
        assert ("GR86_BUSPROXY_NATIVE_VP0=attempt" in r.stderr) == bool(normal)
        for fault in ("no_execute", "missing"):
            r = run(LAUNCH, normal, fault, name)
            assert r.returncode == 126 and not r.stdout
        r = run(LAUNCH, normal, "no_probe", name)
        terminal(r, name, normal)
        assert "GR86_NATIVE_PROBE=" in r.stderr
        for extra in ([""], ["one two", "*", "-n", " "], [*normal, "extra"]):
            r = run(LAUNCH, extra, as_name=name)
            terminal(r, name, extra)
            assert not r.stderr
    for i in range(len(BUS)):
        args = BUS.copy()
        args[i] += "!"
        r = run(LAUNCH, args, as_name="bus_proxy")
        terminal(r, "bus_proxy", args)
        assert not r.stderr
    for bad in (LAUNCH, "gpuhighpri3", "WindowRouter", "PBM", "PSM"):
        r = run(LAUNCH, [], as_name=bad)
        assert r.returncode == 126 and not r.stdout
    for args, category in ((ADDRESS, "ADDRESS"), (OPTIONS, "OPTIONS")):
        r = run(IFCONFIG, args)
        terminal(r, "/sbin/ifconfig", args)
        assert r.stderr.strip() == "GR86_NATIVE_VP0_" + category + "=attempt"
        for i in range(len(args)):
            changed = args.copy()
            changed[i] += "!"
            r = run(IFCONFIG, changed)
            terminal(r, "/sbin/ifconfig", changed)
            assert not r.stderr
    for args in (["vp1", *ADDRESS[1:]], ["vt0"], ["vp0"], ["-a"], []):
        r = run(IFCONFIG, args)
        terminal(r, "/sbin/ifconfig", args)
        assert not r.stderr
    for condition, code in (("ok", 0), ("failed", 1)):
        r = run(STACK, QVM, condition)
        assert r.returncode == code
        assert r.stderr.strip() == "GR86_NETWORK_VIRTIO_STACK_PRESENT=" + str(1-code)
    for i in range(len(QVM)):
        args = QVM.copy()
        args[i] += "!"
        r = run(STACK, args)
        terminal(r, "/sbin/io-pkt-v6-hc", args)
        assert not r.stderr
    for fault, result, moves in (
        ("ok", "verified", 1), ("alternate", "verified", 1),
        ("no_board", "board", 0), ("no_tool", "board", 0),
        ("missing", "vt0-missing", 0), ("occupied", "target-occupied", 0),
        ("name", "vt0-name", 0), ("down", "vt0-down", 0),
        ("wrong_link", "vt0-link-address", 0), ("ipv4", "vt0-ipv4", 0),
        ("prefix", "vt0-ipv4", 0), ("stale", "source-still-present", 1),
        ("post_missing", "vp0-missing", 1), ("post_down", "vp0-down", 1),
        ("post_mismatch", "vp0-link-address", 1), ("rejected", "rename", 1),
    ):
        r = run(PREFLIGHT, ["prepare"], fault)
        assert r.stdout.strip() == "GR86_NATIVE_VP0=" + result, fault
        assert r.stderr.strip() == "moves=" + str(moves)
        assert r.returncode == (0 if result == "verified" else 1)
    for args in (["verify"], [], ["vp0"], ["prepare", "unexpected"]):
        r = run(PREFLIGHT, args)
        assert r.returncode == (0 if args == ["verify"] else 1)
        assert r.stderr.strip() == "moves=0"
    print(shell[0], tests, "offline shell checks passed")


if __name__ == "__main__":
    checks(["/bin/sh"])
    checks(["/bin/bash", "--posix"])
    for candidate in ("ksh", "mksh"):
        path = shutil.which(candidate)
        if path:
            checks([path])
