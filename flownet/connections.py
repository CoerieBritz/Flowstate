"""Every open connection and listening port on this PC."""

from __future__ import annotations

import socket
from typing import Callable

import psutil

from .portscan import service_name

# (pid, local port, remote IP, remote port) → bytes sent and received
Totals = "dict[tuple[int, int, str, int], tuple[int, int]]"


def _address(addr) -> str:
    return f"[{addr.ip}]:{addr.port}" if ":" in addr.ip else f"{addr.ip}:{addr.port}"


def table(process_name: "Callable[[int | None], str]", totals: "Totals | None") -> "list[dict]":
    """
    totals: measured traffic per connection, or None if it isn't being
    measured. Then tx and rx are None too: they are never estimated.
    """
    names: "dict[int | None, str | None]" = {}
    rows = []
    for c in psutil.net_connections("inet"):
        if not c.laddr:
            continue
        if c.pid not in names:
            name = process_name(c.pid)
            names[c.pid] = None if name == "unknown" else name
        protocol = "tcp" if c.type == socket.SOCK_STREAM else "udp"
        tx = rx = None
        if c.raddr and totals is not None:
            key = (c.pid or 0, c.laddr.port, c.raddr.ip.removeprefix("::ffff:"), c.raddr.port)
            tx, rx = totals.get(key, (0, 0))
        # The service is at the well-known end: theirs, or ours when listening
        port = c.raddr.port if c.raddr else c.laddr.port
        rows.append({
            "protocol": protocol.upper(), "local": _address(c.laddr),
            "remote": _address(c.raddr) if c.raddr else None,
            "port": port, "service": service_name(port, protocol),
            "state": None if c.status == psutil.CONN_NONE else c.status,
            "tx": tx, "rx": rx, "process": names[c.pid], "pid": c.pid,
        })
    order = {"ESTABLISHED": 0, "LISTEN": 2, None: 3}
    return sorted(rows, key=lambda r: (order.get(r["state"], 1), (r["process"] or "~").lower(), r["local"]))
