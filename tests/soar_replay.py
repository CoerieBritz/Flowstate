"""
Records what the SOAR features do with a fixed script of traffic and messages.

    py tests/soar_replay.py OUTPUT.json

test_soar_unchanged.py compares the result with soar_baseline.json, which was
recorded before the SOAR code moved out of flowstate_backend.py. It only uses
the backend from the outside: connections in, messages in, frames, replies and
files out. Windows commands, downloads and web lookups are faked: nothing is
really blocked, killed or contacted.
"""
import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

THREAT_1, THREAT_2, THREAT_NET, THREAT_MEDIUM = "45.9.20.1", "45.9.20.2", "77.83.0.9", "93.184.216.34"
FEEDS = {
    "feodo_c2.txt": f"# comment\n{THREAT_1}\n{THREAT_2}\n",
    "spamhaus_drop.txt": "; comment\n77.83.0.0/24 ; SBL1\n",
    "et_compromised.txt": f"{THREAT_MEDIUM}\n",
    "urlhaus.csv": '"1","2026-01-01","http://80.80.80.80/a","online","","malware_download","elf","l","r"\n',
}
SOAR_FIELDS = ("alerts", "threats", "threat_count", "soar_stats", "incidents", "incident_count", "audit_log", "blocklist",
               "blocked_ips", "blocked_apps", "undo_stack", "playbooks", "playbook_activity")


class FakeSocket:
    """Feeds messages to ws_handler one at a time and keeps the replies to each."""

    def __init__(self, script):
        self.script, self.replies, self.log = list(script), [], []
        self.sent = None

    async def recv(self):
        return json.dumps({"action": "auth", "token": "replay"})

    async def send(self, text):
        self.replies.append(json.loads(text))

    async def close(self, *args):
        self.log.append({"closed": args})

    def __aiter__(self):
        return self

    async def __anext__(self):
        # Wait for everything the last message started in the background
        while others := [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]:
            await asyncio.wait(others)
        await asyncio.to_thread(settle)
        self.log.append({"message": self.sent, "replies": self.replies})
        if not self.script:
            raise StopAsyncIteration
        message = self.script.pop(0)
        self.sent = message(self) if callable(message) else message
        self.replies = []
        return self.sent if isinstance(self.sent, str) else json.dumps(self.sent)

    def undo_id(self, action):
        """ID to undo the latest successful *action*."""
        return next(r["undo_id"] for e in reversed(self.log) for r in e.get("replies", ())
                    if r.get("action") == action and r.get("undo_id"))


def settle():
    """Let the threads that SOAR starts by itself finish."""
    for t in threading.enumerate():
        if t.name.startswith(("ti-auto", "feed-updater", "blocked-ips")):
            t.join(10)


def normalise(value, ids):
    """Replace what differs on every run: random IDs, clock times, folders."""
    if isinstance(value, dict):
        # Undo entries are stamped by the real clock
        return {normalise(k, ids): "<time>" if k == "timestamp" else normalise(v, ids) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalise(v, ids) for v in value]
    if isinstance(value, str):
        value = re.sub(r"\b[0-9a-f]{8}\b", lambda m: ids.setdefault(m[0], f"<id {len(ids) + 1}>"), value)
        value = re.sub(r"\d{8}_\d{6}", "<stamp>", value)
        return re.sub(r"(\d{4}-\d\d-\d\d )?\b\d\d:\d\d(:\d\d)?\b", "<time>", value)
    return value


