"""
Windows' own packet counters per protocol, for IPv4 and IPv6 together.

They need no administrator rights, but count packets only, not bytes, and
include packets that programs on this PC send to each other.
"""

from __future__ import annotations

import ctypes
import socket
import sys
from ctypes import wintypes

# Function, number of 32-bit fields, and which of them count packets in / out
_SOURCES = {
    "TCP": ("GetTcpStatisticsEx", 15, (9, 10)),
    "UDP": ("GetUdpStatisticsEx", 5, (0, 3)),
    "ICMP": ("GetIcmpStatisticsEx", 2 * 258, (0, 258)),
}
_FAMILIES = (socket.AF_INET, socket.AF_INET6)

Reading = "dict[str, tuple[int, ...]]"


def read() -> Reading:
    """Raw counters since Windows started. Compare two with packets_between()."""
    if sys.platform != "win32":
        return {}
    api, out = ctypes.WinDLL("iphlpapi"), {}
    for name, (function, size, fields) in _SOURCES.items():
        values: "list[int]" = []
        for family in _FAMILIES:
            buffer = (wintypes.DWORD * size)()
            if getattr(api, function)(ctypes.byref(buffer), int(family)) == 0:
                values += [buffer[i] for i in fields]
            else:
                values += [0] * len(fields)         # this IP version is off
        out[name] = tuple(values)
    return out


def packets_between(old: Reading, new: Reading) -> "dict[str, int]":
    """Packets per protocol, in and out, between two readings."""
    # 32-bit counters start again at 0 when full; the modulo hides that
    return {name: sum((b - a) % 2**32 for a, b in zip(old[name], new[name])) for name in new if name in old}
