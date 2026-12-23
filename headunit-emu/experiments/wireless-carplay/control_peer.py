"""A simulated phone's Bonjour control endpoint on its leased guest address."""
import socket
import sys


def main(address):
    with socket.socket() as server:
        server.bind((address, 0))
        server.listen(1)
        server.settimeout(20)
        print(server.getsockname()[1], flush=True)
        conn, source = server.accept()
        with conn:
            conn.settimeout(5)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(1024)
                if not chunk or len(data) + len(chunk) > 8192:
                    raise RuntimeError("incomplete controller request")
                data += chunk
            lines = data.decode("ascii").split("\r\n\r\n", 1)[0].split("\r\n")
            if lines[0] != "GET /ctrl-int/1/connect HTTP/1.1":
                raise RuntimeError("unexpected controller operation")
            fields = dict(line.split(":", 1) for line in lines[1:])
            device_id = fields["AirPlay-Receiver-Device-ID"].strip()
            if (source[0] != "10.0.0.1" or not device_id.isdigit() or
                    not fields["Host"].strip() or not fields["User-Agent"].strip().startswith("AirPlay/")):
                raise RuntimeError("unexpected receiver identity or network source")
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            print("connect received", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--receiver-options":
        with socket.create_connection(("10.0.0.1", int(sys.argv[2])), timeout=5) as conn:
            conn.sendall(b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\n\r\n")
            stream = conn.makefile("rb")
            status = stream.readline(512).decode().strip()
            if status != "RTSP/1.0 200 OK":
                raise RuntimeError("receiver OPTIONS returned " + status)
            headers = {}
            for line in stream:
                if line == b"\r\n":
                    break
                name, value = line.decode().split(":", 1)
                headers[name.lower()] = value.strip()
            methods = [method.strip() for method in headers.get("public", "").split(",")]
            if headers.get("cseq") != "1" or "SETUP" not in methods:
                raise RuntimeError("receiver did not advertise the setup method")
            print("discovery verified reverse connection and receiver RTSP capabilities")
    else:
        main(sys.argv[1])
