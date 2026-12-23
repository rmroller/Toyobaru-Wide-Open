"""Only fixed labels, attempt numbers and relative times may reach disk."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
    from a14_projection_progress import Progress


class ProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = Path(__file__).resolve().parents[3] / "tmp"
        work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=tmp)))
        self.run_dir = work / "qnx-linux-vmvga-runs" / "qnx-linux-vmvga.fixture1"
        self.run_dir.mkdir(parents=True)
        self.progress = Progress(self.run_dir, time.monotonic())

    def state(self):
        return json.loads((self.run_dir/"paired-progress.json").read_bytes())

    def test_attempt_and_cleanup_failures_remain_distinguishable(self):
        progress = self.progress
        progress.record("waiting_virtual_channel", 0)
        self.assertEqual(self.state()["attempt"], 0)
        progress.record("phone_accepted", 1)
        progress.record("ap_start", 1, "unconfirmed")
        progress.record("closing_channel", 1, "timeout_unknown")
        progress.record("worker_done", 1)
        state = self.state()
        self.assertEqual((state["first_stop"], state["result"]), ("ap_start", "unconfirmed"))
        self.assertEqual(set(state["observations_ms"]), {"phone_accepted", "worker_done"})
        progress.record("virtual_channel", 2)
        self.assertIsNone(self.state()["first_stop"])
        self.assertEqual(set(self.state()["observations_ms"]), {"virtual_channel"})

    def test_no_unknown_label_or_free_text_reaches_the_file(self):
        self.progress.record("PRIVATE", 1)
        self.progress.record("phone_accepted", True)
        self.progress.record("ap_start", 1, "PRIVATE")
        self.assertEqual(list(self.run_dir.iterdir()), [])

    def test_held_snapshot_does_not_interrupt_the_session(self):
        self.progress.record("phone_exchange", 1)
        with patch.object(Path, "replace", side_effect=PermissionError("fixture")):
            self.progress.record("phone_accepted", 1)
        self.assertEqual(self.state()["last"], "phone_exchange")
        self.assertEqual(len(list(self.run_dir.iterdir())), 1)
        self.progress.record("ap_start", 1)
        self.assertIn("phone_accepted", self.state()["observations_ms"])
