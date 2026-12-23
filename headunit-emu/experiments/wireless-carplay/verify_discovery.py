"""Run inside the factory snapshot with its mDNS responder and a virtual NIC."""
import ctypes as C
from contextlib import contextmanager, ExitStack
import ipaddress
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import time

C.CDLL("./log_contexts.so", mode=C.RTLD_GLOBAL)
CORE = C.CDLL("/lib64/libcarplay-plugin-core.so", mode=C.RTLD_GLOBAL)
PTR = C.c_void_p
EVENT_CALLBACK = C.CFUNCTYPE(None, PTR, C.c_int, PTR, PTR)
# Distinct from either virtual NIC, so the getter must return the advertised ID.
FIXTURE_ID = "02:00:00:86:CA:01"
CF_STRING_ENCODING_ASCII = 0x600


def bind(name, result, *parameters):
    function = getattr(CORE, name)
    function.restype = result
    function.argtypes = parameters
    return function


create_server = bind("AirPlayReceiverServerCreate", C.c_int, C.POINTER(PTR))
create_client = bind("CarPlayControlClientCreateWithServer", C.c_int,
                     C.POINTER(PTR), PTR, EVENT_CALLBACK, PTR)
start_client = bind("CarPlayControlClientStart", C.c_int, PTR)
copy_name = bind("CarPlayControllerCopyName", C.c_int, PTR, C.POINTER(PTR))
copy_version = bind("CarPlayControllerCopySourceVersion", C.c_int, PTR, C.POINTER(PTR))
get_mac = bind("CarPlayControllerGetBluetoothMacAddress", C.c_int, PTR, PTR)
as_string = bind("CFStringGetCString", C.c_ubyte, PTR, PTR, C.c_long, C.c_uint32)
release = bind("CFRelease", None, PTR)
retain = bind("CFRetain", PTR, PTR)
connect = bind("CarPlayControlClientConnect", C.c_int, PTR, PTR)
disconnect = bind("CarPlayControlClientDisconnect", C.c_int, PTR, PTR)
server_control = bind("AirPlayReceiverServerControl", C.c_int, PTR, C.c_uint32, PTR, PTR, PTR, PTR)
make_string = bind("CFStringCreateWithCString", PTR, PTR, C.c_char_p, C.c_uint32)


def control_server(server, operation):
    name = make_string(None, operation, CF_STRING_ENCODING_ASCII)
    if not name:
        raise RuntimeError("could not create receiver command")
    try:
        checked(server_control(server, 0, name, None, None, None), operation.decode())
    finally:
        release(name)


def listening_ports():
    sockets = set()
    for fd in os.listdir("/proc/self/fd"):
        try:
            sockets.add(os.readlink("/proc/self/fd/" + fd))
        except FileNotFoundError:
            pass
    ports = set()
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        for line in Path(path).read_text().splitlines()[1:]:
            row = line.split()
            if row[3] == "0A" and "socket:[{}]".format(row[9]) in sockets:
                ports.add(int(row[1].split(":")[1], 16))
    return ports


def checked(result, operation):
    if result:
        raise RuntimeError("{} returned {}".format(operation, result))


@contextmanager
def advertise(peer, service, label, version, port=7000, identity=FIXTURE_ID):
    process = subprocess.Popen(["nsenter", "--no-fork", "-t", peer, "-m", "-n", "-u", "-r",
                                "/usr/bin/dns-sd", "-R", label, service, "local.", str(port),
                                "id=" + identity, "srcvers=" + version])
    try:
        yield process
    finally:
        process.send_signal(signal.SIGINT)
        process.wait(timeout=5)


def controller_string(getter, controller):
    value = PTR()
    checked(getter(controller, C.byref(value)), getter.__name__)
    if not value:
        raise ValueError("missing controller string")
    try:
        buf = C.create_string_buffer(256)
        if not as_string(value, buf, len(buf), CF_STRING_ENCODING_ASCII):
            raise ValueError("controller string conversion failed")
        return buf.value.decode("ascii")
    finally:
        release(value)


def await_browse(log, action, instance):
    deadline = time.monotonic() + 14
    while time.monotonic() < deadline:
        with open(log) as stream:
            for line in stream:
                fields = line.split()
                if len(fields) >= 7 and fields[1] == action and fields[-1] == instance:
                    return
        time.sleep(0.1)
    raise RuntimeError("missing DNS-SD {} for {}".format(action, instance))


@contextmanager
def monitor(service, log):
    with open(log, "wb") as output:
        browser = subprocess.Popen(["dns-sd", "-B", service, "local."], stdout=output)
        try:
            yield log
        finally:
            browser.terminate()
            browser.wait(timeout=5)


def lease(peer, start_mdns):
    ns = ["nsenter", "--no-fork", "-t", peer, "-m", "-n", "-u", "-r"]
    subprocess.check_call(ns + ["ip", "link", "set", "wlan0", "up"])
    subprocess.check_call(ns + ["/sbin/udhcpc", "-n", "-q", "-i", "wlan0", "-t", "4", "-T", "2"])
    address = subprocess.check_output(ns + [str(Path.cwd() / "ip"), "-o", "-4", "addr", "show", "dev", "wlan0"])
    value = ipaddress.ip_interface(address.decode().split()[3])
    if (value.network != ipaddress.ip_network("10.0.0.0/24") or
            not 3 <= value.ip.packed[-1] <= 253 or
            "lease {} {{".format(value.ip) not in open("/var/ADIT/persistent/carplay/dhcpd.leases").read()):
        raise RuntimeError("client address did not match the factory DHCP lease")
    if start_mdns:
        subprocess.check_call(ns + ["/usr/bin/mdnsd"])
    print("discovery verified factory DHCP lease " + str(value.ip))
    return ns, str(value.ip)


