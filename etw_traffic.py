"""
Real per-process network traffic on Windows, via ETW.

Windows' own "Microsoft-Windows-Kernel-Network" event source reports every TCP
and UDP send/receive with its process ID, size and addresses. TrafficMeter
listens to it and adds the sizes up per connection.

Needs administrator rights. start() returns False when they (or anything else)
are missing, and the backend then falls back to estimating.

Standard library only (ctypes).
"""

from __future__ import annotations

import ctypes
import socket
import struct
import sys
import threading
import uuid
from ctypes import POINTER, Structure, byref, c_int64, c_uint16, c_uint32, c_uint64, c_void_p, c_wchar_p, sizeof
from typing import Callable, NamedTuple

_PROVIDER = uuid.UUID("7dd42a49-5329-4832-8dfd-43d979153a88")
_SESSION = "FlowState-Traffic"

_ERROR_SUCCESS = 0
_INVALID_HANDLE = 0xFFFFFFFFFFFFFFFF

# Event ID → (is_sent, address family, source is the remote side)
# "daddr" is the remote side in every event except received UDP, which names
# the addresses as they appear in the packet.
_EVENTS = {
    10: (True,  4, False), 11: (False, 4, False),   # TCP IPv4 sent / received
    26: (True,  6, False), 27: (False, 6, False),   # TCP IPv6
    42: (True,  4, False), 43: (False, 4, True),    # UDP IPv4
    58: (True,  6, False), 59: (False, 6, True),    # UDP IPv6
}
_UDP_EVENTS = {42, 43, 58, 59}
# PID, size, daddr, saddr, dport, sport (ports and addresses in network order)
_V4 = struct.Struct("<II4s4s2s2s")
_V6 = struct.Struct("<II16s16s2s2s")
_PORT = struct.Struct(">H")


# ── ETW structures (64-bit layout) ────────────────────────────────────

class _Guid(Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]


class _WnodeHeader(Structure):
    _fields_ = [("BufferSize", c_uint32), ("ProviderId", c_uint32),
                ("HistoricalContext", c_uint64), ("TimeStamp", c_int64),
                ("Guid", _Guid), ("ClientContext", c_uint32), ("Flags", c_uint32)]


class _TraceProperties(Structure):
    _fields_ = [("Wnode", _WnodeHeader)] + [(n, c_uint32) for n in (
        "BufferSize", "MinimumBuffers", "MaximumBuffers", "MaximumFileSize",
        "LogFileMode", "FlushTimer", "EnableFlags", "AgeLimit", "NumberOfBuffers",
        "FreeBuffers", "EventsLost", "BuffersWritten", "LogBuffersLost",
        "RealTimeBuffersLost")] + [
        ("LoggerThreadId", c_void_p), ("LogFileNameOffset", c_uint32),
        ("LoggerNameOffset", c_uint32),
        # Windows writes the session name after the structure
        ("_name", ctypes.c_wchar * 256)]


class _EventRecord(Structure):
    _fields_ = [("_head", ctypes.c_ubyte * 40), ("EventId", c_uint16),
                ("_mid", ctypes.c_ubyte * 44), ("UserDataLength", c_uint16),
                ("ExtendedData", c_void_p), ("UserData", c_void_p),
                ("UserContext", c_void_p)]


_EventCallback = ctypes.WINFUNCTYPE(None, POINTER(_EventRecord)) if sys.platform == "win32" else None


class _TraceLogfile(Structure):
    _fields_ = [("LogFileName", c_wchar_p), ("LoggerName", c_wchar_p),
                ("CurrentTime", c_int64), ("BuffersRead", c_uint32),
                ("ProcessTraceMode", c_uint32),
                ("_CurrentEvent", c_uint64 * 11), ("_LogfileHeader", c_uint64 * 35),
                ("BufferCallback", c_void_p), ("BufferSize", c_uint32),
                ("Filled", c_uint32), ("EventsLost", c_uint32),
                ("EventRecordCallback", c_void_p), ("IsKernelTrace", c_uint32),
                ("Context", c_void_p)]


class Flow(NamedTuple):
    """Bytes one process moved over one connection since the last read."""
    pid: int
    name: str
    local_port: int
    remote_ip: str
    remote_port: int
    sent: int
    recv: int
    protocol: str = "tcp"       # or "udp"


def _hint(err: int) -> str:
    return ": administrator rights needed" if err == 5 else ""


def _ip(raw: bytes) -> str:
    if len(raw) == 4:
        return socket.inet_ntoa(raw)
    if raw[:12] == b"\0" * 10 + b"\xff\xff":        # IPv4-mapped IPv6
        return socket.inet_ntoa(raw[12:])
    return socket.inet_ntop(socket.AF_INET6, raw)


def _is_loopback(raw: bytes) -> bool:
    if len(raw) == 4:
        return raw[0] == 127
    return raw == b"\0" * 15 + b"\x01" or raw[:13] == b"\0" * 10 + b"\xff\xff\x7f"


