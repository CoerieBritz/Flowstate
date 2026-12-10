#!/usr/bin/env python3
import sys
# Line by line, so that flowstate.log is up to date if we stop suddenly
sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
"""
FLOWSTATE - Local Network Monitor Backend (Windows)
===================================================
Windows-native version. Run from PowerShell as Administrator:

    python flowstate_backend.py

Requirements:
    pip install psutil websockets

How bandwidth is attributed per-process on Windows
---------------------------------------------------
Measured (administrator): etw_traffic.py listens to Windows' own network
events and counts the bytes each process sends and receives per connection.

Estimated (no administrator rights): psutil only knows the system-wide total,
so it is shared out by each process's number of open connections. The payload
field bandwidth_measured tells the dashboard which of the two it is showing.

In the payload, total_sent/total_recv are bytes since the previous frame
("interval" seconds); sent/recv on apps and connections are bytes per second.

Network Map payload
-------------------
Every 30 seconds the backend also:
  - Detects the default gateway  (route print 0.0.0.0 → ipconfig fallback)
  - Determines this machine's IP  (UDP socket trick)
  - Scans the ARP table           (arp -a)
These are sent in every WebSocket frame as:
  gateway     : str   – e.g. "192.168.1.1"
  local_ip    : str   – e.g. "192.168.1.100"
  lan_devices : list  – [{ip, mac, hostname, type}, …]
"""

import argparse
import asyncio
import hmac
import ipaddress
import json
import math
import queue
import re
import secrets
import subprocess
import threading
import time
import socket
import sqlite3
import os
import signal
import ctypes
import errno
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

# ── CLI arguments ─────────────────────────────────────────────────────────────
# Parsed early so path constants below can reference --data-dir immediately.
# parse_known_args is used so Tauri/PyInstaller can inject extra flags safely.
_arg_parser = argparse.ArgumentParser(
    description="FlowState backend",
    add_help=True,
)
_arg_parser.add_argument(
    "--data-dir",
    default=None,
    metavar="PATH",
    help=(
        "Directory for runtime data (history.db, settings.json, snapshots/). "
        "Defaults to ./data/ next to the script/executable when omitted. "
        "Set automatically by the Tauri wrapper to %%APPDATA%%\\com.coerie.flowstate."
    ),
)
_arg_parser.add_argument(
    "--parent-pid",
    type=int,
    default=None,
    metavar="PID",
    help="Exit when this process exits. Set by the Tauri wrapper to its own PID.",
)
_cli_args, _unknown_args = _arg_parser.parse_known_args()

# Must be set before any asyncio usage on Windows
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

try:
    import psutil
except ImportError:
    print("ERROR: psutil is required.")
    print("  pip install psutil")
    sys.exit(1)

try:
    import websockets
except ImportError:
    websockets = None
    print("WARNING: websockets not installed — running terminal-only mode.")
    print("  pip install websockets")


import geoip
import history
from etw_traffic import TrafficMeter
from flownet import icmp
from flownet.service import NetService
from soar import messages as soar_messages
from soar.service import SoarService

# === CONFIGURATION ===
WS_HOST = "localhost"
WS_PORT = 8765
POLL_INTERVAL = 1.0           # seconds between network polls (overridden by settings)
ARP_SCAN_INTERVAL = 30.0      # seconds between ARP / gateway re-scans
TRAFFIC_FLUSH_INTERVAL = 10.0  # seconds between writes of traffic totals
TRAFFIC_RETENTION_DAYS = 30    # older traffic history is deleted

# === PATHS ===================================================================
# _DATA_DIR is set from --data-dir if supplied (Tauri sets %APPDATA%\com.coerie.flowstate),
# otherwise falls back to ./data/ next to the running executable/script.

def _resolve_data_dir() -> Path:
    if _cli_args.data_dir:
        return Path(_cli_args.data_dir)
    # When frozen by PyInstaller (--onefile), __file__ points to the temp
    # extraction dir which is cleaned up after exit.  Use the exe's real
    # location so data survives across runs.
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "data"
    return Path(__file__).parent / "data"

_DATA_DIR = _resolve_data_dir()
_SETTINGS_PATH = _DATA_DIR / "settings.json"

# ── WebSocket auth token ──────────────────────────────────────────────────────

def _dev_token(data_dir: Path) -> str:
    """Return the token kept in ws_token.txt, creating it on first use."""
    path = data_dir / "ws_token.txt"
    try:
        token = path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9a-f]{32}", token):
            return token
    except (OSError, UnicodeDecodeError):
        pass
    token = secrets.token_hex(16)   # 32 hex characters
    data_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    return token


def _share_token_with_dashboard(token: str, dashboard: Path) -> bool:
    """Set VITE_WS_TOKEN in dashboard/.env.local, leaving other lines alone."""
    if not dashboard.is_dir():
        return False
    path = dashboard / ".env.local"
    try:
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        lines = [l for l in old.splitlines() if not l.startswith("VITE_WS_TOKEN=")]
        new = "\n".join([*lines, f"VITE_WS_TOKEN={token}"]) + "\n"
        if new != old:
            path.write_text(new, encoding="utf-8", newline="\n")
        return True
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[WS] Could not write {path}: {exc}")
        return False


def _load_or_create_token() -> str:
    """
    Return the WebSocket auth token.
    - Tauri mode : FLOWSTATE_TOKEN env var is set by the Rust launcher.
    - Dev/PowerShell mode: one token is kept in data/ws_token.txt and also put
      in dashboard/.env.local, where the Vite dev server picks it up.
    """
    token = os.environ.get("FLOWSTATE_TOKEN", "").strip()
    if token:
        print("[WS] Auth token loaded from FLOWSTATE_TOKEN environment variable")
        return token
    token = _dev_token(_DATA_DIR)
    print(f"[WS] Dev mode — using the token in {_DATA_DIR / 'ws_token.txt'}")
    from_source = not getattr(sys, "frozen", False) and not _cli_args.data_dir
    if from_source and _share_token_with_dashboard(token, Path(__file__).parent / "dashboard"):
        print("[WS] Dashboard login is set up in dashboard/.env.local")
    else:
        print(f"[WS] Add to dashboard/.env.local:  VITE_WS_TOKEN={token}")
    return token

_WS_TOKEN: str = _load_or_create_token()

# ── WebSocket allowed origins ─────────────────────────────────────────────────

