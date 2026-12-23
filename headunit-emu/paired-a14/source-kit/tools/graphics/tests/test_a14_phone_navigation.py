"""In-memory tests for the isolated Phone dialog shortcut."""
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_controls as controls


class PhoneShortcutTests(unittest.TestCase):
    def test_only_an_explicit_request_at_the_prompt_on_an_isolated_boot(self):
        for virtual in (False, True):
            for surface in ("home", "other", "phone-add", "phone-wait"):
                for action in (None, b"YES", b"ADD_DEVICE", b"ADD_DEVICE_MORE", b"CANCEL_ADD"):
                    with self.subTest(virtual=virtual, surface=surface, action=action):
                        with patch.object(controls.Navigation, "publish"), patch.object(
                                controls, "identify", return_value=surface):
                            nav = controls.Navigation(MagicMock(), virtual_controller=virtual)
                            nav.pending = action
                            expected = ((215, 292) if virtual and surface == "phone-add"
                                        and action == b"ADD_DEVICE" else None)
                            if virtual and surface == "phone-wait" and action == b"CANCEL_ADD":
                                expected = (400, 420)
                            self.assertEqual(nav.observe(None, False), expected)
                            self.assertIsNone(nav.observe(None, False))

    def test_incomplete_frame_never_matches(self):
        self.assertEqual(controls.identify(None, False), "other")
        self.assertEqual(controls.identify(b"P6\n800 480\n255\n", False), "other")