class TrafficMeter:
    """Counts real network bytes per process and connection."""

    def __init__(self, name_of: Callable[[int], str]) -> None:
        # Names are looked up when a process first shows traffic, because a
        # short-lived one may be gone by the next read. name_of must return
        # "unknown" for a process that no longer exists.
        self._name_of = name_of
        self._lock = threading.Lock()
        self._flows: dict[tuple, list[int]] = {}
        self._names: dict[int, str] = {}
        self._previous_names: dict[int, str] = {}
        self._session = c_uint64(0)
        self._trace: int = _INVALID_HANDLE
        self._callback = None       # must stay referenced while ETW uses it
        self.running = False

    # ── lifecycle ─────────────────────────────────────────────────────

    @staticmethod
    def _properties() -> _TraceProperties:
        p = _TraceProperties()
        p.Wnode.BufferSize = sizeof(p)
        p.Wnode.Flags = 0x00020000          # WNODE_FLAG_TRACED_GUID
        p.Wnode.ClientContext = 1
        p.BufferSize = 64                   # KB per buffer
        p.MinimumBuffers = 16
        p.MaximumBuffers = 128
        p.LogFileMode = 0x00000100          # EVENT_TRACE_REAL_TIME_MODE
        p.FlushTimer = 1                    # deliver events at least every second
        p.LoggerNameOffset = _TraceProperties._name.offset
        return p

    def start(self) -> bool:
        if sys.platform != "win32" or sizeof(c_void_p) != 8:
            return False
        try:
            return self._start()
        except Exception as exc:
            print(f"[ETW] Could not start: {exc}")
            self.stop()
            return False

    def _start(self) -> bool:
        api = ctypes.WinDLL("advapi32")
        api.StartTraceW.argtypes = [POINTER(c_uint64), c_wchar_p, c_void_p]
        api.ControlTraceW.argtypes = [c_uint64, c_wchar_p, c_void_p, c_uint32]
        api.EnableTraceEx2.argtypes = [c_uint64, c_void_p, c_uint32, ctypes.c_ubyte,
                                       c_uint64, c_uint64, c_uint32, c_void_p]
        api.OpenTraceW.argtypes = [c_void_p]
        api.OpenTraceW.restype = c_uint64
        api.ProcessTrace.argtypes = [POINTER(c_uint64), c_uint32, c_void_p, c_void_p]
        api.CloseTrace.argtypes = [c_uint64]
        for fn in (api.StartTraceW, api.ControlTraceW, api.EnableTraceEx2,
                   api.ProcessTrace, api.CloseTrace):
            fn.restype = c_uint32
        self._api = api

        # A session outlives a process that was killed: clear any leftover.
        api.ControlTraceW(0, _SESSION, byref(self._properties()), 1)

        err = api.StartTraceW(byref(self._session), _SESSION, byref(self._properties()))
        if err != _ERROR_SUCCESS:
            print(f"[ETW] Real per-app traffic unavailable (error {err}"
                  f"{_hint(err)}) — using estimates")
            self._session.value = 0
            return False

        guid = _Guid.from_buffer_copy(_PROVIDER.bytes_le)
        err = api.EnableTraceEx2(self._session, byref(guid), 1, 4, 0x30, 0, 0, None)
        if err != _ERROR_SUCCESS:
            print(f"[ETW] Could not enable the network event source (error {err}{_hint(err)}) — using estimates")
            self.stop()
            return False

        log = _TraceLogfile()
        log.LoggerName = _SESSION
        log.ProcessTraceMode = 0x00000100 | 0x10000000   # real time | event record
        self._callback = _EventCallback(self._on_event)
        log.EventRecordCallback = ctypes.cast(self._callback, c_void_p).value
        self._trace = api.OpenTraceW(byref(log))
        if self._trace == _INVALID_HANDLE:
            print("[ETW] Could not open the trace — using estimates")
            self.stop()
            return False

        self.running = True
        threading.Thread(target=self._consume, daemon=True, name="etw").start()
        print("[ETW] Measuring real per-app traffic")
        return True

    def _consume(self) -> None:
        handle = c_uint64(self._trace)
        err = self._api.ProcessTrace(byref(handle), 1, None, None)   # blocks until stopped
        if self.running:
            print(f"[ETW] Trace ended unexpectedly (code {err}) — using estimates")
        self.running = False

    def stop(self) -> None:
        self.running = False
        if self._session.value:
            self._api.ControlTraceW(self._session, None, byref(self._properties()), 1)
            self._session.value = 0
        if self._trace != _INVALID_HANDLE:
            self._api.CloseTrace(self._trace)
            self._trace = _INVALID_HANDLE

    # ── events ────────────────────────────────────────────────────────

    def _on_event(self, record) -> None:
        r = record.contents
        kind = _EVENTS.get(r.EventId)
        if kind is None:
            return
        sent, family, source_is_remote = kind
        layout = _V4 if family == 4 else _V6
        if r.UserDataLength < layout.size:
            return
        pid, size, daddr, saddr, dport, sport = layout.unpack(
            ctypes.string_at(r.UserData, layout.size))
        protocol = "udp" if r.EventId in _UDP_EVENTS else "tcp"
        if source_is_remote:
            self._add(sent, pid, size, saddr, daddr, sport, dport, protocol)
        else:
            self._add(sent, pid, size, daddr, saddr, dport, sport, protocol)

    def _add(self, sent: bool, pid: int, size: int,
             remote: bytes, local: bytes, rport: bytes, lport: bytes,
             protocol: str) -> None:
        if _is_loopback(remote):            # programs talking on this PC
            return
        key = (pid, lport, remote, rport, protocol)
        with self._lock:
            flow = self._flows.get(key)
            if flow is None:
                if pid not in self._names:
                    name = self._name_of(pid)
                    if name == "unknown":   # exited: events arrive up to 1 s late
                        name = self._previous_names.get(pid, name)
                    self._names[pid] = name
                flow = self._flows[key] = [0, 0]
            flow[0 if sent else 1] += size

    def read(self) -> list[Flow]:
        """Return the traffic since the previous call and start counting afresh."""
        with self._lock:
            flows, self._flows = self._flows, {}
            # Look names up afresh next time, because process IDs get reused
            names, self._names = self._names, {}
            self._previous_names = names
        return [
            Flow(pid, names.get(pid, "unknown"), _PORT.unpack(lport)[0], _ip(remote),
                 _PORT.unpack(rport)[0], sent, recv, protocol)
            for (pid, lport, remote, rport, protocol), (sent, recv) in flows.items()
        ]
