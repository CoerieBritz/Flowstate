"""
Ping through Windows' own ICMP API (iphlpapi.dll).

Needs no administrator rights, starts no process, and does not depend on the
Windows language. IPv4 only.
"""

from __future__ import annotations

import ctypes
import ipaddress
import re
import socket
import struct
import sys
import threading
import time
from collections import deque
from ctypes import wintypes
from typing import NamedTuple

REPLIED = 0             # the target answered
HOP = 11013             # a router on the way answered: the TTL ran out there
_NO_ANSWER = 11010

_PAYLOAD = b"FlowState ping".ljust(32, b"\0")
_HOST_RE = re.compile(r"(?=.{1,253}$)[A-Za-z0-9_]([A-Za-z0-9_-]{0,62})(\.[A-Za-z0-9_-]{1,63})*\.?$")


class Reply(NamedTuple):
    status: int             # REPLIED, HOP, or a Windows error code
    ip: "str | None"        # who answered
    ms: "float | None"      # round trip; None without an answer


class _Options(ctypes.Structure):
    _fields_ = [("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte), ("Flags", ctypes.c_ubyte),
                ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]


class _EchoReply(ctypes.Structure):
    _fields_ = [("Address", wintypes.ULONG), ("Status", wintypes.ULONG),
                ("RoundTripTime", wintypes.ULONG), ("DataSize", wintypes.USHORT),
                ("Reserved", wintypes.USHORT), ("Data", ctypes.c_void_p), ("Options", _Options)]


if sys.platform == "win32":
    _api = ctypes.WinDLL("iphlpapi", use_last_error=True)
    _api.IcmpCreateFile.restype = wintypes.HANDLE
    _api.IcmpSendEcho.restype = wintypes.DWORD
    _api.IcmpSendEcho.argtypes = [
        wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p, wintypes.WORD, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
_INVALID_HANDLE = wintypes.HANDLE(-1).value
_local = threading.local()      # one ICMP handle per thread, kept for its lifetime


def echo(ip: str, ttl: int = 128, timeout_ms: int = 1000) -> Reply:
    """Send one ping to an IPv4 address. Blocks until the answer or timeout."""
    handle = getattr(_local, "handle", None)
    if handle is None:
        handle = _api.IcmpCreateFile()
        if handle in (None, _INVALID_HANDLE):
            raise OSError(ctypes.get_last_error(), "Windows could not open its ping service")
        _local.handle = handle
    buffer = ctypes.create_string_buffer(ctypes.sizeof(_EchoReply) + len(_PAYLOAD) + 8)
    options = _Options(Ttl=ttl)
    address = struct.unpack("<L", socket.inet_aton(ip))[0]
    start = time.perf_counter()
    answers = _api.IcmpSendEcho(handle, address, _PAYLOAD, len(_PAYLOAD), ctypes.byref(options),
                                buffer, len(buffer), timeout_ms)
    measured = (time.perf_counter() - start) * 1000
    if not answers:
        return Reply(ctypes.get_last_error() or _NO_ANSWER, None, None)
    reply = _EchoReply.from_buffer(buffer)
    if reply.Status not in (REPLIED, HOP):
        return Reply(reply.Status, None, None)
    # Windows counts whole milliseconds. Our own clock is finer, but reads too
    # high when this thread had to wait for its turn: then trust Windows.
    ms = measured if measured - reply.RoundTripTime <= 1.5 else float(reply.RoundTripTime)
    return Reply(reply.Status, socket.inet_ntoa(struct.pack("<L", reply.Address)), round(ms, 2))


def resolve(target: str) -> str:
    """IPv4 address of a host name or address. ValueError says what is wrong."""
    target = target.strip()
    try:
        address = ipaddress.ip_address(target)
    except ValueError:
        if not _HOST_RE.match(target) or re.fullmatch(r"[\d.]+", target):
            raise ValueError("Enter an IP address or host name") from None
        try:
            found = socket.getaddrinfo(target, None, socket.AF_INET, socket.SOCK_DGRAM)
        except OSError:
            raise ValueError(f"No IPv4 address found for {target}") from None
        address = ipaddress.ip_address(found[0][4][0])
    if address.version != 4:
        raise ValueError("Only IPv4 addresses are supported")
    if address.is_unspecified or address.is_multicast or address == ipaddress.ip_address("255.255.255.255"):
        raise ValueError(f"{address} is not the address of one device")
    return str(address)


class PingStats:
    """Loss, average and jitter over the last *window* pings."""

    def __init__(self, window: int) -> None:
        self._samples: "deque[tuple[float | None, float | None]]" = deque(maxlen=window)
        self._last: "float | None" = None

    def add(self, ms: "float | None") -> "float | None":
        """Record one result; return its change from the previous answer."""
        change = abs(ms - self._last) if ms is not None and self._last is not None else None
        if ms is not None:
            self._last = ms
        self._samples.append((ms, change))
        return None if change is None else round(change, 2)

    def summary(self) -> dict:
        answers = [ms for ms, _ in self._samples if ms is not None]
        changes = [c for _, c in self._samples if c is not None]
        total = len(self._samples)
        return {
            "avg": round(sum(answers) / len(answers), 2) if answers else None,
            "jitter": round(sum(changes) / len(changes), 2) if changes else None,
            "loss": round(100 * (total - len(answers)) / total, 1) if total else None,
        }
