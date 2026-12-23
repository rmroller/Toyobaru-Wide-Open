"""Hot-plug QEMU's USB NIC on an isolated hub in a disposable GR86 VM snapshot."""

import argparse
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
VM = REPO / "local-data/emulation/linux-hmi/bench"
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "emulation/linux-hmi"))
import firmware_vm
import factory_runtime


INVENTORY = """
echo kernel=$(uname -r)
echo netdev_count=$(ls /sys/class/net | wc -l)
found=0
for serial in /sys/bus/usb/devices/*/serial; do
    [ "$(cat "$serial" 2>/dev/null)" = GR86-VM-USB-NET ] || continue
    found=1
    device=${serial%/serial}
    echo usb_id=$(cat "$device/idVendor"):$(cat "$device/idProduct")
    echo usb_product="$(cat "$device/product")"
    echo usb_config=$(cat "$device/bConfigurationValue")
    for iface in "$device":*; do
        [ -d "$iface" ] || continue
        driver=$(readlink "$iface/driver")
        echo usb_interface=$(cat "$iface/bInterfaceNumber") driver=${driver##*/}
        for net in "$iface"/net/*; do
            [ -d "$net" ] || continue
            name=${net##*/}
            echo nic_operstate=$(cat "$net/operstate") flags=$(cat "$net/flags")
            if addresses=$(ip -4 addr show dev "$name"); then
                echo nic_ipv4_addresses=$(echo "$addresses" | awk '$1 == "inet" {n++} END {print n+0}')
                echo nic_ipv4_values=$(echo "$addresses" | awk '$1 == "inet" {print $2}')
            else
                echo nic_ipv4_addresses=unknown
            fi
        done
    done
done
echo adapter_present=$found
"""


def receive_until(conn, marker, timeout):
    deadline = time.monotonic() + timeout
    data = bytearray()
    while marker not in data:
        conn.settimeout(max(0.1, deadline - time.monotonic()))
        chunk = conn.recv(65536)
        if not chunk:
            raise RuntimeError("VM serial console closed")
        data.extend(chunk)
        if time.monotonic() >= deadline:
            raise TimeoutError(f"VM did not emit {marker!r}")
    return bytes(data)


def observe(conn, output, phase):
    conn.sendall(b"echo OBS_'BEGIN'\nobserve_usb\necho OBS_'END'\n")
    raw = receive_until(conn, b"OBS_END", 20)
    body = raw.split(b"OBS_BEGIN", 1)[1].split(b"OBS_END", 1)[0]
    lines = body.decode(errors="replace").replace("\r", "").splitlines()
    values = [line.strip() for line in lines if line.startswith(
        ("kernel=", "netdev_count=", "usb_", "nic_", "adapter_present="))]
    if not any(line.startswith("adapter_present=") for line in values):
        raise RuntimeError(f"Incomplete guest observation during {phase}: {body!r}")
    record = "\n".join([f"[{phase}]", *values]) + "\n"
    print(record, end="", flush=True)
    output.write(record)
    output.flush()
    return values


