"""Exercise only the SDP sampler with synthetic files under GR86/tmp."""

import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "tools/graphics/stock_systemd_adapter/observe/sdp-counts.sh"
FIELDS = (
    "start incoming allowed server server_cfm gap request config_in config_cfm "
    "configured confirm opened failed notify search attributes dispatch build submit written close "
    "response auto_reply conn_reply result_ok result_no config_out signals queued credit_check "
    "shim_tx hci_tx hci_done chan_done reserve header"
).split()
COOP = ("iap_submit iap_indication tel_update coop_activate coop_reply apple_check "
        "iap_control coop_request iap_plan iap_request").split()
ROWS = [f"libwcm.fixture gr86_{key} {index}\n" for index, key in enumerate(FIELDS)]
ROWS += [f"{'libwcm' if index < 2 else 'libwccm'}.fixture gr86_{key} {index}\n"
         for index, key in enumerate(COOP)]
EXPECTED = "GR86_SDP_COUNTS t=37" + "".join(
    f" {key}={index}" for index, key in enumerate(FIELDS)
) + "\nGR86_COOP_COUNTS t=37" + "".join(
    f" {key}={index}" for index, key in enumerate(COOP)
) + "\n"
UNKNOWN = "GR86_SDP_OBSERVER state=unknown\n"


@unittest.skipUnless(all(shutil.which(cmd) for cmd in ("sh", "cat", "awk")), "requires sh, cat and awk")
class SdpCountsTests(unittest.TestCase):
    def sample(self, records=ROWS, *, cmdline="gr86.controller_fixture=1", uptime="37.91 4.75",
               ready=True, recording="0", enabled="1", emulator=True, debug=False):
        source = SCRIPT.read_text(encoding="ascii")
        # Leave the actual admission checks, sample function and dispatch in place.
        # Never pass the trace setup or teardown functions to a shell.
        source = source[:source.index("\ncleanup() {")] + source[source.index("\nsample() {"):]
        for original, fixture in (
            ("#!/bin/sh", ""), ("/dev/null", "errors"), ("/usr/lib64/libwcm.so", "libwcm.fixture"),
            ("/usr/lib64/libwccm.so", "libwccm.fixture"),
            ("/run/gr86-sdp-counts", "state"), ("/proc/cmdline", "cmdline"), ("/proc/uptime", "uptime"),
            ("/opt/gr86-emulator", "emulator"), ("/sys/kernel/tracing", "tracing"),
            ("/sys/kernel/debug/tracing", "debug-tracing"), ("/bin/cat", "cat"), ("/usr/bin/awk", "awk"),
        ):
            self.assertIn(original, source)
            source = source.replace(original, fixture)
        self.assertNotRegex(source, r"""(?:^|[\s='"(>])/[\w.]|uprobe_events|\b(?:u?mount|mkdir|rmdir|rm)\b""")
        with TemporaryDirectory(dir=ROOT / "tmp") as work:
            here = Path(work)

            def put(name, value):
                path = here / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value.encode("ascii"))

            trace = "debug-tracing" if debug else "tracing"
            instance = f"{trace}/instances/gr86_sdp"
            if emulator:
                (here / "emulator").mkdir()
            put("cmdline", cmdline + "\n")
            put("uptime", uptime + "\n")
            if ready:
                put("state/ready", "")
            put(f"{instance}/tracing_on", recording + "\n")
            put(f"{instance}/events/gr86_sdp/enable", enabled + "\n")
            if records is not None:
                put(f"{trace}/uprobe_profile", "".join(records))
            result = subprocess.run(
                ["sh", "-fu", "-s"], input=("set -- sample\n" + source).encode("ascii"),
                cwd=here, env=dict(os.environ, TMPDIR=work, TMP=work, TEMP=work, LC_ALL="C",
                                   ENV="", BASH_ENV=""),
                capture_output=True, timeout=10,
            )
            self.assertEqual(result.stderr, b"")
            return result.returncode, result.stdout.decode("ascii")

    def test_reports_only_allowlisted_counts_in_order(self):
        noise = ["elsewhere gr86_gap 888\n", "libwcm.fixture unrelated 999\n"]
        for cmdline, debug in (("quiet gr86.controller_fixture=1", False), ("gr86.bench_compare=1", True)):
            with self.subTest(cmdline=cmdline):
                self.assertEqual(self.sample(noise + ROWS[::-1], cmdline=cmdline, debug=debug),
                                 (0, EXPECTED))

    def test_missing_duplicate_and_invalid_counts_are_unknown(self):
        for records in (None, []):
            with self.subTest(records=records):
                self.assertEqual(self.sample(records)[1], UNKNOWN)
        for last in ("", ROWS[-1] * 2, "elsewhere gr86_iap_request 0\n", "libwcm.fixture gr86_iap_request 1\n",
                     "libwccm.fixture gr86_iap_request -1\n", "libwccm.fixture gr86_iap_request 10000000000\n",
                     "libwccm.fixture gr86_iap_request 9 extra\n"):
            with self.subTest(last=last):
                self.assertEqual(self.sample(ROWS[:-1] + [last])[1], UNKNOWN)
        self.assertEqual(self.sample(uptime="invalid")[1], UNKNOWN)
        self.assertEqual(self.sample(ROWS + ["libwcm.fixture gr86_gap invalid\n"])[1], UNKNOWN)

    def test_requires_ready_stopped_enabled_instance(self):
        for settings in ({"ready": False}, {"recording": "1"}, {"enabled": "0"}):
            with self.subTest(settings=settings):
                self.assertEqual(self.sample(**settings), (1, "GR86_SDP_OBSERVER state=inactive\n"))

    def test_refuses_foreign_command_lines_or_missing_emulator(self):
        for cmdline in ("", "quiet", "gr86.controller_fixture=10", "other.gr86.bench_compare=1"):
            with self.subTest(cmdline=cmdline):
                self.assertEqual(self.sample(cmdline=cmdline), (1, ""))
        self.assertEqual(self.sample(emulator=False), (1, ""))

    def test_refuses_phone_checks_even_with_a_fixture(self):
        for cmdline in ("gr86.controller_fixture=1 gr86.phone_link_check=paired",
                        "gr86.phone_link_check=local gr86.bench_compare=1",
                        "gr86.controller_fixture=1 gr86.phone_port_check=1"):
            with self.subTest(cmdline=cmdline):
                self.assertEqual(self.sample(cmdline=cmdline), (1, ""))


if __name__ == "__main__":
    unittest.main()
