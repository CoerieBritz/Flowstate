"""
Packet capture through Npcap, if the user has installed it.

FlowState never bundles, downloads or installs Npcap. It is used read-only:
the functions that send packets are not loaded at all. Only this PC's own
traffic is captured (no promiscuous mode).

Captured packets can hold private data. They stay in memory, are written to
disk only when the user exports them, and are never logged.
"""

from __future__ import annotations

import ctypes
import os
import socket
import struct
import sys
import threading
from ctypes import POINTER, Structure, byref, c_char_p, c_int, c_ubyte, c_uint, c_ushort, c_void_p
from pathlib import Path
from typing import NamedTuple

MAX_PACKETS = 20_000
MAX_BYTES = 64 * 1024 * 1024
_SNAPLEN = 65535            # bytes kept of each packet: all of it
_WAIT_MS = 200              # how long Npcap may wait for packets

_DLL = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "Npcap" / "wpcap.dll"


def installed() -> bool:
    return sys.platform == "win32" and _DLL.exists()


class Packet(NamedTuple):
    seconds: int
    microseconds: int
    length: int             # on the wire; data can be shorter
    data: bytes


# ── Npcap's C interface (pcap.h) ──────────────────────────────────────

class _SockAddr(Structure):
    _fields_ = [("family", c_ushort), ("port", c_ushort), ("ipv4", c_ubyte * 4)]


class _Address(Structure):
    pass


_Address._fields_ = [("next", POINTER(_Address)), ("addr", POINTER(_SockAddr)), ("netmask", c_void_p),
                     ("broadaddr", c_void_p), ("dstaddr", c_void_p)]


class _Device(Structure):
    pass


_Device._fields_ = [("next", POINTER(_Device)), ("name", c_char_p), ("description", c_char_p),
                    ("addresses", POINTER(_Address)), ("flags", c_uint)]


class _Header(Structure):       # Windows' "long" in timeval has 32 bits
    _fields_ = [("seconds", ctypes.c_int32), ("microseconds", ctypes.c_int32), ("caplen", c_uint), ("len", c_uint)]


class _Program(Structure):
    _fields_ = [("length", c_uint), ("instructions", c_void_p)]


_FUNCTIONS = {
    "pcap_findalldevs": (c_int, [POINTER(POINTER(_Device)), c_char_p]),
    "pcap_freealldevs": (None, [POINTER(_Device)]),
    "pcap_open_live": (c_void_p, [c_char_p, c_int, c_int, c_int, c_char_p]),
    "pcap_datalink": (c_int, [c_void_p]),
    "pcap_compile": (c_int, [c_void_p, POINTER(_Program), c_char_p, c_int, c_uint]),
    "pcap_setfilter": (c_int, [c_void_p, POINTER(_Program)]),
    "pcap_freecode": (None, [POINTER(_Program)]),
    "pcap_next_ex": (c_int, [c_void_p, POINTER(POINTER(_Header)), POINTER(POINTER(c_ubyte))]),
    "pcap_geterr": (c_char_p, [c_void_p]),
    "pcap_close": (None, [c_void_p]),
}


class _Npcap:
    """Thin wrapper: opens an adapter and reads packets."""

    def __init__(self) -> None:
        if not installed():
            raise ValueError("Npcap isn't installed on this PC")
        self._dll = ctypes.CDLL(str(_DLL))
        for name, (result, arguments) in _FUNCTIONS.items():
            function = getattr(self._dll, name)
            function.restype, function.argtypes = result, arguments
        self._handle: "int | None" = None

    def _device(self, ip: str) -> bytes:
        """Npcap's name for the adapter that has this IPv4 address."""
        first, error = POINTER(_Device)(), ctypes.create_string_buffer(256)
        if self._dll.pcap_findalldevs(byref(first), error) != 0:
            raise OSError(f"Npcap could not list the adapters: {_text(error.value)}")
        wanted, seen = socket.inet_aton(ip), False
        try:
            device = first
            while device:
                seen = True
                address = device.contents.addresses
                while address:
                    a = address.contents.addr
                    if a and a.contents.family == socket.AF_INET and bytes(a.contents.ipv4) == wanted:
                        return device.contents.name
                    address = address.contents.next
                device = device.contents.next
        finally:
            if first:
                self._dll.pcap_freealldevs(first)
        if not seen:
            raise OSError("Npcap shows no adapters. It may have been installed for administrators only: "
                          "run FlowState as administrator.")
        raise OSError("Npcap doesn't know the adapter you are using. Try restarting your PC.")

    def open(self, ip: str, filter_text: str) -> int:
        """Start listening; returns the link type. ValueError for a bad filter."""
        error = ctypes.create_string_buffer(256)
        self._handle = self._dll.pcap_open_live(self._device(ip), _SNAPLEN, 0, _WAIT_MS, error)
        if not self._handle:
            raise OSError(f"Npcap could not open the adapter: {_text(error.value)}")
        if filter_text:
            program = _Program()
            if self._dll.pcap_compile(self._handle, byref(program), filter_text.encode(), 1, 0xFFFFFFFF) != 0:
                raise ValueError(f"That filter isn't valid: {_text(self._dll.pcap_geterr(self._handle))}")
            failed = self._dll.pcap_setfilter(self._handle, byref(program)) != 0
            self._dll.pcap_freecode(byref(program))
            if failed:
                raise ValueError(f"That filter can't be used: {_text(self._dll.pcap_geterr(self._handle))}")
        return self._dll.pcap_datalink(self._handle)

    def read(self) -> "Packet | None":
        """The next packet, or None after a short wait without one."""
        header, data = POINTER(_Header)(), POINTER(c_ubyte)()
        result = self._dll.pcap_next_ex(self._handle, byref(header), byref(data))
        if result == 0:
            return None
        if result != 1:
            raise OSError(f"Npcap stopped: {_text(self._dll.pcap_geterr(self._handle))}")
        h = header.contents
        return Packet(h.seconds, h.microseconds, h.len, ctypes.string_at(data, min(h.caplen, _SNAPLEN)))

    def close(self) -> None:
        if self._handle:
            self._dll.pcap_close(self._handle)
            self._handle = None


def _text(message: "bytes | None") -> str:
    return (message or b"unknown reason").decode("utf-8", "replace").strip()


# ── One capture ───────────────────────────────────────────────────────

class Capture:
    """open() and run() block: call them from a thread. stop() may be called from any."""

    def __init__(self, ip: str, filter_text: str) -> None:
        self._ip, self._filter = ip, filter_text
        self._stop = threading.Event()
        self.packets: "list[Packet]" = []
        self.size = 0
        self.link_type = 0
        self.full = False           # stopped because a limit was reached

    def run(self, opened) -> None:
        """Capture until stop() or a limit. opened() is called once it listens."""
        npcap = _Npcap()
        try:
            self.link_type = npcap.open(self._ip, self._filter)
            opened()
            while not self._stop.is_set():
                packet = npcap.read()
                if packet is None:
                    continue
                self.packets.append(packet)
                self.size += len(packet.data)
                if len(self.packets) >= MAX_PACKETS or self.size >= MAX_BYTES:
                    self.full = True
                    return
        finally:
            npcap.close()

    def stop(self) -> None:
        self._stop.set()

    def save(self, path: Path) -> None:
        """Write a standard .pcap file, which Wireshark and others can open."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, _SNAPLEN, self.link_type))
            for p in list(self.packets):
                fh.write(struct.pack("<IIII", p.seconds, p.microseconds, len(p.data), p.length))
                fh.write(p.data)
