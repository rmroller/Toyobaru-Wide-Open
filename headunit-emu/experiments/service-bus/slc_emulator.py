#!/usr/bin/env python3
"""SlaveController emulator for exfm UART-over-TCP (172.16.21.2:54534).

Wire protocol (RE'd from exfm 2026-12-18):
  - exfm connects to us and waits (server speaks first).
  - Frame = 9 bytes: [h, d0..d7]
      h=0x20 -> uart_recv_Event_Change_Power_State_Req
        j = (d7<<24)|(d6<<16)|(d3<<8)|d1   (d0,d2,d4,d5 unused)
        -> exfm: shm_write_power_state(j) + ioc_Notify_power_state(j) + uart ack
      h=0x21 -> special (ResponseWaitEvent path)
      h=0x23 -> Boot_Ack, h=0x24 -> Shutdown_Req,
      h=0x2A -> Reboot_Ack, h=0x2E -> Shutdown_Ack
  - Rolling 9-byte memcmp vs last pattern: identical frame = duplicate.

Usage: python3 slc_emulator.py [frame_hex] [interval_s]
  frame_hex default "200100000000000000" (h=0x20, j=1)
Sends the frame after connect, then every interval_s seconds (varies a
scratch byte d4 to defeat the duplicate-memcmp when re-sending).
Logs everything to /tmp/slc_log.txt and stdout.
"""
import socket, sys, time, threading

LOG = "/tmp/slc_log.txt"
HOST, PORT = "0.0.0.0", 54534

def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")

def make_frame(base, seq):
    b = bytearray.fromhex(base)
    if len(b) != 9:
        raise SystemExit("frame must be 9 bytes (18 hex chars)")
    if seq > 0:
        b[4] = (b[4] + seq) & 0xFF  # vary unused byte d4 vs duplicate-memcmp
    return bytes(b)

def handle(conn, addr, base, interval):
    log("CONN from %r" % (addr,))
    conn.settimeout(2.0)
    seq = 0
    try:
        while True:
            # server speaks first: send power frame
            fr = make_frame(base, seq)
            try:
                conn.sendall(fr)
                log("SENT frame #%d: %s" % (seq, fr.hex()))
            except OSError as e:
                log("send err: %r" % (e,))
                return
            # listen for exfm ack / anything
            t0 = time.time()
            buf = b""
            while time.time() - t0 < interval:
                try:
                    d = conn.recv(4096)
                    if not d:
                        log("peer closed")
                        return
                    buf += d
                    log("RECV %d bytes: %s" % (len(d), d.hex()))
                except socket.timeout:
                    continue  # no data yet: keep waiting until interval elapses
                except OSError as e:
                    log("recv err: %r" % (e,))
                    return
            seq += 1
    finally:
        try:
            conn.close()
        except OSError:
            pass
        log("CONN closed")

def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "200100000000000000"
    interval = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((HOST, PORT))
    s.listen(3)
    log("SLC emulator listening on %s:%d frame=%s interval=%ss" % (HOST, PORT, base, interval))
    while True:
        conn, addr = s.accept()
        handle(conn, addr, base, interval)

if __name__ == "__main__":
    main()