def check_ssh(conn, port, state, output):
    # Ask for the server's protocol identification only. Neither client authenticates.
    conn.sendall(b"""echo SSH_'BEGIN'
systemctl is-active sshd.socket
python3 -c 'import socket; s=socket.create_connection(("127.0.0.1",5657),5); print(repr(s.recv(255))); s.close()'
echo local_probe_status=$?
echo SSH_'END'
""")
    raw = receive_until(conn, b"SSH_END", 15)
    local = raw.split(b"SSH_BEGIN", 1)[1].split(b"SSH_END", 1)[0].decode(errors="replace").replace("\r", "").strip()
    record = f"[guest loopback SSH control]\n{local}\n[USB IPv4 SSH probe]\n"
    # The forwarding socket is on QEMU itself. Test it only if its destination
    # is an address the guest has actually assigned to the USB interface.
    if not any(line.startswith("nic_ipv4_values=10.0.2.15/") for line in state):
        record += "forward_target_on_usb_interface=no\n"
        print(record, end="", flush=True)
        output.write(record)
        return
    started = time.monotonic()
    received = bytearray()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
            record += "qemu_forward_connected=yes\n"
            deadline = time.monotonic() + 10
            while len(received) < 4096 and not any(line.startswith(b"SSH-") and
                    line.endswith(b"\n") for line in received.splitlines(keepends=True)):
                client.settimeout(max(0.01, deadline - time.monotonic()))
                chunk = client.recv(1024)
                if not chunk:
                    break
                received.extend(chunk)
    except OSError as exc:
        record += f"client_result={type(exc).__name__}: {exc}\n"
    banner = next((line for line in received.splitlines() if line.startswith(b"SSH-")), b"")
    record += f"received_bytes={len(received)}\nssh_banner={banner.decode(errors='replace') or '(none)'}\n"
    record += f"elapsed_seconds={time.monotonic() - started:.2f}\n"
    print(record, end="", flush=True)
    output.write(record)
    output.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-ssh", action="store_true", help="test SSH identification over isolated IPv4")
    args = parser.parse_args()
    factory = VM / "factory"
    kernel = str(VM / json.loads((VM / "inputs.json").read_text())["kernel"]["path"])
    output_dir = REPO / "local-data/emulation/usb-network"
    output_dir.mkdir(parents=True, exist_ok=True)
    result = Path(tempfile.mkdtemp(prefix="usb-nic-", dir=output_dir))
    print(f"Run directory: {result}", flush=True)
    qemu = firmware_vm.tool("qemu-system-x86_64")
    with socket.socket() as listener, (result / "monitor.log").open("wb") as monitor, (
            result / "observations.txt").open("w", encoding="utf-8") as output:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(45)
        network = ["-netdev", "hubport,id=isolated,hubid=42"]
        if args.check_ssh:
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                forward_port = reservation.getsockname()[1]
            pcap_path = str(result / "usb-lan.pcap").replace(",", ",,")
            network = ["-netdev", f"user,id=isolated,restrict=on,ipv6=off,hostfwd=tcp:127.0.0.1:{forward_port}-10.0.2.15:5657",
                       "-object", f"filter-dump,id=usbtrace,netdev=isolated,file={pcap_path}"]
        argv = [qemu, "-machine", "q35,accel=whpx:tcg,kernel-irqchip=off",
                "-cpu", "qemu64,-svm", "-smp", "2", "-m", "2048",
                "-kernel", kernel, "-append", f"{firmware_vm.BOOT} {firmware_vm.SYSTEMD} gr86.factory=1",
                "-display", "none", "-no-reboot", "-nic", "none", "-monitor", "stdio",
                "-serial", f"tcp:127.0.0.1:{listener.getsockname()[1]}",
                *network,
                "-device", "qemu-xhci,id=usb,addr=0c", "-audiodev", "none,id=audio",
                "-device", "usb-audio,bus=usb.0,audiodev=audio"]
        argv += firmware_vm.drive(factory / "root.qcow2", "qcow2", "gr86-root", "04", ",snapshot=on")
        argv += factory_runtime.devices(factory, firmware_vm.drive, snapshot=True)
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=monitor, stderr=monitor, bufsize=0) as proc:
            try:
                conn, _ = listener.accept()
                with conn:
                    receive_until(conn, b"GR86 firmware bench console on ttyS0", 120)
                    conn.sendall(b"stty -echo\nPS1=''\nPS2=''\n")
                    conn.sendall(("observe_usb() {\n" + INVENTORY + "\n}\n").encode())
                    conn.sendall(b"while ! systemctl is-active --quiet multi-user.target; do sleep 1; done\necho GUEST_'READY'\n")
                    receive_until(conn, b"GUEST_READY", 90)
                    before = observe(conn, output, "before plug")
                    proc.stdin.write(b"device_add usb-net,id=testnic,bus=usb.0,port=4,netdev=isolated,serial=GR86-VM-USB-NET\n")
                    proc.stdin.flush()
                    time.sleep(5)
                    attached = observe(conn, output, "5 s after plug")
                    time.sleep(30)
                    settled = observe(conn, output, "35 s after plug")
                    if args.check_ssh:
                        check_ssh(conn, forward_port, settled, output)
                        observe(conn, output, "after SSH probe")
                    proc.stdin.write(b"device_del testnic\n")
                    proc.stdin.flush()
                    time.sleep(5)
                    detached = observe(conn, output, "5 s after unplug")
                    if any(expected not in sample for expected, sample in (
                        ("adapter_present=0", before), ("adapter_present=1", attached),
                        ("adapter_present=1", settled), ("adapter_present=0", detached))):
                        raise RuntimeError("Guest did not observe the full USB plug/unplug sequence")
            finally:
                if proc.poll() is None:
                    try:
                        proc.stdin.write(b"quit\n")
                    except OSError:
                        proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
    print("Verified plug and unplug in the guest.", flush=True)


if __name__ == "__main__":
    main()
