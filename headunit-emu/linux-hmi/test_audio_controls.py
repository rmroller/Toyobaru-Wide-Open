"""Regression checks for the offline audio player and faceplate power control."""
from pathlib import Path
import signal
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "guest"))
from front_panel import FrontPanel
from offline_audio import UsbMedia


class UsbOutputTest(unittest.TestCase):
    def setUp(self):
        # The decoder is mocked on the host. Windows omits these Linux signals.
        for name, number in (("SIGSTOP", 19), ("SIGCONT", 18)):
            self.enterContext(patch.object(signal, name, getattr(signal, name, number), create=True))

    def make_player(self, started):
        player = UsbMedia.__new__(UsbMedia)
        player.process = Mock()
        player.process.poll.return_value = None
        player.started = started
        player.elapsed = 1.5
        player.set_state = Mock()
        player.publish_time = Mock()
        return player

    def test_switch_source_while_playing(self):
        player = self.make_player(started=10)
        decoder = player.process
        player.release_output(12.5)
        self.assertEqual(player.elapsed, 4)
        self.assertIsNone(player.process)
        decoder.terminate.assert_called_once()
        decoder.send_signal.assert_any_call(signal.SIGCONT)
        player.set_state.assert_called_once_with(3)
        player.publish_time.assert_called_once_with(4)
        player.release_output(30)
        self.assertEqual(player.elapsed, 4)

    def test_switch_source_after_pause(self):
        player = self.make_player(started=10)
        decoder = player.process
        player.pause(11)
        decoder.send_signal.assert_called_once_with(signal.SIGSTOP)
        self.assertIs(player.process, decoder)
        player.release_output(40)
        self.assertIsNone(player.process)
        self.assertEqual(player.elapsed, 2.5)
        player.set_state.assert_called_once_with(3)

    def test_track_end_respects_repeat_mode_and_play_order(self):
        for mode, current, next_index in [(0, 2, 0), (1, 2, 2), (2, 1, 2), (0, 1, None)]:
            with self.subTest(mode=mode, current=current):
                player = self.make_player(started=0)
                player.process.returncode = 0
                player.repeat, player.index, player.order = mode, current, [2, 0, 1]
                player.change_track = Mock()
                player.finished(15)
                if next_index is None:
                    player.change_track.assert_not_called()
                    self.assertIsNone(player.process)
                    player.set_state.assert_called_once_with(3)
                else:
                    player.change_track.assert_called_once_with(next_index, 15, True)

    def test_shuffle_keeps_current_track_and_includes_each_track_once(self):
        player = self.make_player(started=None)
        player.tracks = [("A.wav", 10), ("B.wav", 20), ("C.wav", 30)]
        player.index = 1
        player.shuffle = 1
        player.set_order()
        self.assertEqual(player.order[0], 1)
        self.assertCountEqual(player.order, [0, 1, 2])
        player.shuffle = 0
        player.set_order()
        self.assertEqual(player.order, [0, 1, 2])

    def test_seek_while_paused_clamps_both_ends(self):
        player = self.make_player(started=None)
        player.tracks, player.index = [("A.wav", 10)], 0
        player.play = Mock()
        player.seek(30, 15)
        self.assertEqual(player.elapsed, 10)
        player.seek(-20, 16)
        self.assertEqual(player.elapsed, 0)
        player.play.assert_not_called()


class PowerControlTest(unittest.TestCase):
    def make_panel(self):
        panel = FrontPanel.__new__(FrontPanel)
        panel.audio_off = False
        panel.muted_before_off = False
        panel.send = Mock(return_value=True)
        return panel

    def test_wake_restores_the_previous_mixer_switch(self):
        for muted in (False, True):
            with self.subTest(muted=muted):
                panel = self.make_panel()
                switch = b"[off]" if muted else b"[on]"
                with patch("front_panel.subprocess.check_output",
                           side_effect=[b"[94%] " + switch, b"[94%] [off]", b"[94%] " + switch]) as mixer:
                    panel.activate("POWER", 1.3)
                    self.assertTrue(panel.audio_off)
                    panel.activate("POWER")
                self.assertFalse(panel.audio_off)
                self.assertEqual([call.args[0][-1] for call in mixer.call_args_list],
                                 ["Audio Output Volume Control", "mute", "mute" if muted else "unmute"])
                self.assertEqual([call.args[0] for call in panel.send.call_args_list], ["SCREENOFF", "HOME"])

    def test_failed_mixer_read_leaves_power_on(self):
        panel = self.make_panel()
        with patch("front_panel.subprocess.check_output", side_effect=subprocess.CalledProcessError(1, "amixer")):
            panel.activate("POWER", 1.2)
        self.assertFalse(panel.audio_off)
        panel.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
