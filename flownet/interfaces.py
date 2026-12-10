"""The network adapter this PC uses to reach other networks."""

from __future__ import annotations

import socket

import psutil

NO_INTERFACE = {"name": None, "ip": None, "netmask": None, "mac": None,
                "linkMbps": None, "connected": False}


def _local_ip() -> "str | None":
    """Our address on the default route. Connecting UDP sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))         # reserved for documentation
            ip = s.getsockname()[0]
        except OSError:
            return None
    return None if ip.startswith(("0.", "127.")) else ip


def active_interface() -> dict:
    """Name, address and link speed of the adapter holding the default route."""
    ip = _local_ip()
    if ip is None:
        return dict(NO_INTERFACE)
    for name, addresses in psutil.net_if_addrs().items():
        mine = next((a for a in addresses if a.family == socket.AF_INET and a.address == ip), None)
        if not mine:
            continue
        stats = psutil.net_if_stats().get(name)
        return {
            "name": name, "ip": ip, "netmask": mine.netmask,
            "mac": next((a.address.lower().replace("-", ":") for a in addresses
                         if a.family == psutil.AF_LINK), None),
            # Windows reports 0 when an adapter doesn't give its speed
            "linkMbps": (stats.speed or None) if stats else None,
            "connected": bool(stats and stats.isup),
        }
    return {**NO_INTERFACE, "ip": ip}
