"""Synthetic proc tables only. The production snippet is never run as-is."""

from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "tools/graphics/stock_systemd_adapter/observe/phone-services.sh"
UNIX = "Num RefCount Protocol Flags Type St Inode Path\n"
TCP = "sl local_address rem_address st tx_queue rx_queue tr tm->when retrnsmt uid timeout inode\n"
AAAM = "/tmp/AAAM_plugin_sock"
CTRL = "@/tmp/Socket_CarPlaylib"


def stream(name, inode=85, flags="00010000", kind="0001", state="01"):
    return f"00000000: 00000002 00000000 {flags} {kind} {state} {inode} {name}\n"


def tcp(address, port="1B58", state="0A"):
    remote = "0" * len(address)
    return f"0: {address}:{port} {remote}:0000 {state} 0:0 0:0 0 0 0 654321\n"


def ports(ev4=0, ev6=0, screen4=0, screen6=0, udp4=0, udp6=0):
    return (f"GR86_PROJECTION_PORTS t=30 tcp5001_v4={ev4} tcp5001_v6={ev6} "
            f"tcp6030_v4={screen4} tcp6030_v6={screen6} udp6020_v4={udp4} udp6020_v6={udp6}\n")


@unittest.skipUnless(shutil.which("sh") and shutil.which("awk"), "requires POSIX sh and awk")
class PhoneServicesTests(unittest.TestCase):
    def observe(self, unix=UNIX, tcp4=TCP, tcp6=TCP, *, udp4=TCP, udp6=TCP, board=False, uptime="30"):
        # Replace all absolute inventory targets before starting the shell.
        # A regular fixture represents the character-device existence check.
        text = SCRIPT.read_text(encoding="ascii")
        for original, fixture in (
            ("/proc/net/unix", "unix"), ("/proc/net/tcp6", "tcp6"),
            ("/proc/net/tcp", "tcp4"), ("/proc/net/udp6", "udp6"),
            ("/proc/net/udp", "udp4"), ("/sys/module/hydra_core", "hydra"),
            ("test -c /dev/ptap", "test -f ptap"), ("/usr/bin/awk", "awk"),
        ):
            self.assertIn(original, text)
            text = text.replace(original, fixture)
        for forbidden in ("/proc/", "/sys/", "/dev/ptap"):
            self.assertNotIn(forbidden, text)
        with TemporaryDirectory(dir=ROOT / "tmp") as work:
            here = Path(work)
            for name, content in (("unix", unix), ("tcp4", tcp4), ("tcp6", tcp6),
                                  ("udp4", udp4), ("udp6", udp6)):
                if content is not None:
                    (here / name).write_bytes(content.encode("ascii"))
            if board:
                (here / "hydra").mkdir()
                (here / "ptap").touch()
            (here / "snippet").write_bytes(text.encode("ascii"))
            (here / "snapshot").write_bytes(b"prior\n")
            fixture = (f"uptime_seconds={shlex.quote(uptime)} out=snapshot hydra=prior\n"
                       '. ./snippet\ntest "$hydra" = prior\n')
            result = subprocess.run(
                ["sh", "-eu", "-s"], input=fixture.encode("ascii"),
                cwd=here, capture_output=True, timeout=10, check=True,
            )
            self.assertEqual((result.stdout, result.stderr), (b"", b""))
            data = (here / "snapshot").read_text(encoding="ascii")
            self.assertTrue(data.startswith("prior\n"))
            return data[len("prior\n"):]

    def test_named_listener_and_connected_child(self):
        unix = UNIX + stream(AAAM) + stream(CTRL, 86)
        unix += stream(CTRL, 87, "00000000", state="03")
        unix += stream(CTRL, 88, "00000000", state="03")
        got = self.observe(unix, TCP + tcp("010200C0"), TCP + tcp("0" * 32), board=True)
        self.assertEqual(got, "GR86_PHONE_SERVICES t=30 hydra=1 ptap=1 aaam_listen=1 "
                         "control_listen=1 control_accepted=2 tcp7000_v4=1 tcp7000_v6=1 "
                         "owner=unknown client=unknown\n" + ports())

    def test_exact_names_states_and_cardinality(self):
        unix = UNIX + stream(CTRL) + stream(CTRL, 0, "00000000", state="02")
        unix += stream(AAAM, flags="00000000") + stream(AAAM, kind="0002")
        for name in ("@" + AAAM, CTRL[1:], CTRL + "@", CTRL + " ", AAAM + " tag", AAAM + ".dup"):
            unix += stream(name)
        got = self.observe(unix)
        self.assertEqual(got, "GR86_PHONE_SERVICES t=30 hydra=0 ptap=0 aaam_listen=0 "
                         "control_listen=1 control_accepted=0 tcp7000_v4=0 tcp7000_v6=0 "
                         "owner=unknown client=unknown\n" + ports())

    def test_incomplete_control_evidence(self):
        child = stream(CTRL, 86, "00000000", state="03")
        for rows in ("", child, stream(CTRL, 86) + child, stream(CTRL) + child + child,
                     stream(CTRL) + stream(CTRL, 0, "00000000", state="03"),
                     stream(CTRL) + stream(CTRL, 87) + child):
            with self.subTest(rows=rows):
                self.assertIn(" control_accepted=unknown ", self.observe(UNIX + rows))

    def test_tcp_excludes_other_binds_and_states(self):
        v4 = TCP + tcp("00000000") + tcp("010200c0") + tcp("0100007F") + tcp("020200C0")
        v4 += tcp("010200C0", state="01") + tcp("00000000", port="1B59") + tcp("0" * 32)
        v6 = TCP + tcp("0" * 16 + "FFFF0000010200C0") + tcp("0" * 24 + "01000000")
        v6 += tcp("0" * 16 + "FFFF0000020200C0") + tcp("00000000")
        self.assertIn(" tcp7000_v4=2 tcp7000_v6=1 ", self.observe(tcp4=v4, tcp6=v6))

    def test_projection_ports_are_local_only_and_family_specific(self):
        v4, v6 = "00000000", "0" * 32
        event, screen, timing = (f"{n:04X}" for n in (5001, 6030, 6020))
        tcp4 = TCP + tcp(v4, event) + tcp("0100007F", event) + tcp(v4, screen.lower(), "0a")
        tcp4 += tcp(v4, screen, "01") + tcp(v6, event) + tcp(v4, timing)
        tcp6 = TCP + tcp(v6, screen) + tcp(v4, event) + tcp(v6, event, "06")
        tcp6 += tcp(v6, "1234").replace(":0000 ", f":{event} ")
        udp4 = TCP + tcp(v4, timing, "07") + tcp("010200C0", timing, "01")
        udp4 += tcp(v4, timing, "0A") + tcp(v4, event, "07") + tcp(v6, timing, "07")
        udp6 = TCP + tcp(v6, timing, "01") + tcp(v6, "1234", "01").replace(":0000 ", f":{timing} ")
        got = self.observe(tcp4=tcp4, tcp6=tcp6, udp4=udp4, udp6=udp6)
        self.assertEqual(got.splitlines(keepends=True)[1:], [ports(2, 0, 1, 1, 2, 1)])
        self.assertIn(" tcp7000_v4=0 tcp7000_v6=0 ", got)

    def test_projection_unknowns_do_not_erase_other_tables(self):
        for invalid in (None, "", "wrong header\n"):
            a = self.observe(tcp4=invalid, udp6=invalid)
            self.assertTrue(a.endswith(ports("unknown", 0, "unknown", 0, 0, "unknown")))
            b = self.observe(tcp6=invalid, udp4=invalid)
            self.assertTrue(b.endswith(ports(0, "unknown", 0, "unknown", "unknown", 0)))

    def test_missing_or_unreadable_format_is_unknown_per_table(self):
        for invalid in (None, "", "unrecognized header\n"):
            got = self.observe(invalid, TCP, invalid)
            self.assertIn(" aaam_listen=unknown control_listen=unknown control_accepted=unknown "
                          "tcp7000_v4=0 tcp7000_v6=unknown ", got)
            self.assertIn(" tcp7000_v4=unknown tcp7000_v6=0 ", self.observe(tcp4=invalid))

    def test_invalid_uptime_never_echoed(self):
        for value in ("", "7\nbad", "123456789012"):
            self.assertEqual(self.observe(uptime=value), "")


if __name__ == "__main__":
    unittest.main()