def main(output):
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    data = Path(folder.name)
    os.environ["FLOWSTATE_TOKEN"] = "replay"
    with mock.patch.object(sys, "argv", ["replay", "--data-dir", str(data)]):
        import flowstate_backend as fb
    from soar import feed_updater, responder, threat_intel_api

    clock = [1_800_000_000.0]
    nic = NS(bytes_sent=0, bytes_recv=0)
    conns, netsh, lookups, kills = [], [], [], []
    names = {1: "chrome.exe", 2: "bad.exe", 3: "worse.exe", 4: "poller.exe", 5: "new.exe", 9: "svchost.exe"}

    (data / "feeds").mkdir()
    for name, text in FEEDS.items():
        (data / "feeds" / name).write_text(text)
        os.utime(data / "feeds" / name, (clock[0], clock[0]))

    rules = set()
    def fake_run(command, **kwargs):
        netsh.append(command)
        text, code = "Ok.", 0
        if command[0] == "netsh":
            name = next((a for a in command if a.startswith("name=")), "")
            if "add" in command:
                rules.add(name)
            elif "delete" in command:
                code = 0 if name in rules else 1
                rules.discard(name)
            elif "show" in command:
                code = 0 if name in rules or name == "name=all" else 1
                text = "\n".join(f"Rule Name:   {r[5:]}" for r in sorted(rules))
        elif command[0] == "taskkill":
            kills.append(command)
        return NS(returncode=code, stdout=text, stderr="")

    def fake_http(url, headers, timeout=12):
        lookups.append({"url": url, "headers": headers})
        if "virustotal" in url:
            return {"data": {"attributes": {"last_analysis_stats": {"malicious": 7, "harmless": 63}, "country": "NL", "asn": 1,
                                            "as_owner": "Owner", "last_analysis_date": 1_790_000_000}}}
        return {"data": {"abuseConfidenceScore": 90, "totalReports": 12, "lastReportedAt": "2026-01-02T03:04:05", "countryCode": "NL"}}

    def fake_download(url, dest, timeout=30):
        lookups.append({"feed": url})
        dest.write_text(FEEDS[dest.name])
        os.utime(dest, (clock[0], clock[0]))
        return True, "ok"

    class FakeProcess:
        def __init__(self, pid=None):
            self.pid = pid
            if pid not in names and pid != os.getpid():
                raise fb.psutil.NoSuchProcess(pid)
        def name(self):
            return names.get(self.pid, "python.exe")
        def status(self):
            return "running"
        def parents(self):
            return []

    def connection(pid, ip, port=443, local=50000, status="ESTABLISHED"):
        return NS(pid=pid, status=status, type=1, laddr=NS(ip="192.168.1.5", port=local), raddr=NS(ip=ip, port=port) if ip else ())

    patches = (
        (fb.os, "getpid", lambda: 4242), (fb.time, "time", lambda: clock[0]), (fb.psutil, "net_io_counters", lambda **k: NS(**vars(nic))),
        (fb.psutil, "net_connections", lambda kind="inet": list(conns)), (fb.psutil, "Process", FakeProcess),
        (fb.psutil, "process_iter", lambda attrs=None: [NS(pid=p, name=lambda n=n: n, status=lambda: "running",
                                                           info={"name": n, "exe": rf"C:\Apps\{n}"}) for p, n in names.items()]),
        (fb, "resolve_host", lambda ip: ip), (fb.geoip.CountryDB, "update", lambda s: None),
        (fb.NetworkMonitor, "_start_topology_refresh", lambda s: None),
        (responder.subprocess, "run", fake_run), (responder, "_is_admin", lambda: True),
        (threat_intel_api, "_http_get", fake_http), (feed_updater, "_download", fake_download), (feed_updater, "_INTER_REQUEST_DELAY", 0),
    )
    # Automatic lookups run in parallel and compete for VirusTotal's 4 per minute.
    # One after another, the same address misses out every time.
    start = threading.Thread.start
    def start_in_turn(thread):
        start(thread)
        if thread.name.startswith("ti-auto"):
            thread.join(10)
    mock.patch.object(threading.Thread, "start", start_in_turn).start()
    for target, name, new in patches:
        mock.patch.object(target, name, new).start()

    record, ids, last, items = [], {}, {}, {}

    def short(value):
        """Show list items in full the first time, and as "item N" after that."""
        if not isinstance(value, list):
            return value
        shown = []
        for item in value:
            key = json.dumps(item)
            shown.append(f"item {items[key]}" if key in items else {"item": items.setdefault(key, len(items) + 1), "is": item})
        return shown

    def poll(label, seconds=1.0, recv=0, times=1):
        for _ in range(times):
            clock[0] += seconds
            nic.bytes_recv += recv
            frame = monitor.poll()
            settle()
        json.dumps(frame)       # must be sendable
        now = normalise({k: frame[k] for k in SOAR_FIELDS}, ids)
        record.append({
            "poll": label, "fields": sorted(frame), "changed": {k: short(v) for k, v in now.items() if v != last.get(k)},
            "connections": [{k: c.get(k) for k in ("app", "remote", "threat", "threat_intel")} for c in frame["connections"]]})
        last.update(now)

    def talk(label, script):
        socket = FakeSocket(script)
        asyncio.run(fb.ws_handler(monitor, socket))
        record.append({"talk": label, "log": socket.log})

    def files(label):
        seen = {}
        for path in sorted(p for p in data.rglob("*") if p.is_file() and p.suffix in (".json", ".txt", ".log", ".yml", ".csv")):
            text = path.read_text("utf-8")
            if path.parent.name == "snapshots":
                shown = {k: v for k, v in json.loads(text).items() if k != "timestamp"}
            elif path.suffix == ".json":
                shown = json.loads(text)
            else:
                shown = text.splitlines() if path.parent.name != "playbooks" else len(text)
            seen[path.relative_to(data).as_posix()] = shown
        record.append({"files": label, "seen": seen})

    monitor = fb.NetworkMonitor()
    settle()

    # ── Traffic ───────────────────────────────────────────────────────
    poll("quiet")
    conns += [connection(1, "142.250.1.1"), connection(4, "203.0.113.50", 9001), connection(9, "1.1.1.1")]
    poll("normal apps appear")
    conns += [connection(2, THREAT_1), connection(None, "142.250.1.1")]
    poll("one threat address")
    conns += [connection(2, THREAT_2), connection(3, THREAT_1), connection(3, THREAT_NET, 80), connection(1, THREAT_MEDIUM)]
    poll("two threats by one app, one threat by two apps")
    poll("a minute apart: repeated connection", seconds=61, times=5)
    poll("steady traffic", recv=200_000, times=35)
    poll("bandwidth spike", recv=40_000_000)
    poll("over the hourly limit", recv=2_000_000_000)
    conns += [connection(9, None, None, p, "LISTEN") for p in (21, 22, 80, 445, 3389)]
    conns += [connection(9, "203.0.113.9", 60000 + i, p) for i, p in enumerate((21, 22, 80, 445, 3389))]
    poll("port scan from outside")

    # FlowState-NET scanning a device must not look suspicious
    own = [connection(4242, "192.168.1.77", port, 61000 + port) for port in range(1, 30)]
    conns += own
    monitor.net.scanning = frozenset({"192.168.1.77"})
    poll("own port scan")
    monitor.net.scanning = frozenset()
    poll("the same connections, but not a scan of ours")
    del conns[-len(own):]

    # ── Messages ──────────────────────────────────────────────────────
    open_ids = [i["id"] for i in monitor.poll()["incidents"] if i["status"] == "OPEN"]
    yaml = "name: mine\ndisplay_name: Mine\nenabled: true\ntrigger:\n  type: threat_flagged\n  min_severity: high\nincident:\n  severity: LOW\n  recommended_actions:\n    - Look\n"
    talk("incidents", [
        {"action": "acknowledge_incident", "id": open_ids[0]}, {"action": "acknowledge_incident", "id": open_ids[-1]},
        {"action": "resolve_incident", "id": open_ids[1]}, {"action": "resolve_incident", "id": open_ids[-2]},
        {"action": "acknowledge_incident", "id": "nonsense"}, {"action": "resolve_incident"}])
    files("saved straight after the incident messages")
    poll("after acknowledging and resolving")
    talk("playbooks", [
        {"action": "dry_run_playbook"}, {"action": "dry_run_playbook", "name": "port_scan_detected"}, {"action": "dry_run_playbook", "name": "none"},
        {"action": "toggle_playbook", "name": "bandwidth_anomaly", "enabled": False}, {"action": "toggle_playbook", "name": "none", "enabled": True},
        {"action": "toggle_playbook"}, {"action": "save_playbook", "yaml": yaml, "filename": "mine.yml"},
        {"action": "save_playbook", "yaml": yaml, "filename": "mine.yml", "confirm": True},
        {"action": "save_playbook", "yaml": yaml, "filename": "../evil.yml", "confirm": True},
        {"action": "delete_playbook", "name": "new_process_detected"}, {"action": "delete_playbook", "name": "new_process_detected", "confirm": True},
        {"action": "delete_playbook", "name": "none", "confirm": True}, {"action": "reload_playbooks"}])
    conns.append(connection(5, "142.250.1.1"))
    poll("new playbook, one deleted, new app")
    talk("lookups and settings", [
        {"action": "lookup_ip", "ip": "8.8.8.8"}, {"action": "lookup_ip"}, {"action": "get_settings"},
        {"action": "save_settings", "settings": {"threat_intel": {"virustotal_api_key": "vtkey1234567890"}}},
        {"action": "save_settings", "confirm": True, "settings": {"threat_intel": {
            "virustotal_api_key": "vtkey1234567890", "abuseipdb_api_key": "abkey1234567890", "urlhaus_auth_key": "uhkey1234567890"}}},
        {"action": "save_settings", "confirm": True, "settings": {"threat_intel": {"virustotal_api_key": "vt****7890", "cache_ttl_hours": 12}}},
        {"action": "save_settings", "confirm": True, "settings": {"threat_intel": {"cache_ttl_hours": 0}}},
        {"action": "lookup_ip", "ip": " 8.8.4.4 "}, {"action": "lookup_ip", "ip": "8.8.4.4"}, {"action": "refresh_feeds"}])
    poll("flagged addresses are looked up by themselves")
    poll("lookups attached")
    yes = {"confirm": True}
    talk("response actions", [
        {"action": "block_ip", "ip": THREAT_1}, {"action": "block_ip", "ip": THREAT_1, **yes}, {"action": "block_ip", "ip": "192.168.1.1", **yes},
        {"action": "block_ip", **yes}, {"action": "add_blocklist", "ip": THREAT_2, **yes}, {"action": "add_blocklist", "ip": THREAT_2, **yes},
        {"action": "remove_blocklist", "ip": THREAT_2, **yes}, {"action": "remove_blocklist", "ip": "9.9.9.9", **yes},
        {"action": "block_app", "name": "bad.exe", **yes}, {"action": "block_app", "name": "bad.exe", **yes}, {"action": "block_app", "name": "svchost.exe", **yes},
        {"action": "unblock_app", "name": "bad.exe", **yes}, {"action": "kill_process", "pid": 2, "name": "bad.exe"},
        {"action": "kill_process", "pid": 2, "name": "bad.exe", **yes}, {"action": "kill_process", "pid": 2, "name": "other.exe", **yes},
        {"action": "kill_process", "pid": 9, "name": "svchost.exe", **yes}, {"action": "capture_snapshot", **yes},
        lambda s: {"action": "undo_action", "undo_id": s.undo_id("unblock_app"), **yes},
        lambda s: {"action": "undo_action", "undo_id": s.undo_id("block_ip"), **yes},
        {"action": "undo_action", "undo_id": "nonsense", **yes}, {"action": "unblock_ip", "ip": THREAT_1, **yes},
        {"action": "block_ip", "ip": THREAT_NET, **yes}, {"action": "no_such_action"}, "not json", {}])
    poll("after the response actions")

    talk("settings again", [{"action": "save_settings", "confirm": True, "settings": {"threat_intel": {"cache_ttl_hours": 36}}}])
    clock[0] += 37 * 3600       # the cached results are too old now
    poll("flagged addresses are looked up again")
    poll("lookups attached again")
    FEEDS["feodo_c2.txt"] = f"{THREAT_2}\n"
    talk("feeds with one address less", [{"action": "refresh_feeds"}])
    poll("that address is no threat any more")

    # ── Restart ───────────────────────────────────────────────────────
    record.append({"alerts in database": monitor.db.execute("SELECT alert_type, message, severity FROM alerts ORDER BY id").fetchall()})
    monitor.close()
    files("after closing")
    monitor = fb.NetworkMonitor()
    settle()
    poll("after a restart")
    poll("a later poll", seconds=11)
    monitor.close()
    clock[0] += 3 * 86400
    monitor = fb.NetworkMonitor()
    settle()
    poll("after three days off: feeds are downloaded again")
    monitor.close()
    (data / "incidents.json").write_text("{damaged")
    monitor = fb.NetworkMonitor()
    settle()
    poll("with a damaged incident file")
    monitor.close()
    record.append({"windows commands": netsh, "killed": kills, "lookups": sorted(lookups, key=json.dumps)})    # these run in parallel

    text = json.dumps(normalise(record, ids), indent=1, ensure_ascii=False, sort_keys=True)
    Path(output).write_text(text.replace(json.dumps(str(data))[1:-1], "<data>") + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if os.environ.get("PYTHONHASHSEED") != "0":     # sets in the same order every time
        sys.exit(subprocess.run([sys.executable, *sys.argv], env={**os.environ, "PYTHONHASHSEED": "0"}).returncode)
    main(sys.argv[1])
    os._exit(0)         # don't wait for background threads
