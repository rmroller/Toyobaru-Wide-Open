"""Write one short PCM WAV per media.json track into the tmpfs at /media/usb-gr86mock/<album>/."""
import ast
import math
import os
import struct
import wave

ROOT = "/media/usb-gr86mock"
RATE, SECONDS = 22050, 2
with open("/tmp/gr86-mock/media.json") as f:
    tracks = ast.literal_eval(f.read())["tracks"]  # no json module in the guest Python
for n, track in enumerate(tracks):
    folder = os.path.join(ROOT, track["album"])
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "%02d %s.wav" % (track["track"], track["title"]))
    tone = 220.0 * (1 + n / 4.0)
    frames = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * tone * i / RATE)))
                      for i in range(RATE * SECONDS))
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(frames)
print("WAVS %d in %s" % (len(tracks), ROOT))
