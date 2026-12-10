"""
Which devices are on the local network right now, and which were before.

A device is found by asking for its hardware address (ARP) through Windows'
SendARP. That needs no administrator rights, reaches devices that ignore
pings, and is not fooled by Windows' memory of devices that have left.
"""

from __future__ import annotations

import ctypes
import ipaddress
import re
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from contextlib import closing
from ctypes import wintypes
from pathlib import Path

from . import oui

MAX_SWEEP = 1024            # addresses; a larger network is not swept
MAX_NAME = 60

_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
_ARP_LINE = re.compile(r"^\s*(\d+\.\d+\.\d+\.\d+)\s+((?:[0-9a-f]{2}-){5}[0-9a-f]{2})\s", re.I | re.M)

if sys.platform == "win32":
    _SendARP = ctypes.WinDLL("iphlpapi").SendARP
    _SendARP.argtypes = [wintypes.ULONG, wintypes.ULONG, ctypes.c_void_p, ctypes.c_void_p]
    _SendARP.restype = wintypes.DWORD


# ── Asking the network ────────────────────────────────────────────────

def ask_mac(ip: str, own_ip: str) -> "str | None":
    """Hardware address of *ip* if it is there; None after about 3 seconds."""
    mac, size = (ctypes.c_ubyte * 8)(), wintypes.ULONG(8)
    number = [struct.unpack("<L", socket.inet_aton(a))[0] for a in (ip, own_ip)]
    if _SendARP(*number, mac, ctypes.byref(size)) or size.value != 6:
        return None
    return ":".join(f"{b:02x}" for b in mac[:6])


