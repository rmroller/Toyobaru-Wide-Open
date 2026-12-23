"""Start a14_mock.py detached, with the service-bus environment of a running stock HMI server."""
import os
import subprocess
import sys

BASE = "/tmp/gr86-mock"
features = sys.argv[1]
env, source = dict(os.environ), "agent shell"
for name in ("audioapp_ps", "ipod_ps", "btaudio_ps"):
    pid = subprocess.run(["pidof", name], stdout=subprocess.PIPE).stdout.split()
    if pid:
        with open("/proc/%s/environ" % pid[0].decode(), "rb") as f:
            source = name
            env = dict(item.decode().split("=", 1) for item in f.read().split(b"\0") if b"=" in item)
        break
env["PYTHONUNBUFFERED"] = "1"
with open(BASE + "/mock.log", "wb") as out:
    proc = subprocess.Popen(["python3", BASE + "/a14_mock.py", "--features", features], cwd=BASE, env=env,
                            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
with open(BASE + "/mock.pid", "w") as f:
    f.write(str(proc.pid))
print("LAUNCHED pid=%d env-from=%s" % (proc.pid, source))
