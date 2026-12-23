"""Offline fixtures for the aggregate player observer. Never run it as-is."""

import os
from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "tools/graphics/stock_systemd_adapter/observe/player-status.sh"
HEADER = "Num RefCount Protocol Flags Type St Inode Path\n"
SERVER = "/tmp/iAP2_Server"
OVER = "/tmp/iAP2_Over_CarPlay"
INACTIVE = "LoadState=loaded\nActiveState=inactive\nSubState=dead\nMainPID=0\n"


def running(pid):
    return f"LoadState=loaded\nActiveState=active\nSubState=running\nMainPID={pid}\n"


def endpoint(inode, path="", *, kind="0005", listener=False, state=None):
    flags = "00010000" if listener else "00000000"
    status = state or ("01" if listener else "03")
    return f"00000000: 00000002 00000000 {flags} {kind} {status} {inode} {path}\n"


def expected(broker=1, player=1, usb=1, listen=0, accepted="unknown", held=0, over=0):
    return (f"GR86_PLAYER_STATUS t=30 broker_running={broker} player_running={player} "
            f"usb_root={usb} broker_listen={listen} broker_accepted={accepted} "
            f"player_seqpacket={held} over_listen={over} player_registered=unknown\n")


STUBS = r"""
fixture_lines() {
    while IFS= read -r line; do printf '%s\n' "$line"; done < "$1"
}
fixture_show() {
    test "$1" = show || return 1
    case "$2" in iap2_service.service|ipod-player.service) ;; *) return 1 ;; esac
    fixture_lines "units/$2"
}
fixture_stat() {
    test "$1 $2 $3" = '-L -c %i' || return 1
    shift 3
    for f in "$@"; do
        case "$f" in proc/902/fd/[0-9]*) ;; *) return 1 ;; esac
        fixture_lines "$f" || return 1
    done
    if test "$restart" = 1; then : > stale; fi
}
test() {
    if command test "$1" = proc/902/exe && command test -e stale; then return 1; fi
    command test "$@"
}
"""