def remembered(own_ip: str, network: ipaddress.IPv4Network) -> "set[str]":
    """Addresses in Windows' ARP table for our adapter. Some may have left."""
    try:
        text = subprocess.run(["arp", "-a", "-N", own_ip], capture_output=True, text=True,
                              timeout=10, **_NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {ip for ip, mac in _ARP_LINE.findall(text) if is_host(ip, network) and int(mac[:2], 16) % 2 == 0}


def local_network(iface: dict) -> ipaddress.IPv4Network:
    """The subnet of the active adapter. ValueError if there is none to search."""
    if not iface["ip"] or not iface["netmask"]:
        raise ValueError("Not connected to a network")
    network = ipaddress.IPv4Network(f"{iface['ip']}/{iface['netmask']}", strict=False)
    if network.prefixlen > 30:
        raise ValueError("This connection has no local network to search (is a VPN on?)")
    return network


def is_host(ip: str, network: ipaddress.IPv4Network) -> bool:
    address = ipaddress.IPv4Address(ip)
    return address in network and address not in (network.network_address, network.broadcast_address)


def sweep_addresses(network: ipaddress.IPv4Network) -> "list[str]":
    if network.num_addresses > MAX_SWEEP:
        raise ValueError(f"This network has {network.num_addresses:,} addresses; "
                         f"FlowState searches at most {MAX_SWEEP:,}")
    return [str(ip) for ip in network.hosts()]


# ── What kind of device ───────────────────────────────────────────────

_TYPE_HINTS = (
    ("phone", r"i?phone|android|pixel|galaxy|ipad|mobile"),
    ("printer", r"printer|laserjet|officejet|deskjet|epson|canon|brother"),
    ("tv", r"tv|roku|chromecast|bravia|shield"),
    ("storage", r"nas|diskstation|synology|qnap"),
    ("router", r"router|access-?point|ap|switch|extender|mesh"),
    ("pc", r"pc|desktop|laptop|notebook|macbook|imac|workstation|server"),
)


def device_type(name: str) -> str:
    """A guess from whole words in the name; "unknown" without a hint."""
    words = name.lower()
    return next((kind for kind, hint in _TYPE_HINTS
                 if re.search(rf"(?<![a-z])(?:{hint})(?![a-z])", words)), "unknown")


# ── Memory ────────────────────────────────────────────────────────────

class Inventory:
    """
    Every device seen, per network, in its own database. A network is
    identified by its gateway's hardware address, so a café's devices never
    mix with the ones at home.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def _open(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self._path)
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE IF NOT EXISTS devices (
                network    TEXT,
                mac        TEXT,
                ip         TEXT,
                host       TEXT,        -- from reverse DNS
                name       TEXT,        -- given by the user
                known      INTEGER,
                first_seen REAL,
                last_seen  REAL,
                PRIMARY KEY (network, mac)
            )""")
        return db

    def record(self, network: str, found: "dict[str, str]", own: "set[str]", now: float) -> None:
        """Store what is there: found maps MAC → IP. *own* MACs start as known."""
        with self._lock, closing(self._open()) as db, db:
            db.executemany(
                "INSERT INTO devices VALUES (?,?,?,NULL,NULL,?,?,?) "
                "ON CONFLICT (network, mac) DO UPDATE SET ip = excluded.ip, last_seen = excluded.last_seen",
                [(network, mac, ip, int(mac in own), now, now) for mac, ip in found.items()])

    def set_host(self, network: str, mac: str, host: str) -> None:
        with self._lock, closing(self._open()) as db, db:
            db.execute("UPDATE devices SET host = ? WHERE network = ? AND mac = ?", (host, network, mac))

    def change(self, network: str, macs: "list[str]", name: "str | None", known: "bool | None") -> None:
        """Give one device a name ("" removes it) and/or mark devices as known."""
        with self._lock, closing(self._open()) as db, db:
            for mac in macs:
                if name is not None:
                    db.execute("UPDATE devices SET name = ? WHERE network = ? AND mac = ?", (name or None, network, mac))
                if known is not None:
                    db.execute("UPDATE devices SET known = ? WHERE network = ? AND mac = ?", (int(known), network, mac))

    def forget(self, network: str, mac: str) -> None:
        with self._lock, closing(self._open()) as db, db:
            db.execute("DELETE FROM devices WHERE network = ? AND mac = ?", (network, mac))

    def devices(self, network: str) -> "list[dict]":
        with self._lock, closing(self._open()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM devices WHERE network = ?", (network,))]


class Discovery:
    """The current network and who is on it. Methods block: call from a thread."""

    def __init__(self, path: Path) -> None:
        self.inventory = Inventory(path)
        self.network: "str | None" = None       # the gateway's MAC
        self._present: "set[str]" = set()       # MACs that answered in the last check
        self._own: "tuple[str | None, str | None]" = (None, None)   # our MAC, gateway's MAC

    def identify(self, iface: dict, gateway: str) -> "str | None":
        """Work out which network this is. Returns the gateway's MAC."""
        network = local_network(iface)
        if not gateway or not is_host(gateway, network):
            raise ValueError("The router of this network isn't known yet. Try again in a moment.")
        # A router is never gone for long: ask twice before giving up
        mac = ask_mac(gateway, iface["ip"]) or ask_mac(gateway, iface["ip"])
        if mac is None:
            raise ValueError(f"Your router ({gateway}) doesn't answer")
        if mac != self.network:
            self.network, self._present = mac, set()
        self._own = (iface["mac"], mac)
        return mac

    def candidates(self, iface: dict) -> "set[str]":
        """Addresses worth asking without a sweep: remembered by Windows or by us."""
        network = local_network(iface)
        ours = {d["ip"] for d in self.inventory.devices(self.network) if is_host(d["ip"], network)}
        return (remembered(iface["ip"], network) | ours) - {iface["ip"]}

    def finish(self, iface: dict, gateway: str, answers: "dict[str, str | None]") -> None:
        """Store one check. answers maps every asked IP → its MAC or None."""
        found: "dict[str, str]" = {}
        for ip in sorted(answers, key=ipaddress.IPv4Address, reverse=True):
            if answers[ip]:
                found[answers[ip]] = ip         # several IPs: the lowest wins…
        found[self.network] = gateway           # …except for the router
        if iface["mac"]:
            found[iface["mac"]] = iface["ip"]
        self.inventory.record(self.network, found, {iface["mac"], self.network}, time.time())
        self._present = set(found)

    def save_names(self, host_name) -> None:
        for d in self.inventory.devices(self.network):
            if d["mac"] in self._present:
                # Docker and others add aliases for our own address
                name = socket.gethostname() if d["mac"] == self._own[0] else host_name(d["ip"])
                if name != d["ip"] and name != d["host"]:
                    self.inventory.set_host(self.network, d["mac"], name)

    def listing(self) -> "list[dict]":
        """The inventory of the current network, as the dashboard shows it."""
        if self.network is None:
            return []
        own, gateway = self._own
        out = []
        for d in self.inventory.devices(self.network):
            mac, name = d["mac"], d["name"] or d["host"] or ""
            out.append({
                "mac": mac, "ip": d["ip"], "name": d["name"], "host": d["host"],
                "vendor": oui.vendor(mac), "privateMac": oui.is_private(mac),
                "type": "gateway" if mac == gateway else "this_pc" if mac == own else device_type(name),
                "known": bool(d["known"]), "online": mac in self._present,
                "firstSeen": d["first_seen"], "lastSeen": d["last_seen"],
            })
        return sorted(out, key=lambda d: ipaddress.IPv4Address(d["ip"]))
