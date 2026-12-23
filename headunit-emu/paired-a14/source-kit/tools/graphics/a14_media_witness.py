"""Count A14 virtual TCP frames for one boot. No flow or content retention.

In is virtual host to guest and out is guest to virtual host. Retransmits
count again. Flags and payload sizes cannot establish acceptance or playback.
"""

import struct
import threading


_GUEST = b"\xc0\x00\x02\x01"
_HOST = b"\xc0\x00\x02\x02"
_SERVICES = {7000: "rtsp", 5001: "event", 6030: "screen"}
_FIELDS = ("syn", "synack", "rst", "payload_frames", "payload_bytes")
_FIN, _SYN, _RST, _ACK = 1, 2, 4, 16


class MediaWitness:
    def __init__(self):
        self._lock = threading.Lock()
        self._counts = {f"media_{service}_{direction}_{field}": 0
                        for service in _SERVICES.values()
                        for direction in ("in", "out") for field in _FIELDS}

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return self._counts.copy()

    def observe(self, frame: bytes) -> None:
        if not isinstance(frame, (bytes, bytearray)) or not 54 <= len(frame) <= 65536:
            return
        if frame[12:14] != b"\x08\x00" or frame[14] >> 4 != 4 or frame[23] != 6:
            return
        pair = frame[26:34]
        outgoing = pair == _GUEST + _HOST
        if not outgoing and pair != _HOST + _GUEST:
            return

        # Checksums can be deferred by virtio. Only DF is permitted. Use
        # IPv4 length to exclude Ethernet padding without slicing payload.
        length, fragment = struct.unpack_from("!H2xH", frame, 16)
        end = 14 + length
        tcp = 14 + 4 * (frame[14] & 15)
        if fragment & 0xbfff or tcp < 34 or not tcp + 20 <= end <= len(frame):
            return
        start = tcp + 4 * (frame[tcp + 12] >> 4)
        if not tcp + 20 <= start <= end:
            return
        src, dst = struct.unpack_from("!HH", frame, tcp)
        service = _SERVICES.get(src if outgoing else dst)
        if not service or not src or not dst:
            return
        flags = frame[tcp + 13]
        control = flags & (_FIN | _SYN | _RST)
        if control not in (0, _FIN, _SYN, _RST):
            return
        if start == end and control in (0, _FIN):
            return  # Empty ACKs do not need to acquire the counter lock.

        prefix = f"media_{service}_{'out' if outgoing else 'in'}_"
        with self._lock:
            if control == _SYN:
                self._counts[prefix + ("synack" if flags & _ACK else "syn")] += 1
            elif control == _RST:
                self._counts[prefix + "rst"] += 1
            if end > start:
                self._counts[prefix + "payload_frames"] += 1
                self._counts[prefix + "payload_bytes"] += end - start