@unittest.skipUnless(shutil.which("sh") and shutil.which("awk"), "requires sh and awk")
class PlayerStatusTests(unittest.TestCase):
    def observe(self, unix=HEADER, *, broker=running(901), player=running(902),
                usb="09", fds=(801,), wrong_image=False, restart=False, uptime="30"):
        source = SCRIPT.read_text(encoding="ascii")
        for before, after in (
            ("/bin/systemctl", "fixture_show"), ("/bin/stat", "fixture_stat"),
            ("/usr/bin/awk", "awk"), ("/proc/", "proc/"), ("/sys/", "sys/"),
            ("/bin/iap2_service", "bin/iap2_service"),
            ("/bin/iPodPlayerCore.out", "bin/iPodPlayerCore.out"),
            ('test -S "$fd"', 'test -f "$fd"'),
        ):
            self.assertIn(before, source)
            source = source.replace(before, after)
        for forbidden in ("/proc/", "/sys/", "systemctl ", "/bin/stat", "/dev/tty"):
            self.assertNotIn(forbidden, source)
        with TemporaryDirectory(dir=ROOT / "tmp") as work:
            here = Path(work)

            def put(name, value):
                path = here / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value.encode("ascii"))
                return path

            for pid, image, unit, state in (
                (901, "iap2_service", "iap2_service", broker),
                (902, "iPodPlayerCore.out", "ipod-player", player),
            ):
                if state is not None:
                    put(f"units/{unit}.service", state)
                binary = put(f"bin/{image}", "")
                proc = here / f"proc/{pid}"
                proc.mkdir(parents=True)
                if pid == 902 and wrong_image:
                    put("proc/902/exe", "")
                else:
                    os.link(binary, proc / "exe")
            if usb is not None:
                put("sys/bus/usb/devices/usb1-suffix/bDeviceClass", "09\n")
                if usb:
                    put("sys/bus/usb/devices/usb1/bDeviceClass", usb + "\n")
            if unix is not None:
                put("proc/net/unix", unix)
            if fds is not None:
                for i, num in enumerate(fds):
                    put(f"proc/902/fd/{i}", f"{num}\n")
            put("snapshot", "prior\n")
            put("snippet", source)
            run = STUBS + f"uptime_seconds={shlex.quote(uptime)} out=snapshot held=prior restart={int(restart)}\n"
            run += 'set -- prior\n. ./snippet\ntest "$held/$1" = prior/prior\n'
            result = subprocess.run(["sh", "-efu", "-s"], input=run.encode("ascii"),
                                    cwd=here, capture_output=True, timeout=10, check=True,
                                    env=dict(os.environ, TMPDIR=work, TEMP=work, TMP=work))
            self.assertEqual((result.stdout, result.stderr), (b"", b""))
            text = (here / "snapshot").read_text(encoding="ascii")
            self.assertTrue(text.startswith("prior\n"))
            return text[len("prior\n"):]

    def test_independent_observations_are_not_registration(self):
        table = HEADER + endpoint(530, SERVER, listener=True) + endpoint(531, SERVER)
        table += endpoint(532, SERVER) + endpoint(801) + endpoint(802, kind="0001")
        table += endpoint(999) + endpoint(803, state="02")
        self.assertEqual(self.observe(table, fds=(801, 801, 802, 803)),
                         expected(listen=1, accepted=2, held=1))

    def test_rejects_wrong_socket_type_path_and_state(self):
        table = HEADER + endpoint(531, SERVER, listener=True, kind="0001")
        table += endpoint(532, SERVER, state="02") + endpoint(801, state="01")
        for suffix in ("x", " other", " "):
            table += endpoint(533, SERVER + suffix, listener=True)
        self.assertEqual(self.observe(table), expected())
        table += endpoint(534, SERVER, listener=True)
        self.assertEqual(self.observe(table), expected(listen=1, accepted=0))

    def test_ambiguous_counts(self):
        server = endpoint(530, SERVER, listener=True)
        child = endpoint(531, SERVER)
        for bad in (endpoint(0, SERVER), endpoint(530, SERVER), child + child):
            self.assertEqual(self.observe(HEADER + server + bad), expected(listen=1))
        self.assertEqual(self.observe(HEADER + server + server + child), expected(listen=2))
        self.assertEqual(self.observe(HEADER + endpoint(801) * 2), expected(held="unknown"))

    def test_over_carplay_requires_exact_seqpacket_listener(self):
        table = HEADER + endpoint(530, SERVER, listener=True) + endpoint(531, SERVER)
        table += endpoint(540, "/tmp/AAAM_plugin_sock", kind="0001", listener=True)
        table += endpoint(541, OVER, kind="0001", listener=True)
        table += endpoint(542, OVER, listener=True, state="03")
        table += endpoint(543, OVER, state="01") + endpoint(544, OVER)
        table += endpoint(0, OVER, listener=True)
        for path in ("@" + OVER, OVER.lower(), OVER + ".extra", OVER + " ", OVER + " extra"):
            table += endpoint(545, path, listener=True)
        self.assertEqual(self.observe(table), expected(listen=1, accepted=1))
        table += endpoint(546, OVER, listener=True) * 2
        self.assertEqual(self.observe(table), expected(listen=1, accepted=1, over=1))
        table += endpoint(547, OVER, listener=True)
        self.assertEqual(self.observe(table, player=None, broker=None),
                         expected(broker="unknown", player="unknown", held="unknown",
                                  listen=1, accepted=1, over=2))

    def test_incomplete_inventory_is_unknown(self):
        for bad in (None, "", "not a unix table\n"):
            self.assertEqual(self.observe(bad), expected(listen="unknown", held="unknown", over="unknown"))
        for fds in (None, (), ("not-numeric",)):
            self.assertEqual(self.observe(fds=fds), expected(held="unknown"))
        self.assertEqual(self.observe(usb=None), expected(usb="unknown"))
        self.assertEqual(self.observe(usb=""), expected(usb=0))
        self.assertEqual(self.observe(usb="00"), expected(usb="unknown"))

    def test_unit_and_executable_validation(self):
        for invalid in (None, "", running(902) + "MainPID=902\n", running("902 extra"),
                        running(999), INACTIVE.replace("loaded", "not-found")):
            self.assertEqual(self.observe(player=invalid), expected(player="unknown", held="unknown"))
        self.assertEqual(self.observe(wrong_image=True), expected(player="unknown", held="unknown"))
        self.assertEqual(self.observe(broker=None), expected(broker="unknown"))
        self.assertEqual(self.observe(broker=INACTIVE, player=INACTIVE),
                         expected(broker=0, player=0, held="unknown"))

    def test_invalid_time_never_echoed(self):
        for bad in ("", "12\ntext", "123456789012"):
            self.assertEqual(self.observe(uptime=bad), "")

    def test_player_vanishing_during_inventory_invalidates_its_counts(self):
        table = HEADER + endpoint(530, SERVER, listener=True) + endpoint(801)
        self.assertEqual(self.observe(table, restart=True),
                         expected(player="unknown", listen=1, accepted=0, held="unknown"))


if __name__ == "__main__":
    unittest.main()
