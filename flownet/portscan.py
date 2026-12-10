"""
TCP port scanner: opens an ordinary connection to each port and closes it
again. Sends no data.

The limits live here, in the backend: only private addresses and the local
subnet, unless the user has switched on other targets, and then only one
address at a time.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
from concurrent.futures import Executor
from typing import Awaitable, Callable, NamedTuple

from . import icmp

AT_ONCE = 64                # connections being tried at the same moment
PER_SECOND = 200            # new connections per second, at most
MAX_HOSTS = 256
MAX_PROBES = 70_000         # addresses × ports
LOCAL_TIMEOUT = 1.0         # seconds to wait for a port
PUBLIC_TIMEOUT = 2.0

PRIVATE = [ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]

# Ports that home and office devices commonly use
COMMON_PORTS = (21, 22, 23, 25, 53, 80, 81, 110, 135, 139, 143, 443, 445, 515, 548, 554, 631, 1080, 1883,
                3000, 3306, 3389, 5000, 5001, 5357, 5432, 5900, 6379, 8000, 8008, 8009, 8080, 8081, 8443,
                8883, 9000, 9100, 32400, 49152)

# Names Windows' own list lacks or words oddly
_SERVICES = {81: "http (other)", 1883: "mqtt", 3000: "web app", 3306: "mysql", 5000: "upnp / web app", 5001: "web app (tls)",
             5357: "windows devices", 5432: "postgresql", 5900: "vnc", 6379: "redis", 8000: "web app", 8008: "http (cast)",
             8009: "cast", 8080: "http-alt", 8081: "http-alt", 8443: "https-alt", 8883: "mqtt (tls)", 9000: "web app",
             9100: "printer", 32400: "plex"}


class Plan(NamedTuple):
    target: str                 # address or range, after name lookup
    hosts: "list[str]"
    ports: "list[int]"
    public: bool                # outside the local network

    @property
    def timeout(self) -> float:
        return PUBLIC_TIMEOUT if self.public else LOCAL_TIMEOUT

    @property
    def probes(self) -> int:
        return len(self.hosts) * len(self.ports)

    @property
    def seconds(self) -> int:
        """Longest it should take: closed ports mostly run into the timeout."""
        return round(max(self.probes / PER_SECOND, self.probes / AT_ONCE * self.timeout)) + 1


def service_name(port: int, protocol: str = "tcp") -> "str | None":
    """What usually uses this port. Not proof of what is really there."""
    if protocol == "tcp" and port in _SERVICES:
        return _SERVICES[port]
    try:
        return socket.getservbyport(port, protocol)
    except OSError:
        return None


def parse_ports(text: str) -> "list[int]":
    """"common", or ports and ranges: "22, 80, 8000-8100"."""
    text = text.strip().lower()
    if text == "common":
        return list(COMMON_PORTS)
    ports: "set[int]" = set()
    for part in filter(None, re.split(r"[,\s]+", re.sub(r"\s*-\s*", "-", text))):
        match = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", part)
        first, last = (int(match[1]), int(match[2] or match[1])) if match else (0, 0)
        if not 1 <= first <= last <= 65535:
            raise ValueError(f"'{part[:20]}' is not a port or range from 1 to 65535")
        ports.update(range(first, last + 1))
    if not ports:
        raise ValueError("Enter the ports to scan, for example 22, 80, 1-1024, or common")
    return sorted(ports)


def make_plan(target: str, ports: str, local: "ipaddress.IPv4Network | None", allow_public: bool) -> Plan:
    """
    Work out what a scan would do, and check that it is allowed. May wait for
    DNS. Raises ValueError with the reason if it isn't.
    """
    target, numbers = target.strip(), parse_ports(ports)
    if "/" in target:
        try:
            network = ipaddress.IPv4Network(target, strict=False)
        except ValueError:
            raise ValueError(f"'{target[:40]}' is not an IPv4 range like 192.168.1.0/24") from None
        if network.num_addresses > MAX_HOSTS:
            raise ValueError(f"A range can have at most {MAX_HOSTS} addresses (a /24)")
        label = str(network)
    else:
        # The address is checked, not the name: a name can point anywhere
        network = ipaddress.IPv4Network(icmp.resolve(target))
        label = str(network.network_address)

    public = not any(network.subnet_of(n) for n in [*PRIVATE, *([local] if local else [])])
    if public:
        if network.is_loopback:
            raise ValueError("That address is this PC itself. Use its network address instead.")
        if not allow_public:
            raise ValueError(f"{label} is outside your local network. Scanning it is switched off in Settings.")
        if network.num_addresses > 1:
            raise ValueError("Outside your local network, only one address at a time can be scanned")
    plan = Plan(label, [str(ip) for ip in network.hosts()], numbers, public)
    if plan.probes > MAX_PROBES:
        raise ValueError(f"{len(plan.hosts)} addresses × {len(numbers):,} ports is too much for one scan")
    return plan


def probe(ip: str, port: int, timeout: float) -> "float | None":
    """Milliseconds until the port accepted a connection; None if it didn't."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        start = time.perf_counter()
        try:
            s.connect((ip, port))
        except OSError:
            return None
        return round((time.perf_counter() - start) * 1000, 1)


async def run(plan: Plan, pool: Executor, report: "Callable[[int, list[dict]], Awaitable]") -> None:
    """
    Carry out a plan. report(done, open ports so far) is awaited regularly.
    Cancelling stops new connections at once.
    """
    loop, started = asyncio.get_running_loop(), time.monotonic()
    waiting: "dict[asyncio.Future, tuple[str, int]]" = {}
    found: "list[dict]" = []
    done = 0

    async def collect() -> None:
        nonlocal done
        finished, _ = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
        for future in finished:
            ip, port = waiting.pop(future)
            done += 1
            ms = future.result()
            if ms is not None:
                found.append({"ip": ip, "port": port, "service": service_name(port), "ms": ms})
        await report(done, found)

    try:
        # Port by port across all addresses, so that no single device gets
        # everything at once
        probes = ((ip, port) for port in plan.ports for ip in plan.hosts)
        for i, (ip, port) in enumerate(probes):
            while len(waiting) >= AT_ONCE:
                await collect()
            await asyncio.sleep(max(0.0, started + i / PER_SECOND - time.monotonic()))
            waiting[loop.run_in_executor(pool, probe, ip, port, plan.timeout)] = (ip, port)
        while waiting:
            await collect()
    finally:
        for future in waiting:
            future.cancel()
