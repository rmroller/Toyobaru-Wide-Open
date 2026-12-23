"""Drive the gateway-relay bench: a stub plugin client connects to the relay's
/tmp/AAAM_plugin_sock (no registration, raw stream, per the libipod-bt-com disassembly),
the peer controller opens RFCOMM channel 18 through pairing served by the relay's agent,
and raw iAP2-framed bytes are asserted end-to-end in both directions."""
import socket
import struct
import subprocess
import sys
import threading
import time

from gr86_rfcomm_relay import MAX_CHUNK, SOCKET_PATH
from verify_coagent import assert_encrypted, connect_channel, pair
from verify_sdp_record import CHANNEL, browse

# iAP2 control-session WiFi-config request/answer, exactly as they ride the raw stream.
REQUEST = struct.pack(">2sHH", b"@@", 6, 0x5702)
REPLY = struct.pack(">2sHH", b"@@", 6, 0x5703)


def start_relay():
    proc = subprocess.Popen([sys.executable, "-u", "gr86_rfcomm_relay.py"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True, bufsize=1)
    lines, ready = [], threading.Event()

    def forward():
        for line in proc.stdout:
            print("  " + line, end="", flush=True)
            lines.append(line)
            if "relay ready" in line:
                ready.set()

    threading.Thread(target=forward, daemon=True).start()
    if not ready.wait(20):
        raise RuntimeError("relay did not register on the bus")
    print("radio verified relay registers the stock record, the default agent and the gateway socket")
    return proc, lines


def plugin_client(received, done):
    # Stub of the stock plugin: connect, no registration write, raw framed exchange.
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(30)
    client.connect(SOCKET_PATH)
    print("radio verified stub plugin client connects with no registration handshake")
    data = client.recv(MAX_CHUNK)
    received.append(data)
    client.sendall(REPLY)
    done.wait(10)
    client.close()


def main():
    relay, relay_lines = start_relay()
    received, done = [], threading.Event()
    fixture = threading.Thread(target=plugin_client, args=(received, done))
    try:
        fixture.start()
        addresses = pair()
        for attempt in range(10):
            try:
                browse(1, addresses[0])
                break
            except subprocess.CalledProcessError as error:
                if attempt == 9:
                    raise RuntimeError("peer SDP browse failed: " + error.output.decode(errors="replace"))
                time.sleep(1)
        print("radio verified peer browses the relay record (Wireless iAP, Apple UUID, channel %d)" % CHANNEL)
        station = connect_channel(addresses)
        try:
            assert_encrypted(station, addresses)
            station.sendall(REQUEST)
            reply = bytearray()
            while len(reply) < len(REPLY):
                fragment = station.recv(len(REPLY) - len(reply))
                if not fragment:
                    raise RuntimeError("relay closed the RFCOMM channel")
                reply.extend(fragment)
        finally:
            station.close()
        fixture.join(15)
        if received != [REQUEST]:
            raise RuntimeError("plugin fixture received %r, expected the verbatim 0x5702 request" %
                               (received,))
        if bytes(reply) != REPLY:
            raise RuntimeError("phone peer received %r, expected the verbatim 0x5703 reply" %
                               (bytes(reply),))
        deadline = time.monotonic() + 5
        while not any("relay phone->client" in line for line in relay_lines) or \
                not any("relay client->phone" in line for line in relay_lines):
            if time.monotonic() > deadline:
                raise RuntimeError("relay did not log both transfer directions")
            time.sleep(.1)
        print("radio verified raw 0x5702/0x5703 bytes flow phone->RFCOMM->relay->plugin and back verbatim")
        print("GR86_GATEWAY_RELAY_VERIFIED")
    finally:
        done.set()
        relay.terminate()
        relay.wait(timeout=5)


if __name__ == "__main__":
    main()
