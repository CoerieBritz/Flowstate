"""
Answers "net_*" WebSocket messages.

One NetService is shared by all clients; each client has a NetSession with its
own jobs. Anything that waits for the network runs in a worker thread, so the
event loop (and with it the rest of FlowState) is never held up.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Awaitable, Callable

import psutil

from . import capture, connections, counters, discovery, icmp, packets, portscan
from .discovery import Discovery
from .interfaces import active_interface

STATUS_INTERVAL = 1.0       # seconds between status strip updates
TRAFFIC_INTERVAL = 1.0      # seconds between throughput samples
PROTOCOL_WINDOW = 60.0      # the traffic breakdown covers this many seconds
STATUS_WINDOW = 60          # pings that count towards loss and jitter
RESOLVE_EVERY = 60.0        # look a host name up again after this long
RUN_WINDOW = 120            # the same for a ping run: what the graph shows
MIN_PING_INTERVAL = 0.5
MAX_HOPS = 30
SILENT_HOPS = 6             # give up after this many hops without an answer
NAME_WAIT = 4.0             # seconds to wait for names after a trace or search
CAPTURE_INTERVAL = 0.5      # seconds between updates of a running capture
CAPTURE_ROWS = 200          # newest packets described in one update
ASK_AT_ONCE = 64            # addresses asked at the same time during a search

_MAC = re.compile(r"([0-9a-f]{2}:){5}[0-9a-f]{2}")


class NetService:
    def __init__(
        self,
        gateway: Callable[[], str],
        ping_target: Callable[[], str],
        host_name: Callable[[str], str],
        is_admin: bool,
        data_dir: Path,
        allow_public: Callable[[], bool],
        process_name: "Callable[[int | None], str]",
        traffic_totals: Callable[[], "dict | None"],
    ) -> None:
        """
        gateway      → address of the default gateway, "" while unknown
        ping_target  → the setting: "gateway", an address or a host name
        host_name    → reverse DNS without waiting: the name, or the IP itself
                       until it is known
        allow_public → the setting: may addresses outside the local network
                       be scanned?
        traffic_totals → measured bytes per connection (see connections.py),
                       or None while nothing is being measured
        """
        self.gateway = gateway
        self.ping_target = ping_target
        self.host_name = host_name
        self.is_admin = is_admin
        self.discovery = Discovery(data_dir / "network.db")
        self.discovering = asyncio.Lock()       # one search at a time
        # Its own threads: a search must not hold up pings
        self.askers = ThreadPoolExecutor(ASK_AT_ONCE, thread_name_prefix="net-ask")
        self.capturers = ThreadPoolExecutor(4, thread_name_prefix="net-capture")
        self.capture_dir = data_dir / "captures"
        self.scanners = ThreadPoolExecutor(portscan.AT_ONCE, thread_name_prefix="net-scan")
        self.allow_public = allow_public
        self.process_name = process_name
        self.traffic_totals = traffic_totals
        # Addresses being scanned right now, so that FlowState doesn't report
        # its own scan as suspicious
        self.scanning: "frozenset[str]" = frozenset()
        # Topic → who wants it, and the loop that feeds them while anyone does
        self._watchers: "dict[str, set[NetSession]]" = {"status": set(), "traffic": set()}
        self._loops: "dict[str, asyncio.Task]" = {}
        # (when, bytes per protocol) of the last minute; empty if not measured
        self._protocol_bytes: "deque[tuple[float, dict]]" = deque()
        self._bytes_measured = False
        self._resolved: "tuple[str, str, float] | None" = None     # target, IP, when

    def session(self, send: Callable[[str], Awaitable]) -> "NetSession":
        return NetSession(self, send)

    # ── Live topics ───────────────────────────────────────────────────

    def watch(self, topic: str, session: "NetSession") -> None:
        if topic not in self._watchers:
            return
        self._watchers[topic].add(session)
        if topic not in self._loops:
            loop = {"status": self._status_loop, "traffic": self._traffic_loop}[topic]
            self._loops[topic] = asyncio.create_task(loop())

    def unwatch(self, topic: str, session: "NetSession") -> None:
        if topic not in self._watchers:
            return
        self._watchers[topic].discard(session)
        if not self._watchers[topic] and topic in self._loops:
            self._loops.pop(topic).cancel()

    def unwatch_all(self, session: "NetSession") -> None:
        for topic in self._watchers:
            self.unwatch(topic, session)

    async def _publish(self, topic: str, message: dict) -> None:
        await asyncio.gather(*(s.send(message) for s in list(self._watchers[topic])))

    # ── Traffic ───────────────────────────────────────────────────────

    def record_protocol_bytes(self, amounts: "dict[str, int] | None") -> None:
        """
        Called with every FlowState poll: the bytes measured per protocol since
        the last one, or None while they can't be measured (no admin rights).
        """
        self._bytes_measured = amounts is not None
        if amounts is None:
            self._protocol_bytes.clear()
            return
        now = time.monotonic()
        self._protocol_bytes.append((now, amounts))
        while now - self._protocol_bytes[0][0] > PROTOCOL_WINDOW:
            self._protocol_bytes.popleft()

    def _protocols(self, packets: "dict[str, int] | None") -> dict:
        """Traffic per protocol over the last minute. null = can't be measured."""
        if self._bytes_measured:
            total = {name: sum(a[name] for _, a in self._protocol_bytes) for name in ("TCP", "UDP", "DNS")}
            return {"unit": "bytes", "protocols": {**total, "ICMP": None}}
        return {"unit": "packets", "protocols": packets and {**packets, "DNS": None}}

    async def _traffic_loop(self) -> None:
        """Throughput of the adapter in use, and the protocol breakdown."""
        readings: "deque[tuple[float, counters.Reading]]" = deque()
        last = None         # (adapter, when, bytes sent, bytes received)
        while True:
            started = time.monotonic()
            name, sent, recv, reading = await asyncio.to_thread(_read_traffic)
            now = time.monotonic()
            down = up = None
            if name and last and last[0] == name and sent >= last[2] and recv >= last[3]:
                up, down = (sent - last[2]) / (now - last[1]), (recv - last[3]) / (now - last[1])
            last = (name, now, sent, recv)
            readings.append((now, reading))
            while now - readings[0][0] > PROTOCOL_WINDOW:
                readings.popleft()
            packets = counters.packets_between(readings[0][1], reading) if len(readings) > 1 else None
            await self._publish("traffic", {
                "type": "net_traffic", "t": time.time(), "adapter": name,
                "down": down, "up": up, **self._protocols(packets),
            })
            await asyncio.sleep(max(0.05, TRAFFIC_INTERVAL - (time.monotonic() - started)))

    # ── Status strip ──────────────────────────────────────────────────

    def _status_address(self) -> "str | None":
        """The address to ping, or None if it isn't known. May wait for DNS."""
        target = self.ping_target()
        if target == "gateway":
            return self.gateway() or None
        now = time.monotonic()
        if self._resolved and self._resolved[0] == target and now - self._resolved[2] < RESOLVE_EVERY:
            return self._resolved[1]
        try:
            self._resolved = (target, icmp.resolve(target), now)
            return self._resolved[1]
        except ValueError:
            return None

    def _measure(self) -> "tuple[dict, str | None, float | None]":
        address = self._status_address()
        return active_interface(), address, icmp.echo(address).ms if address else None

    async def _status_loop(self) -> None:
        """One ping a second, shared by everyone, only while someone watches."""
        stats, pinged = icmp.PingStats(STATUS_WINDOW), None
        while True:
            started = time.monotonic()
            try:
                iface, address, ms = await asyncio.to_thread(self._measure)
            except OSError as exc:
                print(f"[NET] Status check failed: {exc}")
                iface, address, ms = None, None, None
            if address != pinged:
                stats, pinged = icmp.PingStats(STATUS_WINDOW), address
            change = stats.add(ms) if address else None
            message = {
                "type": "net_status", "t": time.time(), "iface": iface, "admin": self.is_admin,
                "npcap": capture.installed(),
                "ping": {"target": address, "isGateway": self.ping_target() == "gateway",
                         "ms": ms, "change": change, **stats.summary()},
            }
            await self._publish("status", message)
            await asyncio.sleep(max(0.05, STATUS_INTERVAL - (time.monotonic() - started)))