_ALLOWED_ORIGINS = [
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "http://localhost:5173",
    None,   # Allow connections with no Origin header (native / dev-tools)
]
DB_PATH = _DATA_DIR / "history.db"

# === SETTINGS ================================================================

DEFAULT_SETTINGS: dict = {
    "threat_intel": {
        "virustotal_api_key":  "",
        "abuseipdb_api_key":   "",
        "urlhaus_auth_key":    "",
        "auto_lookup_flagged": True,
        "cache_ttl_hours":     24,
    },
    "alerts": {
        "bandwidth_threshold_mb": 100,
        "poll_interval_seconds":  1,
    },
    "display": {
        "max_connections_shown": 100,
        "max_apps_shown":        30,
    },
    "net": {
        "ping_target": "gateway",      # "gateway", an IPv4 address or a host name
        "allow_public_targets": False,  # may the port scanner leave the local network?
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """Return base with override values applied, preserving all base keys."""
    import copy
    result = copy.deepcopy(base)
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


# API keys: masked before they reach the dashboard, never overwritten by a mask.
_SECRET_KEYS = ("virustotal_api_key", "abuseipdb_api_key", "urlhaus_auth_key")

# (section, key) → (label, min, max). Ranges match the inputs in SettingsTab.jsx.
_NUMERIC_SETTINGS: dict[tuple[str, str], tuple[str, float, float]] = {
    ("threat_intel", "cache_ttl_hours"):       ("Cache lifetime (hours)",       1, 8760),
    ("alerts",       "bandwidth_threshold_mb"): ("Bandwidth threshold (MB)",    1, 10000),
    ("alerts",       "poll_interval_seconds"):  ("Poll interval (seconds)",     1, 10),
    ("display",      "max_connections_shown"):  ("Max connections shown",      10, 1000),
    ("display",      "max_apps_shown"):         ("Max apps shown",              5, 200),
}


def _to_number(value) -> "int | float | None":
    """Return *value* as a finite number, or None if it is not one."""
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(n):
        return None
    return int(n) if n.is_integer() else n


def _validate_setting(section: str, key: str, value):
    """Return the cleaned value for one setting, or raise ValueError."""
    spec = _NUMERIC_SETTINGS.get((section, key))
    if spec:
        label, lo, hi = spec
        n = _to_number(value)
        if n is None or not lo <= n <= hi:
            raise ValueError(f"{label} must be a number from {lo} to {hi}")
        return n
    if (section, key) == ("net", "allow_public_targets") and not isinstance(value, bool):
        raise ValueError("Scanning other targets must be on or off")
    if (section, key) == ("net", "ping_target"):
        value = value.strip() if isinstance(value, str) else ""
        if value != "gateway":
            icmp.resolve(value)         # ValueError if it can't be pinged
        return value
    if key in _SECRET_KEYS and not isinstance(value, str):
        raise ValueError(f"{key} must be text")
    return value


def _repair_settings(settings: dict) -> dict:
    """
    Make settings read from disk safe to use: a bad value must never stop the
    backend from starting. Out-of-range numbers are clamped, anything else
    unusable falls back to its default.
    """
    import copy
    for section, defaults in DEFAULT_SETTINGS.items():
        if not isinstance(settings.get(section), dict):
            settings[section] = copy.deepcopy(defaults)
            print(f"[SETTINGS] '{section}' was unreadable — using defaults")
    for (section, key), (_, lo, hi) in _NUMERIC_SETTINGS.items():
        value = settings[section].get(key)
        n = _to_number(value)
        fixed = DEFAULT_SETTINGS[section][key] if n is None else min(max(n, lo), hi)
        if n != fixed:
            print(f"[SETTINGS] {section}.{key}={value!r} is invalid — using {fixed}")
        settings[section][key] = fixed
    if not isinstance(settings["net"].get("ping_target"), str):
        settings["net"]["ping_target"] = "gateway"
    settings["net"]["allow_public_targets"] = settings["net"].get("allow_public_targets") is True
    for key in _SECRET_KEYS:
        if not isinstance(settings["threat_intel"].get(key), str):
            settings["threat_intel"][key] = ""
    return settings


def _load_settings() -> dict:
    """Load settings.json, creating it with defaults if absent."""
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _SETTINGS_PATH.exists():
        try:
            with open(_SETTINGS_PATH, encoding="utf-8") as f:
                on_disk = json.load(f)
            return _repair_settings(_deep_merge(DEFAULT_SETTINGS, on_disk))
        except Exception as e:
            print(f"[SETTINGS] Failed to load settings.json: {e} — using defaults")
    import copy
    defaults = copy.deepcopy(DEFAULT_SETTINGS)
    _write_settings(defaults)
    return defaults


def _write_settings(settings: dict) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    # Write to a temp file first so a crash mid-write cannot corrupt settings.
    tmp = _SETTINGS_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
    tmp.replace(_SETTINGS_PATH)
    print(f"[SETTINGS] Saved to {_SETTINGS_PATH}")


def _mask_key(key: str) -> str:
    """Mask an API key: keep first 2 + last 4 chars, middle replaced with ****."""
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:2]}{'*' * 4}{key[-4:]}"


def _mask_settings(settings: dict) -> dict:
    """Return a copy of settings with API keys replaced by masked values."""
    import copy
    masked = copy.deepcopy(settings)
    ti = masked.get("threat_intel", {})
    for key in _SECRET_KEYS:
        ti[key] = _mask_key(ti.get(key, ""))
    return masked

# subprocess flag: suppress console windows on Windows
_POPEN_FLAGS: dict = (
    {"creationflags": 0x08000000}   # CREATE_NO_WINDOW
    if sys.platform == "win32" else {}
)


# === DNS CACHE ===
# socket.gethostbyaddr() can take several seconds per IP on Windows, so it
# never runs on the poll path. resolve_host() is non-blocking: it returns the
# cached hostname, or the IP itself while a daemon worker resolves it.
# Results are cached permanently for the lifetime of the process.
_dns_cache: dict[str, str] = {}
_dns_pending: set[str] = set()
_dns_queue: "queue.Queue[str]" = queue.Queue()
_dns_lock = threading.Lock()
_dns_workers_started = False
_DNS_WORKERS = 8