@contextmanager
def control_endpoint(ns, address):
    proc = subprocess.Popen(ns + ["python3", "-u", str(Path.cwd() / "control_peer.py"), address], stdout=subprocess.PIPE)
    try:
        yield proc, int(proc.stdout.readline())
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=5)
        proc.stdout.close()


def main(peer, adapter_path=None, radio=None):
    events = queue.Queue()

    @EVENT_CALLBACK
    def observe(client, event, controller, context):
        # Retain the borrowed controller for synchronous use off the callback queue.
        try:
            if event == 0:
                mac = (C.c_ubyte * 6)()
                checked(get_mac(controller, mac), "read Bluetooth address")
                events.put((event, controller_string(copy_name, controller), bytes(mac),
                            controller_string(copy_version, controller), retain(controller)))
            elif event == 1:
                events.put((event,))
        except Exception as error:
            events.put(error)

    server, client = PTR(), PTR()
    checked(create_server(C.byref(server)), "create receiver")
    previous_ports = listening_ports()
    control_server(server, b"startServer")
    receiver_ports = listening_ports() - previous_ports
    if len(receiver_ports) != 1:
        raise RuntimeError("receiver started with unexpected listening ports {}".format(sorted(receiver_ports)))
    receiver_port, = receiver_ports
    checked(create_client(C.byref(client), server, observe, None), "create control client")
    checked(start_client(client), "start control client")
    service = "_carplay-ctrl._tcp"
    control = "_gr86-test._tcp"
    if adapter_path:
        from verify_handoff import associate_station, authorize_handoff, transfer
    bt_addresses = Path("bluetooth-addresses").read_text().splitlines() if radio == "--radio" else None
    phone_id = bt_addresses[1] if bt_addresses else FIXTURE_ID
    with monitor(service, "browse.log") as log, monitor(control, "control.log") as control_log:
        for round_no, (name, version) in enumerate((("GR86BenchPhone", "101.1"), ("GR86BenchReturn", "101.2"))):
            with ExitStack() as session:
                if adapter_path:
                    offered, link = session.enter_context(authorize_handoff(adapter_path, bt_addresses))
                    if radio == "--radio":
                        session.enter_context(associate_station(peer, offered))
                ns, address = lease(peer, round_no == 0)
                if bt_addresses:
                    assert transfer(*link, b"GR86 overlap check") == b"GR86 overlap check"
                    print("radio verified encrypted RFCOMM data exchange while the Wi-Fi station holds its lease")
                if round_no == 0:
                    with advertise(peer, control, "Unrelated", "1.0") as unrelated:
                        await_browse(control_log, "Add", "Unrelated")
                        if unrelated.poll() is not None or not events.empty():
                            raise RuntimeError("unrelated service control failed")
                with control_endpoint(ns, address) as (endpoint, port), advertise(peer, service, name, version, port, phone_id):
                    await_browse(log, "Add", name)
                    event = events.get(timeout=14)
                    if isinstance(event, Exception):
                        raise event
                    if event[:4] != (0, name, bytes.fromhex(phone_id.replace(":", "")), version):
                        raise RuntimeError("unexpected controller identity")
                    controller = event[4]
                    try:
                        checked(connect(client, controller), "controller connect")
                        output, _ = endpoint.communicate(timeout=6)
                        if endpoint.returncode or output.strip() != b"connect received":
                            raise RuntimeError("the peer did not observe the controller connection request")
                        subprocess.check_call(ns + ["python3", "-u", str(Path.cwd() / "control_peer.py"),
                                                    "--receiver-options", str(receiver_port)])
                        checked(disconnect(client, controller), "controller disconnect")
                    finally:
                        release(controller)
                    print("discovery verified controller {}, source {}, connection request over TCP".format(
                        name, version))
                await_browse(log, "Rmv", name)
                try:
                    event = events.get(timeout=4)
                except queue.Empty:
                    print("discovery observed DNS-SD withdrawal without a controller removal within 4 seconds")
                else:
                    if event != (1,):
                        raise RuntimeError("unexpected withdrawal event {!r}".format(event))
                subprocess.check_call(ns + ["ip", "addr", "flush", "dev", "wlan0"])
                subprocess.check_call(ns + ["ip", "link", "set", "wlan0", "down"])
        print("discovery verified unrelated service control and two DNS-SD withdrawals")
    if adapter_path:
        print("GR86_WIRELESS_HANDOFF_VERIFIED")
    if radio == "--radio":
        print("GR86_WIFI_ASSOCIATION_VERIFIED")
        print("GR86_BLUETOOTH_HANDOFF_VERIFIED")
    control_server(server, b"stopServer")
    print("GR86_DISCOVERY_VERIFIED")


if __name__ == "__main__":
    main(*sys.argv[1:])
