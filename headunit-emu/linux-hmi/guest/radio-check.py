"""Check the optional bench radios from the firmware guest's serial console."""
import os
import re
import select
import struct
import subprocess
import termios
import time


def event(fd, deadline):
    def read(count):
        result = bytearray()
        while len(result) < count:
            wait = max(0, deadline - time.monotonic())
            if not select.select([fd], [], [], wait)[0]:
                raise RuntimeError("Timed out waiting for a Bluetooth controller event")
            chunk = os.read(fd, count - len(result))
            if not chunk:
                raise RuntimeError("Bluetooth controller disconnected")
            result.extend(chunk)
        return bytes(result)

    if read(1) != b"\x04":
        raise RuntimeError("Expected an H4 event on the virtual Bluetooth UART")
    code, length = read(2)
    return code, read(length)


def bluetooth():
    port = "/dev/ttyS1"
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
    original = termios.tcgetattr(fd)
    try:
        raw = termios.tcgetattr(fd)
        raw[:6] = [0, 0, termios.CS8 | termios.CREAD | termios.CLOCAL, 0, termios.B115200, termios.B115200]
        raw[6][termios.VMIN] = 1
        raw[6][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSANOW, raw)
        termios.tcflush(fd, termios.TCIFLUSH)
        os.write(fd, struct.pack("<BHB", 1, 0x1001, 0))  # Read Local Version Information
        deadline = time.monotonic() + 5
        while True:
            code, data = event(fd, deadline)
            if code == 0x0e and data[1:4] == b"\x01\x10\x00":
                print("Bluetooth controller responded on ttyS1 (HCI version %d)" % data[4])
                break
        os.write(fd, struct.pack("<BHB", 1, 0x0401, 5) + b"\x33\x8b\x9e\x04\x01")  # General inquiry
        deadline = time.monotonic() + 10
        address = None
        while True:
            code, data = event(fd, deadline)
            if code in (0x02, 0x22, 0x2f) and data[0]:
                address = data[1:7]
            if code == 0x01:
                break
        if not address:
            raise RuntimeError("The virtual controller discovered no peer")
        # Remote Name Request using page scan repetition mode R1.
        os.write(fd, struct.pack("<BHB", 1, 0x0419, 10) + address + b"\x01\x00\x00\x00")
        deadline = time.monotonic() + 8
        while True:
            code, data = event(fd, deadline)
            if code == 0x07 and data[0] == 0 and data[1:7] == address:
                name = data[7:].split(b"\0", 1)[0]
                if name != b"GR86 Bench Phone":
                    raise RuntimeError("Unexpected peer name on the virtual controller")
                print("Bluetooth inquiry found " + name.decode("ascii"))
                break
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSANOW, original)
        finally:
            os.close(fd)


def main():
    with open("/proc/cmdline") as cmdline:
        if "gr86.radios=1" not in cmdline.read().split():
            raise SystemExit("Start the factory VM with --virtual-radios")
    with open("/run/gr86-radio.leases") as leases:
        addresses = re.findall(r"^lease (10\.0\.0\.\d+) \{", leases.read(), re.M)
    if not addresses:
        raise RuntimeError("The simulated Wi-Fi station has not obtained a DHCP lease")
    subprocess.check_call(["ping", "-c", "1", "-W", "2", addresses[-1]])
    print("Wi-Fi station reachable at " + addresses[-1])
    bluetooth()


if __name__ == "__main__":
    main()