def _dns_worker() -> None:
    while True:
        ip = _dns_queue.get()
        try:
            host = socket.gethostbyaddr(ip)[0]
        except Exception:
            host = ip
        _dns_cache[ip] = host
        with _dns_lock:
            _dns_pending.discard(ip)


def resolve_host(ip: str) -> str:
    """Return the cached hostname for *ip*, or *ip* itself until resolved."""
    global _dns_workers_started
    host = _dns_cache.get(ip)
    if host is not None:
        return host
    with _dns_lock:
        if ip in _dns_pending:
            return ip
        _dns_pending.add(ip)
        if not _dns_workers_started:
            for i in range(_DNS_WORKERS):
                threading.Thread(target=_dns_worker, daemon=True,
                                 name=f"rdns-{i}").start()
            _dns_workers_started = True
    _dns_queue.put(ip)
    return ip


def dns_resolved(ip: str) -> bool:
    """True once a reverse lookup for *ip* has finished (success or failure)."""
    return ip in _dns_cache


# === ADMIN CHECK ===
def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# === ADDRESS HELPERS =========================================================

def _is_loopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def _is_single_remote(ip: str) -> bool:
    """True for the address of one other machine (not broadcast, multicast…)."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (addr.is_multicast or addr.is_loopback or addr.is_unspecified
                or (addr.version == 4 and ip.endswith(".255")))


# === NETWORK INFO ============================================================

def get_local_ip() -> str:
    """
    Return this machine's primary IPv4 address by connecting a UDP socket to
    an external address (no data is actually sent).
    """
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def get_gateway() -> str:
    """
    Return the default IPv4 gateway.

    Strategy:
      1. Parse `route print 0.0.0.0` — language-independent, reliable.
      2. Fall back to `ipconfig` for English-locale machines if (1) fails.
    """
    # ── Strategy 1: route print ──────────────────────────────────────
    try:
        result = subprocess.run(
            ["route", "print", "0.0.0.0"],
            capture_output=True, text=True, timeout=5,
            **_POPEN_FLAGS,
        )
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "0.0.0.0" and parts[1] == "0.0.0.0":
                candidate = parts[2]
                if re.match(r"^\d+\.\d+\.\d+\.\d+$", candidate) and candidate != "On-link":
                    return candidate
    except Exception:
        pass

    # ── Strategy 2: ipconfig fallback ────────────────────────────────
    try:
        result = subprocess.run(
            ["ipconfig"],
            capture_output=True, text=True, timeout=5,
            **_POPEN_FLAGS,
        )
        m = re.search(
            r"Default Gateway[.\s]+:\s+(\d+\.\d+\.\d+\.\d+)",
            result.stdout,
        )
        if m:
            return m.group(1)
    except Exception:
        pass

    return ""


def _classify_device(ip: str, hostname: str, gateway: str, local_ip: str) -> str:
    """Guess a device type from IP position and hostname hints."""
    if ip == gateway:
        return "gateway"
    if ip == local_ip:
        return "this_pc"
    h = hostname.lower()
    if any(k in h for k in ("phone", "android", "iphone", "mobile", "ipad", "galaxy", "pixel")):
        return "phone"
    if any(k in h for k in ("router", "gateway", "gw", "ap", "access-point", "switch")):
        return "router"
    if any(k in h for k in ("printer", "print", "hpdevice", "epson", "canon", "brother")):
        return "printer"
    if any(k in h for k in ("tv", "roku", "firetv", "chromecast", "appletv", "shield")):
        return "tv"
    return "pc"


def scan_arp(gateway: str, local_ip: str) -> list[dict]:
    """
    Parse `arp -a` and return a list of LAN device dicts:
        [{ip, mac, hostname, type}, …]

    Filters out broadcast, multicast, and all-FF addresses.
    """
    try:
        result = subprocess.run(
            ["arp", "-a"],
            capture_output=True, text=True, timeout=10,
            **_POPEN_FLAGS,
        )
    except Exception as exc:
        print(f"[ARP] scan failed: {exc}")
        return []

    devices: list[dict] = []
    seen: set[str] = set()

    for line in result.stdout.splitlines():
        line = line.strip()
        # Match:  192.168.1.1    aa-bb-cc-dd-ee-ff    dynamic
        m = re.match(
            r"^(\d+\.\d+\.\d+\.\d+)"          # IP
            r"\s+((?:[\da-fA-F]{2}[:-]){5}[\da-fA-F]{2})"  # MAC
            r"\s+(\w+)$",                       # type (dynamic/static)
            line,
        )
        if not m:
            continue

        ip, mac, arp_type = m.group(1), m.group(2).lower(), m.group(3)

        # Skip broadcasts, multicasts, and all-FF
        octets = list(map(int, ip.split(".")))
        if octets[3] == 255 or octets[0] >= 224:
            continue
        if mac == "ff-ff-ff-ff-ff-ff":
            continue
        if ip in seen:
            continue
        seen.add(ip)

        hostname = resolve_host(ip)
        dev_type = _classify_device(ip, hostname, gateway, local_ip)

        devices.append({
            "ip": ip,
            "mac": mac,
            "hostname": hostname,
            "type": dev_type,
        })

    return devices


# === DATABASE ================================================================

def init_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    # One row per app per minute. minute = epoch seconds // 60;
    # measured = 1 for real byte counts, 0 for estimates.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS traffic_minute (
            minute       INTEGER,
            process_name TEXT,
            measured     INTEGER,
            bytes_sent   INTEGER,
            bytes_recv   INTEGER,
            PRIMARY KEY (minute, process_name, measured)
        ) WITHOUT ROWID
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp  REAL,
            alert_type TEXT,
            message    TEXT,
            severity   TEXT
        )
    """)
    # One row per app per remote address per hour. hour = epoch seconds // 3600.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS destination_hour (
            hour         INTEGER,
            process_name TEXT,
            remote_ip    TEXT,
            measured     INTEGER,
            host         TEXT,
            bytes_sent   INTEGER,
            bytes_recv   INTEGER,
            PRIMARY KEY (hour, process_name, remote_ip, measured)
        ) WITHOUT ROWID
    """)
    # Every app ever seen on the network, so a restart does not make them all
    # "new" again.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS known_apps (
            process_name TEXT PRIMARY KEY,
            first_seen   REAL
        ) WITHOUT ROWID
    """)
    conn.commit()
    _migrate_traffic_log(conn)
    with conn:
        # First start with this table: apps in the traffic history are known
        conn.execute(
            "INSERT INTO known_apps SELECT process_name, MIN(minute) * 60.0 FROM traffic_minute "
            "WHERE NOT EXISTS (SELECT 1 FROM known_apps) GROUP BY process_name")
    _purge_old_traffic(conn)
    return conn


