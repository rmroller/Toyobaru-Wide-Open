#!/usr/bin/env python3
"""Ronda 3: send commands to the VM serial console (127.0.0.1:4444) and capture output.
Usage: python3 vm_console.py --out file.txt --wait 3 "cmd1" "cmd2" ...
Each command is sent followed by a unique marker; output collected until marker echo.
Output is appended to --out file and printed to stdout.
"""
import socket, sys, time, argparse

HOST, PORT = "127.0.0.1", 4444

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmds", nargs="+")
    ap.add_argument("--wait", type=float, default=3.0, help="seconds to wait after last cmd")
    ap.add_argument("--boot-wait", type=float, default=0.0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--marker-timeout", type=float, default=60.0)
    args = ap.parse_args()

    s = socket.create_connection((HOST, PORT), timeout=10)
    s.settimeout(0.5)
    time.sleep(args.boot_wait)
    try:
        while True:
            d = s.recv(65536)
            if not d: break
    except socket.timeout:
        pass
    complete = True
    out = b""
    for i, cmd in enumerate(args.cmds):
        marker = f"R3M{i}X"
        s.sendall(cmd.encode() + b"\n")
        time.sleep(0.3)
        s.sendall(f'echo R3M{i}""X'.encode() + b"\n")
        buf = b""
        deadline = time.time() + args.marker_timeout
        found = False
        while time.time() < deadline:
            try:
                d = s.recv(65536)
                if not d: break
                buf += d
            except socket.timeout:
                pass
            if marker.encode() in buf:
                t2 = time.time() + 0.4
                while time.time() < t2:
                    try:
                        d = s.recv(65536)
                        if d: buf += d
                    except socket.timeout:
                        pass
                found = True
                break
        out += f"\n===== CMD {i}: {cmd} =====\n".encode() + buf
        if not found:
            complete = False
            out += b"\n[MARKER NOT SEEN - timed out]\n"
    time.sleep(args.wait)
    try:
        while True:
            d = s.recv(65536)
            if not d: break
            out += d
    except socket.timeout:
        pass
    s.close()
    text = out.decode("utf-8", "replace")
    if args.out:
        with open(args.out, "a") as f:
            f.write(text + "\n")
    if not args.quiet:
        sys.stdout.write(text)
    return 0 if complete else 1

if __name__ == "__main__":
    sys.exit(main())
