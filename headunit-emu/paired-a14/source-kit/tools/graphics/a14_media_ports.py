"""Fixed receiver forwards and pre-connect checks for one paired A14 boot.

This module opens no sockets. Apply the mappings to isolated_args() before
adding hardware options. The caller owns preflight, listener lifetime and
closing established streams on loss of ownership.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
import math
import time

from a14_projection_link import GUEST, HOST, isolated_args, isolated_nic
from controller_answer import OwnerBinding, usable_ipv4
from controller_handoff import OwnerLease, _valid_lease
from selected_ap_controller import SelectedApController, require_selected


# Windows loopback port, guest TCP port. Matches ReceiverAdapter.
MEDIA_PORTS = ((17081, 7000), (17082, 5001), (17083, 6030))
_UPSTREAMS = tuple(("127.0.0.1", port) for port, _ in MEDIA_PORTS)


def add_controller_ports(args, *, inlet, controller):
    """Add one guestfwd and the return inlet upstream of the metadata mirror."""
    if (type(args) is not list or len(args) < 4 or args[0] != "-netdev" or
            not args[1].startswith(isolated_nic()[1] + ",hostfwd=") or
            args[2:4] != isolated_nic()[2:4] or "guestfwd=" in args[1] or
            any(type(p) is not int or not 1024 <= p <= 65535 for p in (inlet, controller)) or
            inlet == controller or not any("id=projection_watch," in x for x in args)):
        raise ValueError("expected one mirrored A14 media LAN")
    args[1] += f",guestfwd=tcp:192.0.2.11:19701-tcp:127.0.0.1:{controller}"
    args[4:4] = [
        "-chardev", f"socket,id=projection_in,host=127.0.0.1,port={inlet},server=off",
        "-object", "filter-redirector,id=projection_ctrl,netdev=projection,queue=tx,indev=projection_in",
    ]


def attach_media_ports(args: list[str], *, feed_port: int, uart_port: int | None = None,
                       reserved_ports: Iterable[int] = ()) -> None:
    """Extend only the unmodified, mirrored projection NIC, exactly once.

    Pass any other host TCP reservations (e.g. factory link and inlet).
    Actual availability is checked by QEMU when it binds the forwards.
    """
    if (type(args) is not list or type(feed_port) is not int or
            args != isolated_args(feed_port, uart_port=uart_port)):
        raise ValueError("expected the original mirrored projection arguments")
    occupied = {feed_port}
    if uart_port is not None:
        occupied.add(uart_port)
    for port in reserved_ports:
        if type(port) is not int or not 1 <= port <= 65535 or port in occupied:
            raise ValueError("invalid or overlapping local TCP port")
        occupied.add(port)
    if any(port in occupied for port, _ in MEDIA_PORTS):
        raise ValueError("receiver forward overlaps a local TCP port")
    args[1] += "".join(f",hostfwd=tcp:127.0.0.1:{local}-{GUEST}:{guest}"
                       for local, guest in MEDIA_PORTS)


def _endpoint(value) -> bool:
    return (type(value) is tuple and len(value) == 2 and type(value[0]) is str
            and type(value[1]) is int and 1 <= value[1] <= 65535)


def require_media_peer(peer, upstream, *, binding: OwnerBinding, ap,
                       read_owner: Callable[[], OwnerLease], selected: SelectedApController,
                       clock: Callable[[], float] = time.monotonic) -> None:
    """Bind the keyword arguments for use as Bridge.traffic_factory.

    Only the selected peer's IPv4 address is fixed. Its TCP source port is
    independent of the controller service port. No local probe exception.
    A rejection must raise because Bridge treats None as permission to relay.
    """
    def current() -> float:
        lease = read_owner()
        now = clock()
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ValueError
        _valid_lease(lease, now)
        if lease.binding != binding:
            raise ValueError
        return now

    try:
        if (not _endpoint(upstream) or upstream not in _UPSTREAMS or not _endpoint(peer)
                or not isinstance(binding, OwnerBinding)
                or (binding.guest_ipv4, binding.gateway_ipv4) != (GUEST, HOST)
                or not isinstance(selected, SelectedApController)
                or peer[0] != selected.record.ipv4 or peer[0] in (GUEST, HOST)
                or usable_ipv4(peer[0]) == usable_ipv4(binding.ap_ipv4)):
            raise ValueError
        before = current()
        record = require_selected(selected, binding, ap, now=before)
        # The AP check can outlive the selection or the owner's current lease.
        after = current()
        if (record.ipv4 != peer[0] or not math.isfinite(record.expires_at)
                or not math.isfinite(selected.selected_at)
                or not selected.selected_at <= before <= after < record.expires_at):
            raise ValueError
    except Exception:
        raise RuntimeError("receiver TCP peer is not current") from None
