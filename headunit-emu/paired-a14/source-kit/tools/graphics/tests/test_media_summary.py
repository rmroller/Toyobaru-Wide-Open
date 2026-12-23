"""Exercise the guest snapshot snippet only against synthetic socket tables."""

from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "tools/graphics/stock_systemd_adapter/observe/media-summary.sh"
TCP = "sl local_address rem_address st tx_queue rx_queue tr tm->when retrnsmt uid timeout inode\n"
TCP6 = TCP.replace("rem_address", "remote_address")
V4 = "010200C0"
V6 = "0" * 16 + "FFFF0000" + V4


def row(addr, port, state="01", remote=45000):
    peer = "0" * (len(addr) - 8) + "020200C0"
    return f"  8: {addr}:{port:04X} {peer}:{remote:04X} {state} 0:0 0:0 0 0 0 987654\n"


def summary(v4=(0, 0, 0), v6=(0, 0, 0)):
    return (f"GR86_MEDIA_ESTABLISHED t=37 tcp7000_v4={v4[0]} tcp7000_v6={v6[0]} "
            f"tcp5001_v4={v4[1]} tcp5001_v6={v6[1]} tcp6030_v4={v4[2]} tcp6030_v6={v6[2]}\n")


@unittest.skipUnless(shutil.which("sh") and shutil.which("awk"), "requires POSIX sh and awk")
class MediaSummaryTests(unittest.TestCase):
    def observe(self, tcp=TCP, tcp6=TCP6, uptime="37"):
        script = SCRIPT.read_text(encoding="ascii")
        for original, fixture in (("/proc/net/tcp6", "tcp6"), ("/proc/net/tcp", "tcp4"),
                                  ("/usr/bin/awk", "awk")):
            self.assertIn(original, script)
            script = script.replace(original, fixture)
        self.assertNotIn("/proc/", script)
        with TemporaryDirectory(dir=ROOT / "tmp") as work:
            here = Path(work)
            for name, table in (("tcp4", tcp), ("tcp6", tcp6)):
                if table is not None:
                    (here / name).write_bytes(table.encode("ascii"))
            (here / "snapshot").write_bytes(b"previous\n")
            (here / "snippet").write_bytes(script.encode("ascii"))
            wrapper = (f"uptime_seconds={shlex.quote(uptime)} out=snapshot v4=prior\n"
                       'set -- preserved\n. ./snippet\ntest "$1" = preserved && test "$v4" = prior\n')
            result = subprocess.run(["sh", "-eu", "-s"], input=wrapper.encode("ascii"),
                                    cwd=here, capture_output=True, timeout=10, check=True)
            self.assertEqual((result.stdout, result.stderr), (b"", b""))
            data = (here / "snapshot").read_text(encoding="ascii")
            self.assertTrue(data.startswith("previous\n"))
            return data[len("previous\n"):]

    def test_counts_each_family_and_port_without_identifiers(self):
        v4 = TCP + row(V4, 7000) + row(V4, 7000, remote=45001) + row(V4, 6030).lower()
        v6 = TCP6 + row(V6, 7000).lower() + row(V6, 5001) + row(V6, 6030)
        v6 += row(V6, 6030, remote=45001) + row(V6, 6030, remote=45002)
        self.assertEqual(self.observe(v4, v6), summary((2, 0, 1), (1, 1, 3)))

    def test_excludes_wildcard_other_addresses_remote_ports_and_non_established(self):
        v4 = TCP + "".join(row(addr, 7000) for addr in ("00000000", "0100007F", "020200C0", V6))
        v6 = TCP6 + "".join(row(addr, 6030) for addr in ("0" * 32, "0" * 24 + V4, V4))
        for state in ("0A", "02", "03", "06", "08", "1", "001"):
            v4 += row(V4, 5001, state)
            v6 += row(V6, 7000, state)
        v4 += row(V4, 6020, remote=6030)
        v6 += row(V6, 45001, remote=5001)
        self.assertEqual(self.observe(v4, v6), summary())

    def test_empty_tables_and_independent_unknowns(self):
        self.assertEqual(self.observe(), summary())
        unknown = ("unknown",) * 3
        for invalid in (None, "", "bad header\n" + row(V4, 7000)):
            self.assertEqual(self.observe(invalid, TCP6 + row(V6, 5001)),
                             summary(unknown, (0, 1, 0)))
            self.assertEqual(self.observe(TCP + row(V4, 6030), invalid),
                             summary((0, 0, 1), unknown))

    def test_rejects_invalid_timestamps(self):
        for value in ("", "37\nextra", "123456789012"):
            self.assertEqual(self.observe(uptime=value), "")


if __name__ == "__main__":
    unittest.main()
