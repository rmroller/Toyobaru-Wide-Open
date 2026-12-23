#!/usr/bin/env python3
"""Fake QNX-side service bus for the GR86 v14 Linux VM.

Raw framed TCP and UDP listeners for a local VM. The default bind address is
loopback.

Usage: python3 fake_bus.py [--bind 127.0.0.1] [--port 65432] [--udp 54321] [--noecho]
Logs:  vmbus_logs/fake_bus_YYYYmmdd_HHMMSS.log
"""
import argparse, asyncio, binascii, datetime, logging, os, socket, sys, time

LOGF = None
def log(msg):
    line = f"[{datetime.datetime.now().isoformat(timespec='milliseconds')}] {msg}"
    print(line, flush=True)
    if LOGF:
        LOGF.write(line + "\n"); LOGF.flush()

def hexdump(b, width=32):
    out = []
    for i in range(0, len(b), width):
        chunk = b[i:i+width]
        hexs = " ".join(f"{c:02x}" for c in chunk)
        asc = "".join(chr(c) if 32 <= c < 127 else "." for c in chunk)
        out.append(f"  {i:08x}  {hexs:<{width*3}}  {asc}")
    return "\n".join(out)

def frame(payload: bytes) -> bytes:
    # SocketReceiver framing (RE'd): 4-byte big-endian length + body
    import struct
    return struct.pack(">I", len(payload)) + payload

IVS_SERVICES = (
    '{"device":"ivs",'
    '"services":["qmvupservice","mirrorservice","diag_service",'
    '"system_setting","cid_service","stc_service"],'
    '"reg_cnt":[1,1,1,1,1,1],"unreg_cnt":[0,0,0,0,0,0]}'
)

async def handle_tcp(conn):
    peer = conn.getpeername()
    log(f"TCP CONNECT from {peer}")
    conn.settimeout(None)
    loop = asyncio.get_running_loop()
    if PUSH_SVLIST:
        await loop.sock_sendall(conn, frame(IVS_SERVICES.encode()))
        log(f"TCP PUSHED ivs service list: {IVS_SERVICES}")
        await asyncio.sleep(4)
        probe = {"from":"ivs","to":"qmvupservice_user@ive","data":"PROBE"}
        await loop.sock_sendall(conn, frame(str(probe).replace("'", '"').encode()))
        log(f"TCP PUSHED probe call: {probe}")
    buf = b''
    try:
        while True:
            data = await loop.sock_recv(conn, 65536)
            if not data:
                log(f"TCP EOF from {peer} (buf had {len(buf)}B)")
                break
            log(f"TCP RX {len(data)}B from {peer}:\n{hexdump(data)}")
            try:
                log(f"TCP RX raw: {data!r}")
            except Exception:
                pass
            # echo back (bus_proxy SocketReceiver may parse our echo as a message)
            if ECHO_TCP:
                await loop.sock_sendall(conn, data)
                log(f"TCP echoed {len(data)}B")
    except Exception as e:
        log(f"TCP connection {peer} error: {e!r}")
    log(f"TCP DISCONNECT {peer}")

IVS_RESPONSE = ('{"MsgType":"response","DeviceName":"ivs","SequenceId":%d,'
                '"Address":{"IP":"%s","Port":%d}}')

async def udp_responder(bind, port, echo, announce_ip="10.0.2.2", announce_port=65432, guest_ip="10.0.2.15", hostfwd_port=54322):
    loop = asyncio.get_running_loop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((bind, port))
    sock.setblocking(False)
    log(f"UDP discovery responder listening on {bind}:{port} echo={echo} "
        f"announce ip={announce_ip} port={announce_port}")
    seq = 1
    while True:
        try:
            data, addr = await loop.sock_recvfrom(sock, 65535)
        except asyncio.CancelledError:
            return
        log(f"UDP {addr[0]}:{addr[1]} -> :{port} ({len(data)}B):\n{hexdump(data)}")
        try:
            log(f"  raw: {data!r}")
        except Exception:
            pass
        if b'"discover"' in data and b'"ive"' in data:
            # bus_proxy (Linux guest side, DeviceName=ive) is looking for the
            # QNX-side service bus (ivs). Answer with a "response" announce
            # (schema reversed from BusDiscovery::Response + ParseMessage:
            # MsgType/DeviceName/SequenceId/Address/IP/Port) so it connects
            # the websocket to announce_ip:announce_port.
            reply = (IVS_RESPONSE % (0, announce_ip, announce_port)).encode()  # reqid must match bus_proxy's request seq (0) + b"\x00"
            seq += 1
            # 1) try the QEMU slirp mapping directly (works for unicast sends)
            await loop.sock_sendto(sock, reply, addr)
            # 2) also push through the QEMU hostfwd (udp host 54322 -> guest 54321)
            if hostfwd_port:
                hf = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                hf.sendto(reply, ("127.0.0.1", hostfwd_port))
                hf.close()
            log(f"UDP sent ivs response announce ({len(reply)}B) to {addr} + hostfwd:{hostfwd_port}: {reply!r}")
        elif echo:
            await loop.sock_sendto(sock, data, addr)
            log(f"UDP echoed {len(data)}B back to {addr}")

async def main():
    global LOGF, ECHO_TCP, PUSH_SVLIST
    logging.basicConfig(level=logging.DEBUG,
                        format="[WSLIB] %(name)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=65432)
    ap.add_argument("--udp", type=int, default=54321)
    ap.add_argument("--noecho", action="store_true")
    ap.add_argument("--no-udp", action="store_true")
    ap.add_argument("--announce-ip", default="10.0.2.2")
    ap.add_argument("--announce-port", type=int, default=65432)
    ap.add_argument("--guest-ip", default="10.0.2.15")
    ap.add_argument("--hostfwd", type=int, default=54322)
    ap.add_argument("--no-echo-tcp", action="store_true")
    ap.add_argument("--no-push-svlist", action="store_true")
    args = ap.parse_args()

    os.makedirs(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vmbus_logs"), exist_ok=True)
    LOGF = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vmbus_logs",
                f"fake_bus_{time.strftime('%Y%m%d_%H%M%S')}.log"), "a")

    if not args.no_udp:
        asyncio.create_task(udp_responder(args.bind, args.udp, not args.noecho, args.announce_ip, args.announce_port, args.guest_ip, args.hostfwd))
    ECHO_TCP = not args.no_echo_tcp
    PUSH_SVLIST = not args.no_push_svlist
    log(f"fake_bus starting: raw TCP on {args.bind}:{args.port} (bus_proxy speaks a "
        f"custom framed protocol, not a ws handshake), UDP {'on' if not args.no_udp else 'off'}")
    srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv_sock.bind((args.bind, args.port))
    srv_sock.listen(16)
    srv_sock.setblocking(False)
    loop = asyncio.get_running_loop()
    while True:
        conn, _ = await loop.sock_accept(srv_sock)
        asyncio.create_task(handle_tcp(conn))

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
