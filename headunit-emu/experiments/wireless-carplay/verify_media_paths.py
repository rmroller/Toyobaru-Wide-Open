"""Construction-level media/touch probes (plan scope decision 3).

Guest verifier (python-3.4-safe), run after verify_wireless_session.py in the
same boot. Proves the stock media/touch path pieces exist and construct in the
bench guest: gst-inspect-1.0 element presence, gst_parse_launch construction of
the stock carplay.cfg gstreamer-video-pipeline string (surface-id 5633,
construction only — no compositor), alsalib resolution of the cfg's ALSA
device names, and the wl-touch config readout (surface 41, layer 3001). Live
compositor/audio/touch activation stays [GAP -> paired VM or hardware].
Marker: GR86_MEDIA_PATHS_PROBED.
"""
import ctypes as C
import os
from pathlib import Path
import subprocess

PIPELINE = (b"h264parse ! mfxdecode live-mode=true ! video/x-raw(memory:DMABuf),format=BGRA ! "
            b"waylandsink sync=false qos=false use-subsurface=false surface-id=5633")


def gst_elements():
    env = dict(os.environ, GST_REGISTRY_1_0="/tmp/gst-registry-bench.bin", HOME="/tmp")
    for element in ("h264parse", "mfxdecode", "waylandsink"):
        process = subprocess.Popen(["gst-inspect-1.0", element], env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = process.communicate()[0].decode(errors="replace")
        print("media gst-inspect-1.0 {}: {}".format(
            element, "present" if process.returncode == 0 else
            "MISSING ({})".format(output.strip().splitlines()[-1] if output.strip() else "no output")))


def gst_pipeline():
    gst = C.CDLL("libgstreamer-1.0.so.0")
    glib = C.CDLL("libglib-2.0.so.0")
    gst.gst_init(None, None)
    parse = gst.gst_parse_launch
    parse.restype = C.c_void_p
    parse.argtypes = [C.c_char_p, C.POINTER(C.c_void_p)]
    error = C.c_void_p()
    result = parse(PIPELINE, C.byref(error))
    if result:
        print("media gst_parse_launch constructed the stock carplay.cfg pipeline "
              "(h264parse ! mfxdecode ! BGRA DMABuf ! waylandsink surface-id=5633)")
        gst.gst_object_unref(C.c_void_p(result))
    else:
        message = "unknown"
        if error:
            # GError: guint32 domain, gint code, gchar *message
            message = C.cast(C.cast(error, C.POINTER(C.c_void_p))[2],
                             C.c_char_p).value.decode(errors="replace")
            glib.g_error_free(error)
        print("media gst_parse_launch could not construct the stock pipeline: {}".format(message))


def alsa_devices():
    asound = C.CDLL("libasound.so.2")
    asound.snd_strerror.restype = C.c_char_p
    for name, stream in (("BASE_playback", 0), ("USBHF_playback", 0), ("MIC_capture_ec", 1)):
        handle = C.c_void_p()
        rc = asound.snd_pcm_open(C.byref(handle), name.encode(), stream, 1)
        print("media alsalib snd_pcm_open {} ({}): rc={} {}".format(
            name, "playback" if stream == 0 else "capture", rc,
            asound.snd_strerror(rc).decode(errors="replace") if rc else "resolved"))
        if rc == 0:
            asound.snd_pcm_close(handle)


def touch_config():
    for line in Path("/etc/pfcfg/carplay.cfg").read_text().splitlines():
        if line.startswith("wl-touch-"):
            print("media cfg", line.split("#")[0].strip())


def main():
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    gst_elements()
    gst_pipeline()
    alsa_devices()
    touch_config()
    print("GR86_MEDIA_PATHS_PROBED (construction level; live compositor/audio/touch stays GAP)")


if __name__ == "__main__":
    main()
