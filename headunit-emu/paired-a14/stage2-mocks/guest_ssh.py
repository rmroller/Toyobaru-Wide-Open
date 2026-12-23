"""Root SSH/SCP to the emulator's A14 guest on 127.0.0.1:5657 only.

  guest_ssh.py run <script.sh> [timeout]   script travels on stdin, never as an argument
  guest_ssh.py push <local> <remote-dir>   scp -r
  guest_ssh.py pull <remote-file> <local>

PowerShell splits a remote command containing | ; & > and runs the pieces locally,
and Start-Process ssh from the agent shell was seen to kill that shell, so Python owns SSH.
"""
from pathlib import Path
import subprocess
import sys

KEY = Path(__file__).resolve().parents[3] / "local-files/local-data/ssh-pkg-68rg/build/gr86_ssh_key"
OPTS = ["-i", str(KEY), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
        "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=15"]


def call(args, stdin=b"", timeout=60):
    try:
        r = subprocess.run(args, input=stdin, capture_output=True, timeout=timeout,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        sys.stdout.write("guest call timed out after %d s\n" % timeout)
        return 124
    sys.stdout.buffer.write(r.stdout)
    sys.stdout.buffer.write(r.stderr)
    return r.returncode


def main(argv):
    if len(argv) >= 2 and argv[0] == "run":
        script = Path(argv[1]).read_bytes().replace(b"\r\n", b"\n")
        timeout = int(argv[2]) if len(argv) > 2 else 60
        return call(["ssh", "-p", "5657", *OPTS, "root@127.0.0.1", "sh", "-s"], script, timeout)
    if len(argv) == 3 and argv[0] == "push":
        return call(["scp", "-O", "-P", "5657", *OPTS, "-r", argv[1], "root@127.0.0.1:" + argv[2]], timeout=120)
    if len(argv) == 3 and argv[0] == "pull":
        return call(["scp", "-O", "-P", "5657", *OPTS, "root@127.0.0.1:" + argv[1], argv[2]], timeout=120)
    sys.stdout.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
