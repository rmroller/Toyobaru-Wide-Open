"""A status reader must not decide whether the one-shot exchange succeeds."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a14_paired_receiver import PairedReceiver
from a14_receiver_check import ReceiverCheck


class CheckStatusTests(unittest.TestCase):
    def setUp(self):
        with patch.object(PairedReceiver, "__init__", return_value=None):
            self.check = ReceiverCheck(Path("unused"))
        self.check._stop = Mock()
        self.check._path = Mock()
        self.temp = self.check._path.with_suffix.return_value

    def last(self):
        return json.loads(self.temp.write_text.call_args.args[0])

    def test_live_reader_denies_replace_through_controller_reply(self):
        self.temp.replace.side_effect = [PermissionError(), PermissionError(), None]
        self.check._set(announcement=1, state="exchanging")
        self.assertTrue(self.check._pending)
        self.check._set(get=1)
        self.check._set(http=200, state="replied")
        self.assertFalse(self.check._pending)
        self.assertEqual(self.last(), dict(self.check._status, announcement=1,
                                           get=1, http=200, state="replied"))
        self.assertEqual(self.temp.replace.call_count, 3)

    def test_shutdown_flushes_last_snapshot_after_reader_releases_it(self):
        self.temp.replace.side_effect = [PermissionError(), None]
        self.check._set(state="timeout_unknown")
        with patch.object(PairedReceiver, "close"):
            self.check.close()
        self.assertFalse(self.check._pending)
        self.assertEqual(self.last()["state"], "timeout_unknown")
        self.assertEqual(self.temp.replace.call_count, 2)

    def test_unavailable_storage_never_replaces_an_unwritten_snapshot(self):
        self.temp.write_text.side_effect = OSError("private path")
        self.check._set(state="exchanging")
        with patch.object(PairedReceiver, "close"), patch("builtins.print") as notice:
            self.check.close()
        notice.assert_called_once_with("GR86_PAIRED_RECEIVER report_unavailable=1", flush=True)
        self.temp.replace.assert_not_called()
        self.assertEqual(self.temp.write_text.call_count, 2)

    def test_wrong_status_type_is_not_a_storage_error(self):
        with self.assertRaises(TypeError):
            self.check._set(http=object())


if __name__ == "__main__":
    unittest.main()
