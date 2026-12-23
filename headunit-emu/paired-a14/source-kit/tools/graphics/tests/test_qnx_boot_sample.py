"""Offline tests for concurrent writes on a Docker bind-mounted boot log."""
import errno
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import probe_qnx_vmvga_emmc_dualpair as pair


class BootLogTests(unittest.TestCase):
    def test_transient_followed_by_real_markers(self):
        run, log, guest = Mock(), Mock(), Mock()
        guest.poll.return_value = None
        run.glob.return_value = [log]
        complete = b"".join(b"GR86_TRACE_PATH t=3 errno=0 /dev/shmem/platform/" + name + b"\n"
                            for name in pair.HOST_PATHS)
        log.read_bytes.side_effect = [OSError(61, "no data"), complete[:-1], complete]
        with patch.object(errno, "ENODATA", 61, create=True), patch.object(pair.time, "sleep"), \
                patch.object(pair.time, "monotonic", side_effect=[1, 2, 3]):
            pair.await_host_devices(run, guest, 4)
        self.assertEqual(log.read_bytes.call_count, 3)

    def test_repeated_unavailable_samples_are_unknown(self):
        run, log, guest = Mock(), Mock(), Mock()
        run.glob.return_value = [log]
        guest.poll.return_value = None
        log.read_bytes.side_effect = FileNotFoundError(errno.ENOENT, "missing")
        with patch.object(pair.time, "sleep"), patch.object(pair.time, "monotonic", side_effect=[1, 2]), \
                self.assertRaisesRegex(TimeoutError, "unknown"):
            pair.await_host_devices(run, guest, 2)

    def test_access_denied_remains_an_error(self):
        path = Mock()
        path.read_bytes.side_effect = PermissionError(errno.EACCES, "denied")
        with self.assertRaises(PermissionError):
            pair.boot_sample(path)