def _purge_old_traffic(conn: sqlite3.Connection) -> None:
    cutoff = int(time.time() // 60) - TRAFFIC_RETENTION_DAYS * 1440
    with conn:
        conn.execute("DELETE FROM traffic_minute WHERE minute < ?", (cutoff,))
        conn.execute("DELETE FROM destination_hour WHERE hour < ?", (cutoff // 60,))


def _migrate_traffic_log(conn: sqlite3.Connection) -> None:
    """
    Versions up to 1.3.0 wrote one row per app per second and never deleted
    any. Fold those rows into per-minute totals and give the space back.
    """
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='traffic_log'"
    ).fetchone():
        return
    before = DB_PATH.stat().st_size
    print("[DB] Compacting old traffic history (one time only)...")
    with conn:      # all or nothing: an interrupted run starts over next time
        conn.execute("""
            INSERT OR REPLACE INTO traffic_minute
            SELECT CAST(timestamp / 60 AS INTEGER), process_name, 0,
                   CAST(SUM(bytes_sent) AS INTEGER), CAST(SUM(bytes_recv) AS INTEGER)
            FROM traffic_log GROUP BY 1, 2
        """)
        conn.execute("DROP TABLE traffic_log")
    _purge_old_traffic(conn)
    try:
        conn.execute("VACUUM")
    except sqlite3.Error as exc:
        print(f"[DB] Could not shrink the file: {exc}")
    print(f"[DB] Traffic history: {before / 1048576:.0f} MB -> "
          f"{DB_PATH.stat().st_size / 1048576:.0f} MB")


# === NETWORK MONITOR =========================================================

class NetworkMonitor:
    def __init__(self):
        self.db = init_db()
        self.known_apps: set[str] = {
            name for name, in self.db.execute("SELECT process_name FROM known_apps")}
        self.alerts: list[dict] = []
        # Traffic per app: [minute, bytes] for the last hour (bandwidth alert)…
        self._hour_usage: dict[str, deque] = defaultdict(deque)
        self._bw_alerted_at: dict[str, float] = {}
        # …and totals not yet written: (minute, app, measured) → [sent, recv]
        self._unsaved_traffic: dict[tuple, list] = defaultdict(lambda: [0.0, 0.0])
        # (hour, app, remote IP, measured) → [sent, recv]
        self._unsaved_destinations: dict[tuple, list] = defaultdict(lambda: [0.0, 0.0])
        self._last_flush = self._last_purge = time.time()
        # Measured bytes of every open connection since it was first seen:
        # (pid, local port, remote IP, remote port) → (sent, received).
        # None while traffic isn't measured.
        self._connection_totals: "dict[tuple, tuple] | None" = None
        # Real per-app byte counts; None or not running → estimates
        self._meter: "TrafficMeter | None" = None
        self.ws_clients: set = set()
        self.running = True

        # ── Settings (loaded first — other init may depend on them) ───
        self._settings: dict = _load_settings()
        self._apply_settings()

        # System-level I/O snapshot for bandwidth delta
        self._prev_io = psutil.net_io_counters()
        self._prev_time = time.time()

        # ── Network topology (refreshed every ARP_SCAN_INTERVAL seconds) ──
        # Gateway lookup (route print) and the ARP scan run in a background
        # thread so the first poll is not delayed; the payload carries
        # empty values until the first scan finishes.
        self._last_arp_scan: float = 0.0   # epoch of last scan start
        self._local_ip: str = get_local_ip()   # UDP socket trick, no I/O wait
        self._gateway: str = ""
        self._lan_devices: list[dict] = []
        self._topology_running = False
        self._topology_lock = threading.Lock()

        # Kick off the first topology scan immediately (background)
        self._start_topology_refresh()

        # Country database (searched on this PC; see geoip.py), and a per-IP
        # cache: ip_str → (lat, lon, country_code)
        self._geo = geoip.CountryDB(_DATA_DIR / "geo")
        self._geo_cache: dict[str, tuple] = {}
        threading.Thread(target=self._geo.update, daemon=True, name="geo").start()

        # ── FlowState-SOAR ────────────────────────────────────────────
        self.soar = SoarService(
            data_dir=_DATA_DIR,
            settings=lambda: self._settings,
            known_apps=self.known_apps,
            add_alert=lambda alert: self.alerts.append(alert),
        )

        # ── FlowState-NET ─────────────────────────────────────────────
        self.net = NetService(
            gateway=lambda: self._gateway,
            ping_target=lambda: self._settings["net"]["ping_target"],
            host_name=resolve_host,
            is_admin=is_admin(),
            data_dir=_DATA_DIR,
            allow_public=lambda: self._settings["net"]["allow_public_targets"],
            process_name=self._proc_name,
            traffic_totals=lambda: self._connection_totals,
        )

    # ── Internal helpers ──────────────────────────────────────────────

    def _start_topology_refresh(self) -> None:
        """Start a background topology scan unless one is already running."""
        with self._topology_lock:
            if self._topology_running:
                return
            self._topology_running = True
            self._last_arp_scan = time.time()
        threading.Thread(target=self._refresh_topology, daemon=True,
                         name="topology").start()

    def _refresh_topology(self) -> None:
        """Re-detect gateway, local IP, and ARP table (background thread)."""
        try:
            local_ip = get_local_ip()
            gateway = get_gateway()
            devices = scan_arp(gateway, local_ip)
            # Plain attribute rebinds: poll() always sees a complete value.
            self._local_ip = local_ip
            self._gateway = gateway
            self._lan_devices = devices
            gw = gateway or "(unknown)"
            print(f"[NET] Gateway={gw}  LocalIP={local_ip}  LAN devices={len(devices)}")
        except Exception as exc:
            print(f"[NET] Topology refresh failed: {exc}")
        finally:
            with self._topology_lock:
                self._topology_running = False

    def _proc_name(self, pid) -> str:
        """Return process name for pid, or 'unknown' on access errors."""
        if not pid:
            return "unknown"
        try:
            return psutil.Process(pid).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return "unknown"

    # ── Traffic accounting ────────────────────────────────────────────

    def start_meter(self) -> None:
        """Try to measure real per-app traffic (needs administrator rights)."""
        meter = TrafficMeter(self._proc_name)
        if meter.start():
            self._meter = meter

    def stop_meter(self) -> None:
        if self._meter:
            self._meter.stop()

    def _read_meter(self) -> "list | None":
        """Traffic measured since the last poll, or None if not measuring."""
        if self._meter and self._meter.running:
            return self._meter.read()
        return None

    def _count_traffic(self, now: float, name: str, sent: float, recv: float,
                       measured: bool) -> None:
        minute = int(now // 60)
        total = self._unsaved_traffic[(minute, name, int(measured))]
        total[0] += sent
        total[1] += recv
        hour = self._hour_usage[name]
        if hour and hour[-1][0] == minute:
            hour[-1][1] += sent + recv
        else:
            hour.append([minute, sent + recv])

    def _count_destination(self, now: float, name: str, ip: str,
                           sent: float, recv: float, measured: bool) -> None:
        ip = ip.removeprefix("::ffff:")
        if not _is_single_remote(ip):
            return
        resolve_host(ip)        # starts a background lookup; used when saving
        total = self._unsaved_destinations[(int(now // 3600), name, ip, int(measured))]
        total[0] += sent
        total[1] += recv

    def _bytes_last_hour(self, name: str, now: float) -> float:
        hour = self._hour_usage[name]
        while hour and hour[0][0] <= int(now // 60) - 60:
            hour.popleft()
        return sum(b for _, b in hour)

    def _save_traffic(self, now: float) -> None:
        """Write pending totals; drop expired history once an hour."""
        rows = [(*key, round(s), round(r)) for key, (s, r) in self._unsaved_traffic.items()]
        destinations = []
        for key, (s, r) in self._unsaved_destinations.items():
            host = _dns_cache.get(key[2], "")
            destinations.append((*key, "" if host == key[2] else host, round(s), round(r)))
        with self.db:
            self.db.executemany(
                "INSERT INTO traffic_minute VALUES (?,?,?,?,?) "
                "ON CONFLICT (minute, process_name, measured) DO UPDATE SET "
                "bytes_sent = bytes_sent + excluded.bytes_sent, "
                "bytes_recv = bytes_recv + excluded.bytes_recv", rows)
            self.db.executemany(
                "INSERT INTO destination_hour VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT (hour, process_name, remote_ip, measured) DO UPDATE SET "
                "host = MAX(host, excluded.host), "
                "bytes_sent = bytes_sent + excluded.bytes_sent, "
                "bytes_recv = bytes_recv + excluded.bytes_recv", destinations)
        self._unsaved_traffic.clear()
        self._unsaved_destinations.clear()
        self._last_flush = now
        if now - self._last_purge >= 3600:
            _purge_old_traffic(self.db)
            self._last_purge = now

    def get_history(self, cmd: dict) -> dict:
        """Answer the History tab. Runs in a worker thread."""
        reply = {"type": "history_result", "request": cmd.get("request")}
        try:
            app = cmd.get("app")
            return {**reply, **history.query(
                DB_PATH, float(cmd["start"]), float(cmd["end"]), int(cmd["bucket_minutes"]),
                str(app) if app else None, self._country_of)}
        except Exception as exc:
            return {**reply, "error": f"Could not read history: {exc}"}

    def close(self) -> None:
        self.running = False
        self.stop_meter()
        self.soar.save_incidents()
        self._save_traffic(time.time())
        self.db.close()

    # ── Geolocation helpers ───────────────────────────────────────────

    def _country_of(self, ip: str) -> str:
        """Country code, "LAN" for local addresses, or "??"."""
        ip = ip.removeprefix("::ffff:")
        try:
            addr = ipaddress.ip_address(ip)
            if addr.is_private or addr.is_link_local:
                return "LAN"
        except ValueError:
            return "??"
        return self._geo.lookup(ip) or "??"

    def _locate(self, hostname: str, ip: str) -> tuple:
        """Return (lat, lon, country_code); lat and lon are None if unknown."""
        country = self._country_of(ip)
        if country == "LAN":
            return (None, None, country)
        region = geoip.cloud_region(hostname or "")
        if region:
            return region
        lat, lon = geoip.COUNTRY_POINTS.get(country, (None, None))
        return (lat, lon, country)

    # ── Main poll ─────────────────────────────────────────────────────

    def poll(self) -> dict:
        now = time.time()
        new_alerts: list[dict] = []
        new_apps_this_poll: set[str] = set()   # for correlator Rule 5

        # Refresh gateway/ARP every ARP_SCAN_INTERVAL seconds (background)
        if now - self._last_arp_scan >= ARP_SCAN_INTERVAL:
            self._start_topology_refresh()

        # Fill in LAN device hostnames as background reverse lookups finish
        # (scan_arp shows the IP until then).
        for dev in self._lan_devices:
            if dev["hostname"] == dev["ip"]:
                host = _dns_cache.get(dev["ip"])
                if host and host != dev["ip"]:
                    dev["hostname"] = host
                    dev["type"] = _classify_device(
                        dev["ip"], host, self._gateway, self._local_ip)

        # ── System-level bandwidth delta ──────────────────────────────
        curr_io = psutil.net_io_counters()
        total_sent = max(0, curr_io.bytes_sent - self._prev_io.bytes_sent)
        total_recv = max(0, curr_io.bytes_recv - self._prev_io.bytes_recv)
        interval = max(now - self._prev_time, 0.001)
        self._prev_io = curr_io
        self._prev_time = now

        # ── Active connections ────────────────────────────────────────
        proc_conns: dict[str, list] = defaultdict(list)
        proc_pid: dict[str, int] = {}
        all_connections: list[dict] = []

        try:
            raw = psutil.net_connections(kind="inet")
        except (psutil.AccessDenied, PermissionError):
            print(
                "[ERROR] Access denied reading connections. "
                "Run this script as Administrator."
            )
            raw = []

        # A connection whose local port is one we listen on was opened by the
        # remote side. Used to tell inbound scans from our own outbound traffic.
        listening_ports = {
            c.laddr.port for c in raw if c.status == psutil.CONN_LISTEN and c.laddr
        }
        blocked_apps = self.soar.blocked_apps()

        for conn in raw:
            if not conn.raddr:
                continue
            name = self._proc_name(conn.pid)
            proc_conns[name].append(conn)
            if conn.pid:
                proc_pid[name] = conn.pid

            rip = conn.raddr.ip
            rport = conn.raddr.port
            host = resolve_host(rip)
            proto = (
                "HTTPS" if rport == 443
                else "HTTP" if rport == 80
                else f"TCP:{rport}"
            )
            all_connections.append({
                "app": name,
                "pid": conn.pid or 0,
                "local_addr": conn.laddr.ip if conn.laddr else "",
                "local_port": conn.laddr.port if conn.laddr else 0,
                "remote": rip,
                "host": host,
                "port": rport,
                "protocol": proto,
                "status": conn.status,
                "inbound": bool(conn.laddr) and conn.laddr.port in listening_ports,
            })

        # ── Annotate connections with geolocation hints ───────────────
        for conn in all_connections:
            ip = conn.get("remote", "")
            if ip and ip not in ("N/A", ""):
                geo = self._geo_cache.get(ip)
                if geo is None:
                    # Cache only once the name and the country database are in
                    final = self._geo.ready and dns_resolved(ip)
                    geo = self._locate(conn.get("host", ""), ip)
                    if final:
                        self._geo_cache[ip] = geo
                lat, lon, cc = geo
                if lat is not None:
                    conn["lat"] = lat
                    conn["lon"] = lon
                conn["country_code"] = cc

        # ── Bytes per app and per connection since the last poll ──────
        app_bytes: dict[str, list] = defaultdict(lambda: [0.0, 0.0])
        flows = self._read_meter()
        measured = flows is not None
        if measured:
            flow_bytes: dict[tuple, list] = defaultdict(lambda: [0, 0])
            by_protocol = dict.fromkeys(("TCP", "UDP", "DNS"), 0)
            for f in flows:
                by_protocol["DNS" if f.remote_port == 53 else f.protocol.upper()] += f.sent + f.recv
                app_bytes[f.name][0] += f.sent
                app_bytes[f.name][1] += f.recv
                if f.protocol == "tcp":         # only TCP has listed connections
                    total = flow_bytes[f.pid, f.local_port, f.remote_ip, f.remote_port]
                    total[0] += f.sent
                    total[1] += f.recv
                self._count_destination(now, f.name, f.remote_ip, f.sent, f.recv, True)
                proc_pid.setdefault(f.name, f.pid)
            before, totals = self._connection_totals or {}, {}
            for conn in all_connections:
                key = (conn["pid"], conn["local_port"],
                       conn["remote"].removeprefix("::ffff:"), conn["port"])
                sent, recv = flow_bytes.get(key, (0, 0))
                conn["sent"], conn["recv"] = sent / interval, recv / interval
                old = before.get(key, (0, 0))
                totals[key] = (old[0] + sent, old[1] + recv)
            self._connection_totals = totals        # closed connections drop out
            self.net.record_protocol_bytes(by_protocol)
        else:
            self._connection_totals = None
            self.net.record_protocol_bytes(None)
            # Estimate: an equal share of the total for every connection that
            # leaves this PC
            outside = [c for c in all_connections if not _is_loopback(c["remote"])]
            sent, recv = total_sent / (len(outside) or 1), total_recv / (len(outside) or 1)
            for conn in all_connections:
                conn["sent"] = conn["recv"] = 0.0
            for conn in outside:
                conn["sent"], conn["recv"] = sent / interval, recv / interval
                total = app_bytes[conn["app"]]
                total[0] += sent
                total[1] += recv
                if sent or recv:
                    self._count_destination(now, conn["app"], conn["remote"], sent, recv, False)

        apps_list: list[dict] = []
        # An app can have traffic but no open connection: UDP, or a short transfer
        for name in proc_conns.keys() | app_bytes.keys():
            conns = proc_conns.get(name, [])
            proc_sent, proc_recv = app_bytes.get(name, (0, 0))
            if proc_sent > 0 or proc_recv > 0:
                self._count_traffic(now, name, proc_sent, proc_recv, measured)

            if name not in self.known_apps and name != "unknown":
                self.known_apps.add(name)
                self.db.execute("INSERT OR IGNORE INTO known_apps VALUES (?,?)", (name, now))
                new_apps_this_poll.add(name)
                new_alerts.append({
                    "time": datetime.now().strftime("%H:%M:%S"),
                    "type": "new_app",
                    "message": f"{name} is active on the network"
                               + (f" ({len(conns)} conns)" if conns else ""),
                    "severity": "info",
                })

            apps_list.append({
                "name": name,
                "pid": proc_pid.get(name, 0),
                "sent": proc_sent / interval,
                "recv": proc_recv / interval,
                "connections": len(conns),
                "blocked": name in blocked_apps,
            })

        # ── Threat intel checks ──────────────────────────────────────────
        threat_hits, threat_alerts = self.soar.check_threats(all_connections)
        new_alerts += threat_alerts

        # ── Hourly bandwidth alerts ───────────────────────────────────
        # A rolling 60-minute total, and at most one alert per app per hour.
        for name in list(self._hour_usage):
            used = self._bytes_last_hour(name, now)
            if not self._hour_usage[name]:
                del self._hour_usage[name]
            elif used > self._bw_threshold and now - self._bw_alerted_at.get(name, 0) >= 3600:
                self._bw_alerted_at[name] = now
                new_alerts.append({
                    "time": datetime.now().strftime("%H:%M:%S"),
                    "type": "bandwidth",
                    "message": (
                        f"{name} used {'' if measured else 'an estimated '}{fmt(used)} "
                        f"in the last hour (limit {fmt(self._bw_threshold)})"
                    ),
                    "severity": "warning",
                })

        if now - self._last_flush >= TRAFFIC_FLUSH_INTERVAL:
            self._save_traffic(now)
            self.soar.save_incidents()

        for a in new_alerts:
            self.alerts.append(a)
            self.db.execute(
                "INSERT INTO alerts (timestamp, alert_type, message, severity) "
                "VALUES (?,?,?,?)",
                (now, a["type"], a["message"], a["severity"]),
            )
        if new_alerts:
            self.db.commit()

        self.soar.attach_lookups(all_connections)
        self.soar.auto_lookup(threat_hits)

        # FlowState-NET's own port scan isn't suspicious: keep it from the rules
        # below, and at the end of the list, so it can't push others out.
        own_scan = [c for c in all_connections
                    if c["pid"] == os.getpid() and c["remote"] in self.net.scanning]
        if own_scan:
            all_connections = [c for c in all_connections
                               if c["pid"] != os.getpid() or c["remote"] not in self.net.scanning]

        # ── Correlation rules and playbooks ───────────────────────────
        incidents = self.soar.correlate(
            connections=all_connections,
            apps=apps_list,
            threats=threat_hits,
            new_app_names=new_apps_this_poll,
            timestamp=now,
        )

        apps_list.sort(key=lambda x: x["recv"] + x["sent"], reverse=True)

        return {
            "timestamp":    now,
            "total_sent":   total_sent,
            "total_recv":   total_recv,
            "interval":     interval,
            "bandwidth_measured": measured,
            "apps":         apps_list[:self._max_apps],
            "connections":  (all_connections + own_scan)[:self._max_conns],
            "alerts":       self.alerts[-20:],
            # ── Network map fields ────────────────────────────────────
            "gateway":      self._gateway,
            "local_ip":     self._local_ip,
            "lan_devices":  self._lan_devices,
            # ── SOAR: threats, incidents, response log, playbooks ─────
            **self.soar.frame_fields(threat_hits, incidents, blocked_apps),
        }

    # ── Settings management ───────────────────────────────────────────

    def _apply_settings(self) -> None:
        """Push current settings into runtime variables."""
        alerts_cfg  = self._settings.get("alerts", {})
        display_cfg = self._settings.get("display", {})
        self._poll_interval = float(alerts_cfg.get("poll_interval_seconds", 1))
        self._bw_threshold  = int(alerts_cfg.get("bandwidth_threshold_mb", 100)) * 1024 * 1024
        self._max_conns     = int(display_cfg.get("max_connections_shown", 100))
        self._max_apps      = int(display_cfg.get("max_apps_shown", 30))

    def get_settings_response(self) -> dict:
        """Return masked settings as a WS message."""
        return {
            "type":     "settings_response",
            "settings": _mask_settings(self._settings),
        }

    def update_settings(self, incoming: dict) -> dict:
        """
        Merge *incoming* into current settings, preserving any key whose
        value is the empty string or whose masked value matches what the
        dashboard sent back (i.e. the user didn't change it).

        Every value is validated before anything is written to disk.

        Returns a WS action_result dict.
        """
        import copy
        updated = copy.deepcopy(self._settings)
        old_urlhaus_key = updated["threat_intel"]["urlhaus_auth_key"]

        # Merge top-level sections
        for section, vals in incoming.items():
            if section not in updated or not isinstance(vals, dict):
                continue
            for k, v in vals.items():
                if section == "threat_intel" and k in _SECRET_KEYS:
                    # Sentinel: if value is masked (contains ****) or empty, skip
                    if not v or "****" in str(v):
                        continue
                try:
                    updated[section][k] = _validate_setting(section, k, v)
                except ValueError as e:
                    return {"type": "action_result", "action": "save_settings",
                            "success": False, "error": f"Not saved: {e}."}

        try:
            _write_settings(updated)
            self._settings = updated
            self._apply_settings()
            self.soar.settings_changed(
                new_urlhaus_key=updated["threat_intel"]["urlhaus_auth_key"] != old_urlhaus_key)
            print("[SETTINGS] Applied and saved.")
            return {"type": "action_result", "action": "save_settings",
                    "success": True, "details": "Settings saved successfully."}
        except Exception as e:
            return {"type": "action_result", "action": "save_settings",
                    "success": False, "error": str(e)}


# === WEBSOCKET SERVER ========================================================

async def ws_handler(monitor: NetworkMonitor, websocket):
    # ── Authentication ─────────────────────────────────────────────────────────
    # The first message must be {"action": "auth", "token": "<token>"}.
    # Any other first message, wrong token, or timeout closes with 4401.
    try:
        raw_first = await asyncio.wait_for(websocket.recv(), timeout=10.0)
        first_msg = json.loads(raw_first)
        token_ok = hmac.compare_digest(
            str(first_msg.get("token", "")).encode("utf-8"),
            _WS_TOKEN.encode("utf-8"),
        )
        if first_msg.get("action") != "auth" or not token_ok:
            try:
                await websocket.close(4401, "Unauthorized")
            except Exception:
                pass
            return
    except (asyncio.TimeoutError, json.JSONDecodeError):
        try:
            await websocket.close(4401, "Unauthorized")
        except Exception:
            pass
        return
    except Exception:
        # Connection already closed before we could read
        return

    # Confirm auth before any broadcast frame, so the dashboard only shows
    # "connected" once the token has actually been accepted.
    try:
        await websocket.send(json.dumps({"type": "auth_ok"}))
    except Exception:
        return

    net = monitor.net.session(websocket.send)
    monitor.ws_clients.add(websocket)
    print(f"[WS] Dashboard connected  ({len(monitor.ws_clients)} client(s))")
    try:
        async for message in websocket:
            try:
                cmd = json.loads(message)
                action = cmd.get("action", "")

                # ── FlowState-NET ───────────────────────────────────────
                if action.startswith("net_"):
                    await net.handle(cmd)

                # ── History tab ─────────────────────────────────────────
                elif action == "get_history":
                    result = await asyncio.to_thread(monitor.get_history, cmd)
                    await websocket.send(json.dumps(result))

                # ── Settings ────────────────────────────────────────────
                elif action == "get_settings":
                    await websocket.send(json.dumps(monitor.get_settings_response()))

                elif action == "save_settings":
                    if not cmd.get("confirm"):
                        await websocket.send(json.dumps({
                            "type": "action_result", "action": "save_settings",
                            "success": False, "error": "requires_confirm",
                        }))
                    else:
                        result = await asyncio.to_thread(
                            monitor.update_settings, cmd.get("settings", {})
                        )
                        await websocket.send(json.dumps(result))
                        # Broadcast updated masked settings to all clients
                        # (not after a rejected save: that would wipe the draft)
                        if result["success"]:
                            await asyncio.gather(
                                *[c.send(json.dumps(monitor.get_settings_response()))
                                  for c in monitor.ws_clients],
                                return_exceptions=True,
                            )

                # ── SOAR ────────────────────────────────────────────────
                else:
                    await soar_messages.handle(monitor.soar, websocket, cmd)

            except json.JSONDecodeError:
                pass
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        net.close()
        monitor.ws_clients.discard(websocket)
        print(f"[WS] Dashboard disconnected ({len(monitor.ws_clients)} client(s))")


async def broadcast(monitor: NetworkMonitor):
    while monitor.running:
        data = monitor.poll()
        if monitor.ws_clients:
            payload = json.dumps(data)
            await asyncio.gather(
                *[c.send(payload) for c in monitor.ws_clients],
                return_exceptions=True,
            )
        await asyncio.sleep(monitor._poll_interval)


# === TERMINAL DASHBOARD (fallback) ==========================================

def fmt(b: float) -> str:
    if b < 1024:          return f"{b:.0f} B"
    if b < 1_048_576:     return f"{b/1024:.1f} KB"
    if b < 1_073_741_824: return f"{b/1_048_576:.1f} MB"
    return f"{b/1_073_741_824:.2f} GB"


def print_terminal_dashboard(data: dict):
    os.system("cls")
    print("=" * 70)
    print("  ⚡ FLOWSTATE — Local Network Monitor  [Windows]")
    print("=" * 70)
    secs = data["interval"]
    print(f"  Total ↓ {fmt(data['total_recv'] / secs)}/s  |  ↑ {fmt(data['total_sent'] / secs)}/s")
    print(f"  Gateway: {data['gateway'] or '(unknown)'}  |  Local IP: {data['local_ip'] or '(unknown)'}")
    threat_cnt = data.get("threat_count", 0)
    threat_tag = f"  ⚠  THREATS: {threat_cnt}" if threat_cnt else ""
    print(f"  LAN devices: {len(data['lan_devices'])}  |  Connections: {len(data['connections'])}{threat_tag}")
    print("-" * 70)
    print(f"  {'APP':<25} {'↓ RECV':>12} {'↑ SENT':>12} {'CONNS':>6}")
    print("-" * 70)
    for app in data["apps"][:15]:
        tag = " [BLOCKED]" if app["blocked"] else ""
        print(
            f"  {app['name']:<25} {fmt(app['recv']):>12} "
            f"{fmt(app['sent']):>12} {app['connections']:>6}{tag}"
        )
    print("-" * 70)
    if data["alerts"]:
        print("  RECENT ALERTS:")
        icons = {"info": "[i]", "warning": "[!]", "danger": "[X]"}
        for a in data["alerts"][-5:]:
            print(f"    {icons.get(a['severity'], '')} {a['time']} — {a['message']}")
    print("\n  Press Ctrl+C to stop  |  Open http://localhost:5173 for the dashboard")


async def terminal_loop(monitor: NetworkMonitor):
    while monitor.running:
        data = monitor.poll()
        print_terminal_dashboard(data)
        await asyncio.sleep(monitor._poll_interval)


# === PARENT WATCHDOG =========================================================

_before_exit: list = []           # clean-up to run before a watchdog exit


def _exit_with(pid: int) -> None:
    """Block until process *pid* is gone, then end this process."""
    try:
        psutil.Process(pid).wait()
    except psutil.NoSuchProcess:
        pass                      # already gone
    except psutil.Error as exc:
        print(f"[WATCHDOG] Cannot watch PID {pid}: {exc}")
        return
    for clean_up in _before_exit:
        try:
            clean_up()
        except Exception as exc:
            print(f"[WATCHDOG] {exc}")
    os._exit(0)                   # from a thread, sys.exit() would not stop us


def _start_parent_watchdog() -> None:
    """
    Stop the backend when the app that started it goes away.

    The PyInstaller one-file exe is two processes: a launcher and this one.
    Closing the window kills only the launcher, which used to leave this
    process running and holding the WebSocket port.
    """
    pids = set()
    if _cli_args.parent_pid:
        pids.add(_cli_args.parent_pid)
    if getattr(sys, "frozen", False):
        pids.add(os.getppid())
    for pid in pids:
        threading.Thread(target=_exit_with, args=(pid,), daemon=True,
                         name=f"watchdog-{pid}").start()


# === ENTRY POINT =============================================================

def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError as exc:
            return exc.errno == errno.EADDRINUSE
    return False


async def main():
    # Before anything else: a second copy must not touch the first one's data
    if websockets and _port_in_use(WS_PORT):
        print(f"[FLOWSTATE] Cannot start: port {WS_PORT} is already in use.")
        print("[FLOWSTATE] FlowState is probably already running. Close it, then try again.")
        sys.exit(1)

    monitor = NetworkMonitor()

    def handle_exit(sig, frame):
        print("\n[FLOWSTATE] Shutting down…")
        monitor.close()
        sys.exit(0)

    # A trace session is not tied to our process, so always end it ourselves
    _before_exit.append(monitor.stop_meter)
    _before_exit.append(monitor.soar.save_incidents)

    signal.signal(signal.SIGINT, handle_exit)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, handle_exit)

    print("=" * 55)
    print("  ⚡ FLOWSTATE — Local Network Monitor  [Windows]")
    print("=" * 55)
    print(f"  Database : {DB_PATH}")

    if not is_admin():
        print()
        print("  ⚠  WARNING: Not running as Administrator.")
        print("     psutil.net_connections() can only see connections")
        print("     owned by the current user without elevation.")
        print("     Re-run from an Administrator PowerShell for full")
        print("     system-wide visibility.")
        print()
    else:
        print("  ✓  Running as Administrator — full visibility enabled")

    if websockets:
        print(f"  WebSocket: ws://{WS_HOST}:{WS_PORT}")
        print(f"  Dashboard: http://localhost:5173")
        print("=" * 55)
        async with websockets.serve(
            lambda ws: ws_handler(monitor, ws),
            WS_HOST, WS_PORT,
            origins=_ALLOWED_ORIGINS,
        ):
            # Only once the port is ours: a second copy must not take over
            # the trace session of the one already running.
            monitor.start_meter()
            await asyncio.gather(
                broadcast(monitor),
            )
    else:
        print("  Mode: Terminal only (pip install websockets for dashboard)")
        print("=" * 55)
        monitor.start_meter()
        await asyncio.gather(
            terminal_loop(monitor),
        )


if __name__ == "__main__":
    _start_parent_watchdog()
    asyncio.run(main())