class NetSession:
    """One connected dashboard."""

    def __init__(self, service: NetService, send: Callable[[str], Awaitable]) -> None:
        self._service = service
        self._send = send
        self._jobs: "dict[str, tuple[str, asyncio.Task]]" = {}     # kind → (request, task)
        self._capture: "tuple[str, capture.Capture] | None" = None  # request, the last capture

    async def send(self, message: dict) -> None:
        try:
            await self._send(json.dumps(message))
        except Exception:
            pass        # the client has gone; close() follows

    def close(self) -> None:
        self._service.unwatch_all(self)
        for _, task in self._jobs.values():
            task.cancel()
        self._jobs.clear()
        self._capture = None        # captured packets don't outlive the page

    async def handle(self, cmd: dict) -> None:
        action, request = cmd.get("action"), str(cmd.get("request", ""))
        if action == "net_echo":            # measures how fast the backend answers
            await self.send({"type": "net_echo", "request": request})
        elif action == "net_subscribe":
            for topic in cmd.get("topics", []):
                self._service.watch(topic, self)
        elif action == "net_unsubscribe":
            for topic in cmd.get("topics", []):
                self._service.unwatch(topic, self)
        elif action == "net_ping_start":
            self._start("ping", request, self._ping(request, cmd))
        elif action == "net_trace_start":
            self._start("trace", request, self._trace(request, cmd))
        elif action == "net_discover_start":
            running = self._jobs.get("discover")
            if not cmd.get("sweep") and running and not running[1].done():
                return      # a quiet check must not interrupt a search
            self._start("discover", request, self._discover(request, bool(cmd.get("sweep"))))
        elif action == "net_scan_plan":
            await self._send_plan(request, cmd)
        elif action == "net_scan_start":
            self._start("scan", request, self._scan(request, cmd))
        elif action == "net_capture_start":
            self._start("capture", request, self._run_capture(request, cmd))
        elif action == "net_capture_export":
            await self._export_capture(str(cmd.get("capture")))
        elif action == "net_connections_get":
            rows = await asyncio.to_thread(connections.table, self._service.process_name, self._service.traffic_totals())
            await self.send({"type": "net_connections", "connections": rows})
        elif action == "net_device_update":
            await self._update_device(cmd)
        elif action == "net_device_forget":
            found = self._service.discovery
            if found.network and _MAC.fullmatch(str(cmd.get("mac"))):
                await asyncio.to_thread(found.inventory.forget, found.network, cmd["mac"])
                await self._send_devices()
        elif action == "net_job_cancel":
            for running, task in self._jobs.values():
                if running == cmd.get("job"):
                    task.cancel()

    # ── Jobs ──────────────────────────────────────────────────────────

    def _start(self, kind: str, request: str, work) -> None:
        """Run *work*, replacing this client's previous job of the same kind."""
        if kind in self._jobs:
            self._jobs[kind][1].cancel()
        self._jobs[kind] = (request, asyncio.create_task(self._run(kind, request, work)))

    async def _run(self, kind: str, request: str, work) -> None:
        async def state(name: str, **more) -> None:
            await self.send({"type": "net_job", "kind": kind, "request": request, "state": name, **more})
        try:
            await state("running")
            await work
            await state("done")
        except asyncio.CancelledError:
            await state("cancelled")
        except (ValueError, OSError) as exc:
            await state("error", error=str(exc))
        except Exception as exc:
            print(f"[NET] {kind} failed: {exc!r}")
            await state("error", error="Something went wrong. The backend log has details.")
        finally:
            work.close()        # in case it was cancelled before it began

    async def _ping(self, request: str, cmd: dict) -> None:
        address = await asyncio.to_thread(icmp.resolve, str(cmd.get("target", "")))
        interval = max(MIN_PING_INTERVAL, float(cmd.get("interval", 1)))
        stats, sent = icmp.PingStats(RUN_WINDOW), 0
        while True:
            started = time.monotonic()
            reply = await asyncio.to_thread(icmp.echo, address)
            ms = reply.ms if reply.status == icmp.REPLIED else None
            change = stats.add(ms)
            sent += 1
            await self.send({"type": "net_ping", "request": request, "t": time.time(), "ip": address,
                             "ms": ms, "change": change, "sent": sent, **stats.summary()})
            await asyncio.sleep(max(0.0, interval - (time.monotonic() - started)))

    async def _trace(self, request: str, cmd: dict) -> None:
        address = await asyncio.to_thread(icmp.resolve, str(cmd.get("target", "")))
        max_hops = min(MAX_HOPS, max(1, int(cmd.get("max_hops", MAX_HOPS))))
        hops: "list[dict]" = []
        reached = False

        async def update() -> None:
            for hop in hops:
                name = self._service.host_name(hop["ip"]) if hop["ip"] else None
                hop["host"] = name if name != hop["ip"] else None
            await self.send({"type": "net_trace", "request": request, "ip": address,
                             "hops": hops, "reached": reached})

        await update()
        for ttl in range(1, max_hops + 1):
            hop = await asyncio.to_thread(_probe_hop, address, ttl)
            hops.append(hop)
            reached = hop.pop("reached")
            await update()
            silent = len(hops) >= SILENT_HOPS and all(h["ip"] is None for h in hops[-SILENT_HOPS:])
            if reached or silent:
                break
        # Names arrive a little later than the hops themselves
        for _ in range(int(NAME_WAIT)):
            if all(h["host"] or not h["ip"] for h in hops):
                break
            await asyncio.sleep(1)
            await update()


    # ── Port scan ─────────────────────────────────────────────────────

    def _make_plan(self, cmd: dict) -> portscan.Plan:
        try:
            local = discovery.local_network(active_interface())
        except ValueError:
            local = None
        return portscan.make_plan(str(cmd.get("target", "")), str(cmd.get("ports", "")), local,
                                  self._service.allow_public())

    async def _send_plan(self, request: str, cmd: dict) -> None:
        """Tell the user what a scan would do. Nothing is scanned."""
        try:
            plan = await asyncio.to_thread(self._make_plan, cmd)
            answer = {"target": plan.target, "hosts": len(plan.hosts), "ports": len(plan.ports),
                      "public": plan.public, "seconds": plan.seconds}
        except ValueError as exc:
            answer = {"error": str(exc)}
        await self.send({"type": "net_scan_plan", "request": request, **answer})

    async def _scan(self, request: str, cmd: dict) -> None:
        if cmd.get("confirm") is not True:
            raise ValueError("A scan has to be confirmed first")
        service = self._service
        plan = await asyncio.to_thread(self._make_plan, cmd)        # checked again, not trusted
        if service.scanning:
            raise ValueError("Another scan is still running")
        shown, told = 0, 0.0

        async def report(done: int, found: "list[dict]") -> None:
            nonlocal shown, told
            now = time.monotonic()
            if len(found) == shown and now - told < 0.25 and done < plan.probes:
                return
            message = {"type": "net_scan", "request": request, "done": done, "total": plan.probes}
            if len(found) != shown:
                message["open"] = sorted(found, key=lambda p: (ipaddress.IPv4Address(p["ip"]), p["port"]))
            shown, told = len(found), now
            await self.send(message)

        service.scanning = frozenset(plan.hosts)
        try:
            await portscan.run(plan, service.scanners, report)
        finally:
            service.scanning = frozenset()

    # ── Packet capture ────────────────────────────────────────────────

    async def _run_capture(self, request: str, cmd: dict) -> None:
        self._capture = None
        ip = (await asyncio.to_thread(active_interface))["ip"]
        if not ip:
            raise ValueError("Not connected to a network")
        current = capture.Capture(ip, str(cmd.get("filter", "")).strip()[:500])
        loop, listening = asyncio.get_running_loop(), asyncio.Event()
        work = loop.run_in_executor(
            self._service.capturers, current.run, lambda: loop.call_soon_threadsafe(listening.set))
        self._capture = (request, current)
        shown = 0

        async def update() -> None:
            nonlocal shown
            total = len(current.packets)
            first = max(shown, total - CAPTURE_ROWS)        # skip what nobody could read
            rows = [_packet_row(current, i) for i in range(first, total)]
            shown = total
            await self.send({"type": "net_capture", "request": request, "listening": listening.is_set(),
                             "count": total, "bytes": current.size, "full": current.full, "rows": rows})
        try:
            while not work.done():
                await asyncio.wait({work}, timeout=CAPTURE_INTERVAL)
                await update()
            work.result()               # raises what went wrong, if anything
        except asyncio.CancelledError:
            current.stop()
            await asyncio.wait({work}, timeout=2)
            await update()              # the last packets
            raise
        finally:
            current.stop()

    async def _export_capture(self, request: str) -> None:
        if not self._capture or self._capture[0] != request:
            return
        current = self._capture[1]
        path = self._service.capture_dir / time.strftime("capture-%Y%m%d-%H%M%S.pcap")
        answer = {"type": "net_capture_saved", "request": request}
        try:
            count = len(current.packets)
            await asyncio.to_thread(current.save, path)
            await self.send({**answer, "path": str(path), "packets": count})
        except OSError as exc:
            await self.send({**answer, "error": f"Could not save the file: {exc.strerror or exc}"})

    # ── Devices ───────────────────────────────────────────────────────

    async def _send_devices(self) -> None:
        devices = await asyncio.to_thread(self._service.discovery.listing)
        await self.send({"type": "net_devices", "devices": devices})

    async def _update_device(self, cmd: dict) -> None:
        found = self._service.discovery
        macs = [m for m in cmd.get("macs", []) if _MAC.fullmatch(str(m))]
        name, known = cmd.get("name"), cmd.get("known")
        if not found.network or not macs:
            return
        if name is not None:
            macs, name = macs[:1], " ".join(str(name).split())[:discovery.MAX_NAME]
        await asyncio.to_thread(found.inventory.change, found.network, macs, name,
                                None if known is None else bool(known))
        await self._send_devices()

    async def _discover(self, request: str, sweep: bool) -> None:
        """
        Check which devices are here. Without a sweep only addresses that
        Windows or the inventory already know are asked.
        """
        service, found = self._service, self._service.discovery
        async with service.discovering:
            iface = await asyncio.to_thread(active_interface)
            gateway = service.gateway()
            await asyncio.to_thread(found.identify, iface, gateway)
            await self._send_devices()          # what we remember, straight away

            known = await asyncio.to_thread(found.candidates, iface)
            if sweep:
                every = discovery.sweep_addresses(discovery.local_network(iface))
                answers = await self._ask(request, [ip for ip in every if ip != iface["ip"]], iface["ip"])
                # Sleeping phones often miss the first question
                known = await asyncio.to_thread(found.candidates, iface)
                again = [ip for ip in known if not answers.get(ip)]
            else:
                answers, again = {}, list(known)
            second = await self._ask(request, again, iface["ip"], quiet=sweep)
            answers.update({ip: mac for ip, mac in second.items() if mac or ip not in answers})
            await asyncio.to_thread(found.finish, iface, gateway, answers)

        await self._send_devices()
        for d in await asyncio.to_thread(found.listing):
            if d["online"]:
                service.host_name(d["ip"])      # starts the lookup
        await asyncio.sleep(NAME_WAIT)
        await asyncio.to_thread(found.save_names, service.host_name)
        await self._send_devices()

    async def _ask(self, request: str, addresses: "list[str]", own_ip: str, quiet: bool = False) -> "dict[str, str | None]":
        """Ask many addresses for their MAC, reporting progress."""
        loop = asyncio.get_running_loop()
        async def one(ip: str) -> "tuple[str, str | None]":
            return ip, await loop.run_in_executor(self._service.askers, discovery.ask_mac, ip, own_ip)
        tasks = [asyncio.create_task(one(ip)) for ip in addresses]
        answers: "dict[str, str | None]" = {}
        try:
            for done in asyncio.as_completed(tasks):
                ip, mac = await done
                answers[ip] = mac
                if not quiet and (len(answers) % 16 == 0 or len(answers) == len(tasks)):
                    await self.send({"type": "net_discover", "request": request, "asked": len(answers),
                                     "total": len(tasks), "found": sum(m is not None for m in answers.values())})
        finally:
            for task in tasks:
                task.cancel()       # also drops questions not yet sent
        return answers


def _packet_row(current: capture.Capture, i: int) -> dict:
    first, p = current.packets[0], current.packets[i]
    seconds = p.seconds - first.seconds + (p.microseconds - first.microseconds) / 1e6
    return {"no": i + 1, "time": round(seconds, 6), "length": p.length,
            **packets.summarize(p.data, current.link_type)}


def _read_traffic() -> "tuple[str | None, int, int, counters.Reading]":
    """Adapter in use, its bytes sent and received so far, and packet counters."""
    name = active_interface()["name"]
    io = psutil.net_io_counters(pernic=True).get(name)
    return (name if io else None, io.bytes_sent if io else 0, io.bytes_recv if io else 0, counters.read())


def _probe_hop(address: str, ttl: int) -> dict:
    """Ask one hop three times, as tracert does; keep the fastest answer."""
    ip, best, reached = None, None, False
    for _ in range(3):
        reply = icmp.echo(address, ttl=ttl)
        if reply.ms is not None:
            ip, reached = reply.ip, reply.status == icmp.REPLIED
            best = reply.ms if best is None else min(best, reply.ms)
    return {"ttl": ttl, "ip": ip, "host": None, "ms": best, "reached": reached}
