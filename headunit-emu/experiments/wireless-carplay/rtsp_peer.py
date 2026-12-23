"""RTSP session driver for the wireless-session bench (runs in the peer namespace).

Guest-python-3.4-safe. One connection, stage-driven: OPTIONS, ANNOUNCE, SETUP,
RECORD against the stock AirPlay core on :7000 after pairing, printing the
core's exact response per request. A non-2xx response prints
GR86_SESSION_BOUNDARY_<stage> with the status line and exits 1; OPTIONS 200
prints GR86_AIRPLAY_OPTIONS_VERIFIED, RECORD 200 prints
GR86_AIRPLAY_SESSION_VERIFIED.
"""
import socket
import sys

HOST, PORT = sys.argv[1], int(sys.argv[2])


def exchange(conn, stage, request):
    conn.sendall(request)
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(4096)
        if not chunk:
            print("GR86_SESSION_BOUNDARY_{} connection closed before a response".format(stage))
            sys.exit(1)
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", "replace").split("\r\n")
    status = lines[0]
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    length = int(headers.get("content-length", "0"))
    while len(body) < length:
        chunk = conn.recv(4096)
        if not chunk:
            break
        body += chunk
    print("rtsp {} -> {}".format(stage, status))
    for name in ("public", "cseq", "server", "session", "transport"):
        if name in headers:
            print("rtsp {} header {}: {}".format(stage, name, headers[name]))
    if body:
        print("rtsp {} body ({} bytes): {}".format(stage, len(body),
                                                   body[:160].decode("utf-8", "replace")))
    code = int(status.split()[1])
    if not 200 <= code < 300:
        print("GR86_SESSION_BOUNDARY_{} {}".format(stage, status))
        sys.exit(1)
    return headers


def main():
    with socket.create_connection((HOST, PORT), timeout=10) as conn:
        conn.settimeout(10)
        local = conn.getsockname()[0]
        headers = exchange(conn, "OPTIONS",
                           ("OPTIONS * RTSP/1.0\r\nCSeq: 1\r\n"
                            "User-Agent: gr86-bench/1.0\r\n\r\n").encode())
        print("GR86_AIRPLAY_OPTIONS_VERIFIED public=[{}]".format(headers.get("public", "")))
        sdp = ("v=0\r\no=gr86bench 1 1 IN IP4 {}\r\ns=gr86bench\r\nc=IN IP4 {}\r\nt=0 0\r\n"
               "m=audio 0 RTP/AVP 96\r\na=rtpmap:96 AppleLossless\r\n").format(local, HOST)
        headers = exchange(conn, "ANNOUNCE",
                           ("ANNOUNCE rtsp://{}/stream RTSP/1.0\r\nCSeq: 2\r\n"
                            "Content-Type: application/sdp\r\nContent-Length: {}\r\n\r\n"
                            ).format(HOST, len(sdp)).encode() + sdp.encode())
        session = headers.get("session", "")
        headers = exchange(conn, "SETUP",
                           ("SETUP rtsp://{}/stream RTSP/1.0\r\nCSeq: 3\r\n"
                            "Transport: RTP/AVP/TCP;unicast;interleaved=0-1;mode=record\r\n"
                            + ("Session: {}\r\n".format(session) if session else "") +
                            "\r\n").format(HOST).encode())
        session = headers.get("session", session)
        exchange(conn, "RECORD",
                 ("RECORD rtsp://{}/stream RTSP/1.0\r\nCSeq: 4\r\n"
                  + ("Session: {}\r\n".format(session) if session else "") +
                  "Range: npt=0-\r\nRTP-Info: seq=0;rtptime=0\r\n\r\n").format(HOST).encode())
        print("GR86_AIRPLAY_SESSION_VERIFIED")


if __name__ == "__main__":
    main()
