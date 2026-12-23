"""Regression coverage for selecting the A14 meter head and publishing complete frames."""
import io
import json
from pathlib import Path
import socket
import struct
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import native_meter


class NativeMeterTest(unittest.TestCase):
    def test_monitor_disconnect_is_normal_only_after_session_stop(self):
        with tempfile.TemporaryDirectory() as tmp, patch("native_meter.socket"), \
                patch("native_meter.mirror", side_effect=BrokenPipeError):
            control = Path(tmp)
            session = control / "session.json"
            with self.assertRaises(BrokenPipeError):
                native_meter.capture(control)
            session.write_text('{"state":"ready"}')
            with self.assertRaises(BrokenPipeError):
                native_meter.capture(control)
            session.write_text('{"state":"stopped"}')
            native_meter.capture(control)

    def test_only_complete_meter_frames_are_published(self):
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as worker:
            control = Path(tmp)
            published = control / native_meter.FRAME_NAME
            client, server = socket.socketpair()
            with client, server, client.makefile("rwb") as qmp, server.makefile("rwb") as fixture:
                client.settimeout(5)
                server.settimeout(5)
                fixture.write(b'{"QMP":{}}\n')
                fixture.flush()
                done = worker.submit(native_meter.mirror, qmp, control)
                self.assertEqual(json.loads(fixture.readline())["execute"], "qmp_capabilities")
                fixture.write(b'{"event":"RESET"}\n{"return":{}}\n')
                fixture.flush()
                frame = native_meter.METER_HEADER + bytes([37, 53, 71]) * (480 * 272)
                black = native_meter.METER_HEADER + bytes(480 * 272 * 3)
                changed = frame[:-3] + bytes([121, 9, 44])
                for image, expected in ((b"P6\n640 480\n255\n", None),
                                        (frame[:-1], None), (black, None),
                                        (frame, black), (frame, frame),
                                        (changed, frame), (black, changed)):
                    query = json.loads(fixture.readline())
                    self.assertEqual(query["execute"], "screendump")
                    args = query["arguments"]
                    self.assertEqual((args["device"], args["head"], args["format"]),
                                     ("gr86paired", 2, "ppm"))
                    self.assertEqual(published.read_bytes() if published.exists() else None, expected)
                    self.assertEqual((control / native_meter.FIRST_VISIBLE_FRAME).exists(),
                                     expected in (frame, changed))
                    Path(args["filename"]).write_bytes(image)
                    fixture.write(b'{"return":{}}\n')
                    fixture.flush()
                self.assertEqual(json.loads(fixture.readline())["execute"], "screendump")
                self.assertEqual(published.read_bytes(), black)
                self.assertEqual((control / native_meter.FIRST_VISIBLE_FRAME).read_bytes(), frame)
                fixture.write(b'{"error":{"desc":"test complete"}}\n')
                fixture.flush()
                with self.assertRaisesRegex(ValueError, "test complete"):
                    done.result(timeout=5)
                self.assertFalse(published.with_suffix(".ppm.new").exists())


class RendererFramesTest(unittest.TestCase):
    BLACK = bytes(native_meter.RGBA_BYTES)

    @staticmethod
    def rgba(r, g, b):
        return bytes([r, g, b, 255]) * (272 * 480)

    @staticmethod
    def expected(r, g, b):
        return native_meter.NATIVE_HEADER + bytes([r, g, b]) * (272 * 480)

    def write(self, disk, generation, slot, slots):
        disk.seek(native_meter.SECTOR)
        disk.write(struct.pack("<4I", generation, slot, 272, 480))
        for index, pixels in enumerate(slots):
            disk.seek(2 * native_meter.SECTOR + index * native_meter.RGBA_BYTES)
            disk.write(pixels)

    def test_same_slot_next_generation_reads_new_frame(self):
        disk = io.BytesIO()
        frames = native_meter.RendererFrames(disk)
        self.write(disk, 1, 0, (self.rgba(10, 20, 30), self.BLACK))
        self.assertEqual(frames.read(), self.expected(10, 20, 30))
        self.write(disk, 2, 0, (self.rgba(200, 100, 50), self.BLACK))
        self.assertEqual(frames.read(), self.expected(200, 100, 50))

    def test_black_current_slot_falls_back_to_drawn_slot(self):
        disk = io.BytesIO()
        self.write(disk, 1, 1, (self.rgba(7, 8, 9), self.BLACK))
        self.assertEqual(native_meter.RendererFrames(disk).read(), self.expected(7, 8, 9))


if __name__ == "__main__":
    unittest.main()
