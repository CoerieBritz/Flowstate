"""
FlowState tests. No network access, no admin rights, no real firewall changes.

    python -m unittest discover tests
"""
import gzip
import json
import os
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# The backend reads --data-dir and the token at import time.
_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
DATA = Path(_tmp.name)
os.environ["FLOWSTATE_TOKEN"] = "test"
with mock.patch.object(sys, "argv", ["test", "--data-dir", str(DATA)]):
    import flowstate_backend as fb

import asyncio
import etw_traffic
import geoip
from etw_traffic import Flow, TrafficMeter
from flownet import capture, connections, counters, discovery, icmp, interfaces, oui, packets, portscan, service
from soar import feed_updater, responder
from soar import service as soar_service
from soar.correlator import IncidentCorrelator, expired_incidents
from soar.playbooks import PlaybookEngine
from soar.service import SoarService
from soar.threat_intel import ThreatIntelEngine


def conn(app, ip, lport=50000, port=443, inbound=False):
    return {"app": app, "pid": 1, "remote": ip, "host": ip, "port": port,
            "local_addr": "192.168.1.5", "local_port": lport, "inbound": inbound}


class Settings(unittest.TestCase):
    def setUp(self):
        fb._SETTINGS_PATH.unlink(missing_ok=True)
        self.m = fb.NetworkMonitor.__new__(fb.NetworkMonitor)
        self.m._settings = fb._load_settings()
        self.m._apply_settings()
        self.m.soar = SoarService.__new__(SoarService)
        self.m.soar.threat_intel = self.m.soar.ti_api = None
        self.m.soar.feeds_dir = DATA
        self.m.soar.start_background_feed_update = mock.Mock()

    def test_bad_values_are_rejected_before_saving(self):
        before = fb._SETTINGS_PATH.read_text()
        for bad in (0, "", "abc", None, 11, float("nan"), True):
            r = self.m.update_settings({"alerts": {"poll_interval_seconds": bad}})
            self.assertFalse(r["success"], bad)
            self.assertIn("Poll interval", r["error"])
        self.assertEqual(before, fb._SETTINGS_PATH.read_text())
        self.assertEqual(1.0, self.m._poll_interval)

    def test_good_value_is_saved_and_applied(self):
        self.assertTrue(self.m.update_settings({"alerts": {"poll_interval_seconds": 2.5}})["success"])
        self.assertEqual(2.5, self.m._poll_interval)
        self.assertEqual(2.5, fb._load_settings()["alerts"]["poll_interval_seconds"])

    def test_ping_target(self):
        def save(v):
            return self.m.update_settings({"net": {"ping_target": v}})["success"]
        self.assertEqual("gateway", self.m._settings["net"]["ping_target"])
        self.assertTrue(save(" 192.168.1.9 "))
        self.assertEqual("192.168.1.9", fb._load_settings()["net"]["ping_target"])
        for bad in ("", None, "not an address", "2001:db8::1", "224.0.0.1"):
            self.assertFalse(save(bad), bad)
        self.assertTrue(save("gateway"))

    def test_public_scans_are_off_unless_really_switched_on(self):
        self.assertIs(False, self.m._settings["net"]["allow_public_targets"])
        self.assertFalse(self.m.update_settings({"net": {"allow_public_targets": "yes"}})["success"])
        fb._SETTINGS_PATH.write_text(json.dumps({"net": {"allow_public_targets": "false"}}))
        self.assertIs(False, fb._load_settings()["net"]["allow_public_targets"])
        self.assertTrue(self.m.update_settings({"net": {"allow_public_targets": True}})["success"])

    def test_broken_file_still_loads(self):
        fb._SETTINGS_PATH.write_text(json.dumps({
            "alerts": {"poll_interval_seconds": "", "bandwidth_threshold_mb": 0},
            "display": "nonsense",
            "threat_intel": {"urlhaus_auth_key": 5},
        }))
        s = fb._load_settings()
        self.assertEqual(1, s["alerts"]["poll_interval_seconds"])
        self.assertEqual(1, s["alerts"]["bandwidth_threshold_mb"])
        self.assertEqual(fb.DEFAULT_SETTINGS["display"], s["display"])
        self.assertEqual("", s["threat_intel"]["urlhaus_auth_key"])

    def test_urlhaus_key_is_masked_kept_and_triggers_download(self):
        self.m.update_settings({"threat_intel": {"urlhaus_auth_key": "abcdef1234567890"}})
        self.m.soar.start_background_feed_update.assert_called_once()
        shown = self.m.get_settings_response()["settings"]["threat_intel"]["urlhaus_auth_key"]
        self.assertNotIn("cdef1234", shown)
        self.m.update_settings({"threat_intel": {"urlhaus_auth_key": shown}})
        self.assertEqual("abcdef1234567890", self.m._settings["threat_intel"]["urlhaus_auth_key"])


class DevLogin(unittest.TestCase):
    def test_token_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            first = fb._dev_token(Path(d) / "new")
            self.assertRegex(first, "^[0-9a-f]{32}$")
            self.assertEqual(first, fb._dev_token(Path(d) / "new"))
            (Path(d) / "new" / "ws_token.txt").write_text("damaged")
            self.assertNotEqual(first, fb._dev_token(Path(d) / "new"))

    def test_env_file_keeps_other_settings(self):
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / ".env.local"
            self.assertFalse(fb._share_token_with_dashboard("a", Path(d) / "missing"))
            self.assertTrue(fb._share_token_with_dashboard("a", Path(d)))
            self.assertEqual("VITE_WS_TOKEN=a\n", env.read_text())
            env.write_text("OTHER=1\nVITE_WS_TOKEN=old\nMORE=2\n")
            fb._share_token_with_dashboard("b", Path(d))
            self.assertEqual("OTHER=1\nMORE=2\nVITE_WS_TOKEN=b\n", env.read_text())

    def test_second_copy_stops_before_touching_data(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            with mock.patch.object(fb, "WS_PORT", s.getsockname()[1]), \
                 mock.patch.object(fb, "NetworkMonitor") as monitor, \
                 self.assertRaises(SystemExit) as stop:
                fb.asyncio.run(fb.main())
        self.assertEqual(1, stop.exception.code)
        monitor.assert_not_called()


class Feeds(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def test_urlhaus_header_is_a_comment(self):
        (self.dir / "urlhaus.csv").write_text(
            "# id,dateadded,url,url_status,last_online,threat,tags,urlhaus_link,reporter\n"
            '"1","2026-01-01","http://8.8.4.4/a.exe","online","","malware_download","elf","l","r"\n'
            '"2","2026-01-01","http://8.8.4.4/b.exe","online","","malware_download","elf","l","r"\n'
            '"3","2026-01-01","http://9.9.9.9/c.exe","offline","","malware_download","elf","l","r"\n'
            '"4","2026-01-01","http://example.com/d.exe","online","","malware_download","elf","l","r"\n')
        e = ThreatIntelEngine(self.dir)
        self.assertEqual(1, e.feeds[0].record_count)
        self.assertEqual("URLhaus Malware", e.check_ip("8.8.4.4").feed_name)
        self.assertIsNone(e.check_ip("9.9.9.9"))

    def test_urlhaus_needs_key_and_other_feeds_still_update(self):
        urls = []
        with mock.patch.object(feed_updater, "_download",
                               side_effect=lambda u, d: urls.append(u) or (True, "ok")), \
             mock.patch.object(feed_updater.time, "sleep"):
            r = feed_updater.update_all_feeds(self.dir, verbose=False)
            self.assertEqual(3, sum(x["ok"] for x in r.values()))
            self.assertIn("Auth-Key", r["URLhaus Malware URLs"]["message"])
            feed_updater.update_all_feeds(self.dir, verbose=False, urlhaus_key="my/key")
        self.assertIn("https://urlhaus-api.abuse.ch/v2/files/exports/my%2Fkey/recent.csv", urls)

    def test_interrupted_first_download_is_resumed(self):
        free = [f["filename"] for f in feed_updater.FEEDS if "{key}" not in f["url"]]
        for name in free:
            self.assertTrue(soar_service.needs_feed_update(self.dir), name)
            (self.dir / name).write_text("x")
        self.assertFalse(soar_service.needs_feed_update(self.dir))
        os.utime(self.dir / free[0], (1, 1))
        self.assertTrue(soar_service.needs_feed_update(self.dir))

    def test_web_page_never_replaces_a_feed(self):
        dest = self.dir / "feodo_c2.txt"
        dest.write_text("8.8.4.4\n")
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = b"<!doctype html><p>login"
        with mock.patch.object(feed_updater.urllib.request, "urlopen", return_value=resp):
            ok, _ = feed_updater._download("https://x.test/", dest)
        self.assertFalse(ok)
        self.assertEqual("8.8.4.4\n", dest.read_text())


class Detection(unittest.TestCase):
    def rules(self, conns, threats=()):
        c = IncidentCorrelator()
        return [(i["rule"], i["severity"]) for i in c.correlate(conns, [], list(threats), set())]

    def test_shared_destination_is_normal(self):
        self.assertEqual([], self.rules([
            conn("chrome.exe", "142.250.1.1"), conn("msedge.exe", "142.250.1.1"),
            conn("a.exe", "127.0.0.1"), conn("b.exe", "127.0.0.1")]))

    def test_shared_threat_destination_is_critical(self):
        self.assertEqual([("R3", "CRITICAL")], self.rules(
            [conn("a.exe", "8.8.4.4"), conn("b.exe", "8.8.4.4")], [{"ip": "8.8.4.4"}]))

    def scan(self, conns):
        pe = PlaybookEngine(ROOT / "playbooks")
        fired = pe.run(conns, [], [], [])
        dry = pe.dry_run("port_scan_detected")[0]["would_fire"]
        self.assertEqual(bool(fired), dry)
        return len(fired)

    def test_browser_tabs_are_not_a_port_scan(self):
        self.assertEqual(0, self.scan([conn("chrome.exe", "142.250.1.1", 50000 + i) for i in range(20)]))

    def test_inbound_connections_to_many_ports_are(self):
        self.assertEqual(1, self.scan([conn("x", "203.0.113.9", p, inbound=True) for p in (21, 22, 80, 443, 445)]))

    def test_local_connections_are_not(self):
        self.assertEqual(0, self.scan([conn("x", "127.0.0.1", p, inbound=True) for p in range(1, 9)]))


class AppBlocking(unittest.TestCase):
    """netsh is replaced by an in-memory rule list."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.rules, self.fail_on, self.paths = [], None, {r"C:\App\app.exe"}

        def netsh(verb, *args):
            kv = dict(a.split("=", 1) for a in args)
            if verb == "add":
                if self.fail_on == kv["dir"]:
                    return False, "boom"
                self.rules.append(kv)
                return True, "Ok."
            hit = [r for r in self.rules if r["name"] == kv["name"]]
            if verb == "delete":
                self.rules = [r for r in self.rules if r not in hit]
            return bool(hit), ""

        for name, new in (("_netsh_rule", netsh), ("_is_admin", lambda: self.admin),
                          ("_running_exe_paths", lambda n: set(self.paths))):
            p = mock.patch.object(responder, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.admin = True
        self.engine = responder.ResponseEngine(self.dir)

    def do(self, action, name="app.exe", **kw):
        return self.engine.execute({"action": action, "name": name, "confirm": True, **kw})

    def test_block_creates_rules_and_survives_restart(self):
        self.assertTrue(self.do("block_app")["success"])
        self.assertEqual({"in", "out"}, {r["dir"] for r in self.rules})
        self.assertEqual({r"C:\App\app.exe"}, {r["program"] for r in self.rules})
        self.assertEqual(["app.exe"], responder.ResponseEngine(self.dir).get_blocked_apps())

    def test_rule_removed_outside_the_app_is_not_shown_as_blocked(self):
        self.do("block_app")
        self.rules.clear()
        self.assertEqual([], responder.ResponseEngine(self.dir).get_blocked_apps())

    def test_unblock_and_undo_after_app_exits(self):
        self.do("block_app")
        r = self.do("unblock_app")
        self.assertTrue(r["success"])
        self.assertEqual(([], []), (self.rules, self.engine.get_blocked_apps()))
        self.paths = set()
        self.assertTrue(self.do("undo_action", undo_id=r["undo_id"])["success"])
        self.assertEqual(2, len(self.rules))

    def test_partial_failure_rolls_back(self):
        self.fail_on = "in"
        self.assertFalse(self.do("block_app")["success"])
        self.assertEqual(([], []), (self.rules, self.engine.get_blocked_apps()))

    def test_refusals(self):
        for name in ("svchost.exe", "FlowState.exe", "unknown", ""):
            self.assertFalse(self.do("block_app", name)["success"], name)
        self.assertTrue(self.engine.execute({"action": "block_app", "name": "app.exe"})["requires_confirm"])
        self.admin = False
        self.assertIn("administrator", self.do("block_app")["error"])
        self.assertEqual([], self.rules)


class IncidentsAfterRestart(unittest.TestCase):
    def test_correlator(self):
        conns = [conn("a.exe", "8.8.4.4"), conn("b.exe", "8.8.4.4"), conn("new.exe", "9.9.9.9")]
        threats = [{"ip": "8.8.4.4"}]
        old = IncidentCorrelator()
        shown = old.correlate(conns, [], threats, {"new.exe"})
        self.assertEqual({"R3", "R5"}, {i["rule"] for i in shown})
        old.acknowledge(next(i["id"] for i in shown if i["rule"] == "R3"))
        new = IncidentCorrelator(known_processes={"new.exe"})
        new.import_incidents(json.loads(json.dumps(old.export_incidents())))
        again = new.correlate(conns, [], threats, {"new.exe"})
        self.assertEqual({(i["id"], i["status"]) for i in old.correlate([], [], [], set())},
                         {(i["id"], i["status"]) for i in again})

    def test_playbooks(self):
        scan = [conn("x", "203.0.113.9", p, inbound=True) for p in (21, 22, 80, 443, 445)]
        old, new = PlaybookEngine(ROOT / "playbooks"), PlaybookEngine(ROOT / "playbooks")
        first = old.run(scan, [], [], [])
        new.import_incidents(json.loads(json.dumps(old.export_incidents())))
        self.assertEqual([first[0]["id"]], [i["id"] for i in new.run(scan, [], [], [])])
        new.resolve(first[0]["id"])
        third = PlaybookEngine(ROOT / "playbooks")
        third.import_incidents(json.loads(json.dumps(new.export_incidents())))
        self.assertEqual({"OPEN", "RESOLVED"}, {i["status"] for i in third.run(scan, [], [], [])})

    def test_old_ones_are_forgotten(self):
        now = 1_800_000_000
        many = [(f"r{i}", "RESOLVED", now - i) for i in range(60)]
        gone = expired_incidents([("stale", "OPEN", now - 31 * 86400), ("open", "OPEN", now)] + many, now)
        self.assertEqual({"stale"} | {f"r{i}" for i in range(50, 60)}, gone)


class PlaybookSwitch(unittest.TestCase):
    """Switching a playbook on or off is remembered in its file."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "a.yml"

    def engine(self):
        return PlaybookEngine(self.file.parent)

    def switch(self, text, enabled=False):
        self.file.write_bytes(text.encode("utf-8"))
        self.assertTrue(self.engine().set_enabled("a", enabled)["success"])
        self.assertEqual([enabled], [p.enabled for p in self.engine().playbooks])
        self.assertEqual([self.file], list(self.file.parent.iterdir()))
        return self.file.read_bytes().decode("utf-8")

    def test_bundled_playbooks_change_by_one_line_only(self):
        for bundled in (ROOT / "playbooks").glob("*.yml"):
            text = bundled.read_bytes().decode("utf-8")
            self.file.write_bytes(text.encode("utf-8"))
            name = self.engine().playbooks[0].name
            self.assertTrue(self.engine().set_enabled(name, False)["success"])
            off = self.file.read_bytes().decode("utf-8")
            self.assertEqual(text.replace("\nenabled: true", "\nenabled: false"), off)
            self.assertNotEqual(text, off)
            self.engine().set_enabled(name, True)
            self.assertEqual(text, self.file.read_bytes().decode("utf-8"))

    def test_other_ways_to_write_it(self):
        rest = "trigger:\r\n  type: x\r\n  enabled: true\r\n"      # not ours: a key inside trigger
        self.assertEqual(f"name: a\r\nenabled: false  # é\r\n{rest}", self.switch(f"name: a\r\nenabled: yes  # é\r\n{rest}"))
        self.assertEqual("enabled: true\nname: a", self.switch("enabled:\nname: a", True))
        self.assertEqual("name: a\nenabled: false", self.switch("name: a\nenabled:   True"))
        self.assertEqual("name: a\n\nenabled: false\n", self.switch("name: a\n"))

    def test_failure_is_reported_and_nothing_changes(self):
        self.file.write_text("{name: a, enabled: true}")
        engine = self.engine()
        self.assertFalse(engine.set_enabled("a", False)["success"])
        self.assertFalse(engine.set_enabled("missing", False)["success"])
        with mock.patch.object(Path, "replace", side_effect=PermissionError("in use")):
            self.file.write_text("name: a\nenabled: true\n")
            result = engine.set_enabled("a", False)
        self.assertIn("in use", result["error"])
        self.assertTrue(engine.playbooks[0].enabled)
        self.assertEqual("name: a\nenabled: true\n", self.file.read_text())
        self.assertEqual([self.file], list(self.file.parent.iterdir()))


class Geo(unittest.TestCase):
    def test_lookup(self):
        with tempfile.TemporaryDirectory() as d:
            db = geoip.CountryDB(Path(d))
            self.assertEqual("", db.lookup("8.8.8.8"))
            rows = "0.0.0.0,0.255.255.255,ZZ\n1.0.0.0,1.0.0.255,AU\n1.0.1.0,1.0.1.255,AU\n" \
                   "1.0.2.0,255.255.255.255,CN\n::,1fff:ffff::,ZZ\n2001:db8::,ffff::,ZA\n"
            with gzip.open(db.path, "wt") as fh:
                fh.write(rows)
            self.assertTrue(db.load())
            got = [db.lookup(ip) for ip in ("0.1.2.3", "1.0.0.0", "1.0.1.255", "1.0.2.0", "::1", "2001:db8::5", "junk")]
            self.assertEqual(["", "AU", "AU", "CN", "", "ZA", ""], got)

    def test_bad_download_keeps_the_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            db = geoip.CountryDB(Path(d))
            db.path.write_bytes(b"old")
            resp = mock.MagicMock()
            resp.__enter__.return_value.read.return_value = b"<html>"
            with mock.patch.object(geoip.urllib.request, "urlopen", return_value=resp):
                self.assertRaises(ValueError, db.download)
            self.assertEqual(b"old", db.path.read_bytes())

    def test_region_names(self):
        self.assertEqual("SG", geoip.cloud_region("vm.southeastasia.cloudapp.azure.com")[2])
        self.assertEqual((41.9, -87.6, "US"), geoip.cloud_region("x.NorthCentralUS.azure.com"))
        self.assertIsNone(geoip.cloud_region("server.example.com"))


class IpBlocksAfterRestart(unittest.TestCase):
    def test_found_in_firewall_rule_list(self):
        listing = "\n".join([
            "Rule Name:                            FlowState Block OUT 8.8.4.4",
            "Rule Name:                            FlowState Block IN 8.8.4.4",
            "Regelname:                            Netwatch Block OUT 2001:db8::1",
            "Rule Name:                            FlowState Block App OUT app.exe",
            "Rule Name:                            FlowState Block OUT nonsense",
            "Rule Name:                            Core Networking"])
        with mock.patch.object(responder, "_netsh_rule", return_value=(True, listing)):
            self.assertEqual({"8.8.4.4", "2001:db8::1"}, responder._ips_blocked_in_firewall())

    def test_failed_unblock_stays_listed(self):
        e = responder.ResponseEngine.__new__(responder.ResponseEngine)
        e._blocked_ips, e._unblocked_ips, e._undo_stack, e._log = {"8.8.4.4"}, set(), [], mock.Mock()
        with mock.patch.object(responder, "_netsh_rule",
                               side_effect=lambda verb, *a: (verb == "show", "needs elevation")):
            self.assertFalse(e._unblock_ip("8.8.4.4")["success"])
            self.assertEqual(["8.8.4.4"], e.get_blocked_ips())
        with mock.patch.object(responder, "_netsh_rule",
                               side_effect=lambda verb, *a: (verb == "delete", "")):
            self.assertTrue(e._unblock_ip("8.8.4.4")["success"])
        with mock.patch.object(responder, "_ips_blocked_in_firewall", return_value={"8.8.4.4"}):
            e._find_blocked_ips()       # a scan that started before the unblock
        self.assertEqual([], e.get_blocked_ips())


class Meter(unittest.TestCase):
    """Feeds raw Windows event payloads to the meter."""

    def event(self, m, event_id, pid, size, daddr, saddr, dport, sport):
        fam = socket.AF_INET6 if ":" in daddr else socket.AF_INET
        raw = (struct.pack("<II", pid, size) + socket.inet_pton(fam, daddr)
               + socket.inet_pton(fam, saddr) + struct.pack(">HH", dport, sport) + b"\0" * 8)
        buf = etw_traffic.ctypes.create_string_buffer(raw, len(raw))
        rec = etw_traffic._EventRecord()
        rec.EventId, rec.UserDataLength = event_id, len(raw)
        rec.UserData = etw_traffic.ctypes.addressof(buf)
        m._on_event(etw_traffic.ctypes.pointer(rec))

    def test_counts_per_connection_with_remote_side_right(self):
        m = TrafficMeter(lambda pid: f"p{pid}.exe")
        self.event(m, 10, 7, 100, "8.8.4.4", "192.168.1.5", 443, 50000)     # TCP sent
        self.event(m, 11, 7, 900, "8.8.4.4", "192.168.1.5", 443, 50000)     # TCP received
        self.event(m, 11, 7, 50, "8.8.4.4", "192.168.1.5", 443, 50000)
        self.event(m, 42, 8, 30, "9.9.9.9", "192.168.1.5", 53, 6000)        # UDP sent
        self.event(m, 43, 8, 70, "192.168.1.5", "9.9.9.9", 6000, 53)        # UDP received: swapped
        self.event(m, 27, 9, 5, "2001:db8::1", "2001:db8::2", 443, 1234)    # TCP IPv6
        self.event(m, 10, 7, 999, "127.0.0.1", "127.0.0.1", 80, 50001)      # this PC only
        self.event(m, 18, 7, 999, "8.8.4.4", "192.168.1.5", 443, 50000)     # copy: not traffic
        self.assertEqual({
            Flow(7, "p7.exe", 50000, "8.8.4.4", 443, 100, 950),
            Flow(8, "p8.exe", 6000, "9.9.9.9", 53, 30, 70, "udp"),
            Flow(9, "p9.exe", 1234, "2001:db8::1", 443, 0, 5)}, set(m.read()))
        self.assertEqual([], m.read())


    def test_late_events_keep_the_name_of_an_exited_process(self):
        alive = {7: "curl.exe"}
        m = TrafficMeter(lambda pid: alive.get(pid, "unknown"))
        def name_after_event():
            self.event(m, 11, 7, 10, "8.8.4.4", "192.168.1.5", 443, 50000)
            return m.read()[0].name
        self.assertEqual("curl.exe", name_after_event())
        alive.clear()
        self.assertEqual("curl.exe", name_after_event())
        alive[7] = "reused.exe"
        self.assertEqual("reused.exe", name_after_event())
        m.read()
        alive.clear()
        self.assertEqual("unknown", name_after_event())


class Traffic(unittest.TestCase):
    MB = 1024 * 1024

    def setUp(self):
        fb.DB_PATH.unlink(missing_ok=True)
        (DATA / "incidents.json").unlink(missing_ok=True)
        fb._SETTINGS_PATH.unlink(missing_ok=True)
        self.now = 1_800_000_000.0
        self.nic = NS(bytes_sent=0, bytes_recv=0)
        self.conns = []
        self.flows = None
        for target, name, new in (
            (fb.time, "time", lambda: self.now),
            (fb.psutil, "net_io_counters", lambda: NS(**vars(self.nic))),
            (fb.psutil, "net_connections", lambda kind: self.conns),
            (fb, "resolve_host", lambda ip: ip),
            (soar_service, "needs_feed_update", lambda d: False),
            (fb.geoip.CountryDB, "update", lambda s: None),
            (fb.geoip.CountryDB, "lookup", lambda s, ip: "US" if ip.startswith("8.") else ""),
            (fb.NetworkMonitor, "_start_topology_refresh", lambda s: None),
            (fb.NetworkMonitor, "_proc_name", lambda s, pid: f"p{pid}.exe"),
            (fb.NetworkMonitor, "_read_meter", lambda s: self.flows),
            (responder, "_ips_blocked_in_firewall", lambda: set()),
        ):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.m = fb.NetworkMonitor()
        self.addCleanup(lambda: self.m.close())

    def conn(self, pid, rip, lport):
        return NS(pid=pid, status="ESTABLISHED", laddr=NS(ip="192.168.1.5", port=lport),
                  raddr=NS(ip=rip, port=443))

    def poll(self, seconds=1.0, recv=0):
        self.now += seconds
        self.nic.bytes_recv += recv
        return self.m.poll()

    def rows(self):
        return self.m.db.execute(
            "SELECT process_name, measured, SUM(bytes_recv) FROM traffic_minute GROUP BY 1, 2").fetchall()

    def test_measured_traffic_goes_to_the_app_that_made_it(self):
        self.conns = [self.conn(1, "8.8.4.4", 100 + i) for i in range(9)] + [self.conn(2, "9.9.9.9", 200)]
        self.flows = [Flow(2, "p2.exe", 200, "9.9.9.9", 443, 0, 5000),
                      Flow(3, "p3.exe", 300, "1.1.1.1", 443, 40, 60)]      # UDP: no connection
        d = self.poll(seconds=2, recv=6000)
        apps = {a["name"]: a for a in d["apps"]}
        self.assertTrue(d["bandwidth_measured"])
        self.assertEqual((0, 2500), (apps["p1.exe"]["recv"], apps["p2.exe"]["recv"]))
        self.assertEqual((20, 30, 0), tuple(apps["p3.exe"][k] for k in ("sent", "recv", "connections")))
        self.assertEqual([2500], [c["recv"] for c in d["connections"] if c["recv"]])

    def test_estimate_is_labelled_and_is_per_second(self):
        self.conns = [self.conn(1, "8.8.4.4", 100), self.conn(2, "9.9.9.9", 200)]
        d = self.poll(seconds=5, recv=1000)
        self.assertFalse(d["bandwidth_measured"])
        self.assertEqual([100, 100], [a["recv"] for a in d["apps"]])
        self.assertEqual(1000, d["total_recv"])
        self.assertAlmostEqual(5, d["interval"])

    def test_connection_totals(self):
        self.conns = [self.conn(1, "8.8.4.4", 100)]
        self.poll()
        self.assertIsNone(self.m._connection_totals)        # never estimated
        self.flows = [Flow(1, "p1.exe", 100, "8.8.4.4", 443, 5, 7)]
        self.poll()
        self.poll()
        self.assertEqual({(1, 100, "8.8.4.4", 443): (10, 14)}, self.m._connection_totals)
        self.conns = []
        self.poll()
        self.assertEqual({}, self.m._connection_totals)

    def test_bytes_per_protocol(self):
        self.poll()
        self.assertFalse(self.m.net._bytes_measured)
        self.flows = [Flow(1, "a", 1, "8.8.4.4", 443, 5, 7), Flow(1, "a", 1, "8.8.4.4", 443, 1, 2, "udp"),
                      Flow(1, "a", 2, "9.9.9.9", 53, 3, 4, "udp")]
        self.conns = [self.conn(1, "8.8.4.4", 1)]
        self.poll()
        self.assertEqual({"TCP": 12, "UDP": 3, "DNS": 7}, self.m.net._protocol_bytes[-1][1])
        self.assertEqual((5, 7), self.m._connection_totals[1, 1, "8.8.4.4", 443])      # UDP on the same ports is not TCP

    def test_own_port_scan_raises_no_incident(self):
        def incidents_after(scanning):
            self.m.net.scanning = frozenset(scanning)
            self.conns = [NS(pid=os.getpid(), status="SYN_SENT", laddr=NS(ip="192.168.1.5", port=5000 + i),
                             raddr=NS(ip="192.168.1.9", port=1000 + i)) for i in range(40)]
            self.conns.append(self.conn(1, "8.8.4.4", 100))
            for _ in range(6):
                d = self.poll(seconds=61)
            return d, [i for i in d["incidents"] if "192.168.1.9" in i["ips"]]
        d, own = incidents_after({"192.168.1.9"})
        self.assertEqual([], own)
        self.assertEqual((41, "8.8.4.4"), (len(d["connections"]), d["connections"][0]["remote"]))
        self.assertTrue(incidents_after(set())[1], "the same traffic outside a scan must still be reported")

    def test_history_is_one_row_per_minute_and_expires(self):
        self.flows = [Flow(1, "p1.exe", 1, "8.8.4.4", 443, 0, 10)]
        for _ in range(120):
            self.poll()
        self.m._save_traffic(self.now)
        self.assertEqual([("p1.exe", 1, 1200)], self.rows())
        self.assertLessEqual(self.m.db.execute("SELECT COUNT(*) FROM traffic_minute").fetchone()[0], 3)
        self.flows = []
        self.poll(seconds=31 * 86400)
        self.assertEqual([], self.rows())

    def test_alert_covers_only_the_last_hour(self):
        self.flows = [Flow(1, "p1.exe", 1, "8.8.4.4", 443, 0, 30 * self.MB)]
        def alerts():
            return [a for a in self.m.alerts if a["type"] == "bandwidth"]
        for _ in range(10):                 # 300 MB, but never over 100 MB in one hour
            self.poll(seconds=1300)
        self.assertEqual([], alerts())
        for _ in range(5):
            self.poll(seconds=60)
        self.assertEqual(1, len(alerts()))
        self.assertIn("in the last hour (limit 100.0 MB)", alerts()[0]["message"])
        for _ in range(30):                 # still over: no repeat within the hour
            self.poll(seconds=60)
        self.assertEqual(1, len(alerts()))

    def history(self, hours=24, app=None, step=60):
        end = (self.now // 3600 + 1) * 3600
        return self.m.get_history({"request": "r", "start": end - hours * 3600, "end": end,
                                   "bucket_minutes": step, "app": app})

    def test_history_query(self):
        self.now = 1_800_000_000 // 3600 * 3600 + 600.0
        self.flows = [Flow(1, "p1.exe", 1, "8.8.4.4", 443, 10, 1000), Flow(2, "p,2.exe", 2, "8.8.4.4", 443, 0, 50),
                      Flow(1, "p1.exe", 1, "192.168.1.9", 445, 5, 0), Flow(1, "p1.exe", 1, "239.1.1.1", 1900, 7, 0)]
        self.poll()
        self.poll(seconds=3600)
        self.m._save_traffic(self.now)
        h = self.history()
        self.assertNotIn("error", h)
        self.assertEqual([("p1.exe", 44, 2000, 0), ("p,2.exe", 0, 100, 0)],
                         [(a["name"], a["sent"], a["recv"], a["estimated"]) for a in h["apps"]])
        self.assertEqual((24, [1050, 1050]), (len(h["series"]), [s["recv"] for s in h["series"]][-2:]))
        self.assertEqual([("8.8.4.4", "US", ["p,2.exe", "p1.exe"], 2100), ("192.168.1.9", "LAN", ["p1.exe"], 0)],
                         [(d["ip"], d["country"], d["apps"], d["recv"]) for d in h["destinations"]])
        self.assertEqual(3600, h["destinations"][0]["last"] - h["destinations"][0]["first"])
        one = self.history(app="p,2.exe")
        self.assertEqual((100, 1, 2), (sum(s["recv"] for s in one["series"]), len(one["destinations"]), len(one["apps"])))
        for bad in (self.history(hours=0), self.history(step=0), self.history(hours=9999, step=1),
                    self.m.get_history({})):
            self.assertIn("error", bad)

    def test_destinations_expire(self):
        self.flows = [Flow(1, "p1.exe", 1, "8.8.4.4", 443, 10, 1000)]
        self.poll(seconds=20)
        count = lambda: self.m.db.execute("SELECT COUNT(*) FROM destination_hour").fetchone()[0]
        self.assertEqual(1, count())
        self.flows = []
        self.poll(seconds=31 * 86400)
        self.assertEqual(0, count())

    def test_loopback_gets_no_share_of_an_estimate(self):
        self.conns = [self.conn(1, "127.0.0.1", 100), self.conn(2, "8.8.4.4", 200)]
        apps = {a["name"]: a["recv"] for a in self.poll(recv=1000)["apps"]}
        self.assertEqual({"p1.exe": 0, "p2.exe": 1000}, apps)

    def test_apps_and_incidents_are_remembered(self):
        self.conns = [self.conn(1, "8.8.4.4", 100)]
        first = self.poll()
        self.assertEqual(["new_app"], [a["type"] for a in first["alerts"]])
        self.assertTrue(first["incidents"])
        self.m.close()
        self.m = fb.NetworkMonitor()
        again = self.poll()
        self.assertEqual([], again["alerts"])
        self.assertEqual({i["id"] for i in first["incidents"]}, {i["id"] for i in again["incidents"]})

    def test_damaged_incident_file_is_ignored(self):
        self.m.close()
        (DATA / "incidents.json").write_text("{oops")
        self.m = fb.NetworkMonitor()
        self.assertEqual([], self.poll()["incidents"])

    def test_old_database_is_compacted(self):
        self.m.close()
        fb.DB_PATH.unlink()
        db = sqlite3.connect(fb.DB_PATH)
        db.execute("CREATE TABLE traffic_log (id INTEGER PRIMARY KEY, timestamp REAL, process_name TEXT,"
                   " pid INTEGER, bytes_sent REAL, bytes_recv REAL)")
        start = (self.now // 60 - 100) * 60
        db.executemany("INSERT INTO traffic_log VALUES (NULL,?,'a.exe',1,0.5,2)",
                       [(start + i,) for i in range(6000)])
        db.execute("INSERT INTO traffic_log VALUES (NULL,?,'old.exe',1,1,1)", (self.now - 40 * 86400,))
        db.commit()
        db.close()
        before = fb.DB_PATH.stat().st_size
        self.m = fb.NetworkMonitor()
        self.assertEqual([("a.exe", 0, 12000)], self.rows())
        self.assertEqual(100, self.m.db.execute("SELECT COUNT(*) FROM traffic_minute").fetchone()[0])
        self.assertLess(fb.DB_PATH.stat().st_size, before / 4)
        self.assertEqual({"a.exe"}, self.m.known_apps)


class NetPing(unittest.TestCase):
    def test_stats(self):
        s = icmp.PingStats(4)
        self.assertEqual({"avg": None, "jitter": None, "loss": None}, s.summary())
        self.assertEqual([None, 2, None, 4], [s.add(v) for v in (10, 12, None, 8)])
        self.assertEqual({"avg": 10, "jitter": 3, "loss": 25}, s.summary())
        s.add(8)            # the first sample drops out of the window
        self.assertEqual({"avg": 9.33, "jitter": 2, "loss": 25}, s.summary())

    def test_targets(self):
        self.assertEqual("10.0.0.1", icmp.resolve(" 10.0.0.1 "))
        with mock.patch.object(icmp.socket, "getaddrinfo", return_value=[(0, 0, 0, "", ("192.0.2.7", 0))]):
            self.assertEqual("192.0.2.7", icmp.resolve("my-host.example"))
        for bad in ("", "1.2.3", "999.1.1.1", "0.0.0.0", "255.255.255.255", "239.1.1.1", "::1", "a b", "-x", "a;b", "x" * 300):
            with self.assertRaises(ValueError, msg=bad):
                icmp.resolve(bad)

    def test_this_pc_answers(self):
        r = icmp.echo("127.0.0.1")
        self.assertEqual((icmp.REPLIED, "127.0.0.1"), (r.status, r.ip))
        self.assertLess(r.ms, 100)

    def test_no_network(self):
        with mock.patch.object(interfaces, "_local_ip", return_value=None):
            self.assertEqual((None, False), tuple(interfaces.active_interface()[k] for k in ("name", "connected")))


class PortScan(unittest.TestCase):
    LAN = discovery.ipaddress.IPv4Network("100.64.5.0/24")       # local, though not RFC 1918

    def plan(self, target, ports="80", public=False):
        return portscan.make_plan(target, ports, self.LAN, public)

    def test_ports(self):
        self.assertEqual([22, 80, 81, 82], portscan.parse_ports(" 80 - 82, 22 80"))
        self.assertIn(443, portscan.parse_ports("Common"))
        for bad in ("", "0", "65536", "90-80", "http", "1-", "-5", "1;2", "99999999"):
            with self.assertRaises(ValueError, msg=bad):
                portscan.parse_ports(bad)

    def test_only_local_targets_by_default(self):
        for ok in ("10.1.2.3", "172.16.0.1", "172.31.255.254", "192.168.0.0/24", "100.64.5.9"):
            self.assertFalse(self.plan(ok).public, ok)
        for no in ("8.8.8.8", "172.32.0.1", "192.169.0.1", "100.64.6.1", "169.254.1.1", "8.8.8.0/30", "127.0.0.1",
                   "0.0.0.0", "224.0.0.1", "::1", "192.168.0.0/23", "192.168.1.1/99", "0.0.0.0/0"):
            with self.assertRaises(ValueError, msg=no):
                self.plan(no)

    def test_a_name_is_judged_by_its_address(self):
        with mock.patch.object(icmp, "resolve", return_value="93.184.216.34"), self.assertRaisesRegex(ValueError, "outside"):
            self.plan("printer.local")

    def test_public_targets_when_switched_on(self):
        self.assertTrue(self.plan("8.8.8.8", public=True).public)
        for no in ("8.8.8.0/30", "127.0.0.1", "224.0.0.1", "255.255.255.255"):
            with self.assertRaises(ValueError, msg=no):
                self.plan(no, public=True)

    def test_size_limit(self):
        self.assertEqual(65535, self.plan("10.0.0.1", "1-65535").probes)
        with self.assertRaisesRegex(ValueError, "too much"):
            self.plan("10.0.0.0/24", "1-1024")

    def test_probe(self):
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
            self.assertIsNotNone(portscan.probe("127.0.0.1", port, 1))
        self.assertIsNone(portscan.probe("127.0.0.1", port, 0.3))


class Connections(unittest.TestCase):
    def test_table(self):
        A = lambda ip, port: NS(ip=ip, port=port)
        tcp, udp = socket.SOCK_STREAM, socket.SOCK_DGRAM
        raw = [NS(pid=4, type=tcp, status="LISTEN", laddr=A("0.0.0.0", 445), raddr=()),
               NS(pid=7, type=tcp, status="ESTABLISHED", laddr=A("::1", 5000), raddr=A("::ffff:8.8.4.4", 443)),
               NS(pid=None, type=tcp, status="TIME_WAIT", laddr=A("10.0.0.1", 5001), raddr=A("8.8.4.4", 443)),
               NS(pid=9, type=udp, status="NONE", laddr=A("0.0.0.0", 5353), raddr=())]
        name = lambda pid: {4: "System", 7: "a.exe"}.get(pid, "unknown")
        with mock.patch.object(connections.psutil, "net_connections", return_value=raw):
            rows = connections.table(name, {(7, 5000, "8.8.4.4", 443): (10, 20)})
            hidden = connections.table(name, None)
        self.assertEqual(["ESTABLISHED", "TIME_WAIT", "LISTEN", None], [r["state"] for r in rows])
        self.assertEqual(("[::1]:5000", "https", 10, 20, "a.exe"), tuple(rows[0][k] for k in ("local", "service", "tx", "rx", "process")))
        self.assertEqual((0, None), (rows[1]["tx"], rows[1]["process"]))
        self.assertEqual((None, "microsoft-ds", None), tuple(rows[2][k] for k in ("remote", "service", "tx")))
        self.assertEqual({None}, {r["tx"] for r in hidden} | {r["rx"] for r in hidden})


class PacketText(unittest.TestCase):
    ETH = bytes.fromhex("aabbccddeeff" "112233445566")

    @classmethod
    def ip(cls, protocol, payload, fragment=0):
        return cls.ETH + b"\x08\x00" + struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(payload), 0, fragment, 64, protocol, 0,
                                                   bytes([192, 168, 1, 5]), bytes([8, 8, 4, 4])) + payload

    @classmethod
    def udp(cls, source, destination, payload=b"x" * 12):
        return cls.ip(17, struct.pack("!HHHH", source, destination, 8 + len(payload), 0) + payload)

    @classmethod
    def tcp(cls, flags, payload=b"", port=443):
        return cls.ip(6, struct.pack("!HHIIBBHHH", 50000, port, 0, 0, 0x50, flags, 0, 0, 0) + payload)

    DNS = struct.pack("!HHHHHH", 1, 0x0100, 1, 0, 0, 0) + b"\x07example\x03com\x00" + struct.pack("!HH", 1, 1)

    def test_summaries(self):
        answer = struct.pack("!HHHHHH", 1, 0x8180, 1, 2, 0, 0) + self.DNS[12:]
        arp = self.ETH + b"\x08\x06" + struct.pack("!HHBBH6s4s6s4s", 1, 0x800, 6, 4, 1, b"", bytes([10, 0, 0, 1]), b"", bytes([10, 0, 0, 2]))
        v6 = self.ETH + b"\x86\xdd" + struct.pack("!IHBB16s16s", 6 << 28, 8, 58, 64, socket.inet_pton(socket.AF_INET6, "2001:db8::1"),
                                                   socket.inet_pton(socket.AF_INET6, "2001:db8::2")) + b"\x80" + b"\0" * 7
        for data, protocol, info in (
            (self.tcp(0x02), "TCP", "50000 → 443 [SYN]"), (self.tcp(0x12), "TCP", "50000 → 443 [SYN, ACK]"),
            (self.tcp(0x18, b"GET /", 80), "TCP", "50000 → 80 [ACK, PSH] 5 bytes"),
            (self.tcp(0x18, b"\x16\x03\x01\x00\x05\x01\0\0\0"), "TLS", "50000 → 443 Client Hello"),
            (self.udp(50000, 53, self.DNS), "DNS", "Query A example.com"), (self.udp(53, 50000, answer), "DNS", "Answer A example.com (2 records)"),
            (self.udp(50000, 443), "QUIC", "50000 → 443 12 bytes"), (self.udp(1, 2) + b"\0" * 20, "UDP", "1 → 2 12 bytes"),
            (self.ip(1, b"\x08" + b"\0" * 7), "ICMP", "Echo request"), (self.ip(17, b"zz", fragment=100), "IPv4", "Later part of a split packet"),
            (arp, "ARP", "Who has 10.0.0.2? Tell 10.0.0.1"), (v6, "ICMPv6", "Echo request"),
        ):
            got = packets.summarize(data)
            self.assertEqual((protocol, info), (got["protocol"], got["info"]))
        self.assertEqual(("192.168.1.5", "8.8.4.4"), tuple(packets.summarize(self.tcp(2))[k] for k in ("source", "destination")))

    def test_hostile_packets_never_raise(self):
        import random
        rng = random.Random(7)
        samples = [self.tcp(0x18, b"\x16\x03\x01\0\5\1\0\0\0"), self.udp(50000, 53, self.DNS), self.ip(1, b"\x08" * 8),
                   self.udp(5353, 5353, struct.pack("!HHHHHH", 0, 0, 1, 0, 0, 0) + b"\xc0\x0c" * 4), self.ETH + b"\x86\xdd" + b"\x60" + b"\0" * 60]
        for base in samples:
            for cut in range(len(base)):
                packets.summarize(base[:cut])
            for _ in range(1500):
                data = bytearray(base)
                for _ in range(rng.randint(1, 8)):
                    data[rng.randrange(len(data))] = rng.randrange(256)
                got = packets.summarize(bytes(data))
                self.assertTrue(got["info"].isprintable() and len(got["info"]) < 400, got)


class Counters(unittest.TestCase):
    def test_pings_are_counted(self):
        before = counters.read()
        for _ in range(5):
            icmp.echo("127.0.0.1")
        self.assertGreaterEqual(counters.packets_between(before, counters.read())["ICMP"], 10)


class NetDevices(unittest.TestCase):
    def test_vendor_list(self):
        self.assertGreater(len(oui._vendors()), 40000)
        self.assertEqual("Cisco Systems, Inc", oui.vendor("00:00:0c:12:34:56"))
        self.assertIsNone(oui.vendor("02:00:0c:12:34:56"))
        self.assertTrue(oui.is_private("fa:45:2a:c5:ce:e7"))
        self.assertFalse(oui.is_private("80:e4:ba:45:3a:8a"))
        with mock.patch.object(oui, "_vendors", lambda: {"70b3d5": "Big", "70b3d51": "Medium", "70b3d5123": "Small"}):
            self.assertEqual("Small", oui.vendor("70:b3:d5:12:3f:ff"))
            self.assertEqual("Medium", oui.vendor("70:b3:d5:19:99:99"))
            self.assertEqual("Big", oui.vendor("70:b3:d5:99:99:99"))

    def test_type_needs_a_whole_word(self):
        for name, kind in (("OFFICE-PRINTER", "printer"), ("living-room-tv", "tv"), ("laptop-7", "pc"), ("NAS01", "storage"),
                           ("Johns-iPhone", "phone"), ("apple-thing", "unknown"), ("capture", "unknown"), ("", "unknown")):
            self.assertEqual(kind, discovery.device_type(name), name)

    def test_arp_table_in_any_language(self):
        text = """
Schnittstelle: 192.168.1.5 --- 0xe
  Internetadresse       Physische Adresse     Typ
  192.168.1.1           c8-7f-54-e0-dc-20     dynamisch
  192.168.1.255         ff-ff-ff-ff-ff-ff     statisch
  10.0.0.9              c8-7f-54-e0-dc-21     dynamisch
  224.0.0.22            01-00-5e-00-00-16     statisch
"""
        with mock.patch.object(discovery.subprocess, "run", return_value=NS(stdout=text)):
            self.assertEqual({"192.168.1.1"}, discovery.remembered("192.168.1.5", discovery.ipaddress.IPv4Network("192.168.1.0/24")))


class NetSessions(unittest.IsolatedAsyncioTestCase):
    """The message flow, with made-up answers instead of real pings."""

    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.out, self.target, self.gateway = [], "gateway", "192.168.1.1"
        self.route = {1: ("192.168.1.1", 1.0), 2: None, 3: ("192.0.2.9", 9.0)}
        self.echoes = []
        def echo(ip, ttl=128, timeout_ms=1000):
            self.echoes.append((ip, ttl))
            if ttl == 128:
                return icmp.Reply(0, ip, 2.0)
            hop = self.route.get(ttl)
            return icmp.Reply(0 if ttl == 3 else icmp.HOP, *hop) if hop else icmp.Reply(11010, None, None)
        for obj, name, new in ((icmp, "echo", echo), (service, "active_interface", lambda: {"name": "Wi-Fi"}),
                               (service, "STATUS_INTERVAL", 0.06), (service, "MIN_PING_INTERVAL", 0.01),
                               (service, "NAME_WAIT", 0)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.service = service.NetService(lambda: self.gateway, lambda: self.target,
                                          lambda ip: "router" if ip == "192.168.1.1" else ip, False, self.dir,
                                          lambda: self.public, lambda pid: f"p{pid}.exe", lambda: None)
        self.public = False
        self.addCleanup(self.service.askers.shutdown)
        self.addCleanup(self.service.scanners.shutdown)
        self.addCleanup(self.service.capturers.shutdown)
        async def send(text):
            self.out.append(json.loads(text))
        self.s = self.service.session(send)

    def of(self, kind):
        return [m for m in self.out if m["type"] == kind]

    def state(self):
        return (self.of("net_job") or [{"state": None}])[-1]["state"]

    async def until(self, ready):
        for _ in range(200):
            if ready():
                return
            await asyncio.sleep(0.01)
        self.fail(f"timed out; got {self.out[-3:]}")

    async def test_status_runs_only_while_watched(self):
        await self.s.handle({"action": "net_subscribe", "topics": ["status"]})
        await self.until(lambda: len(self.of("net_status")) >= 2)
        ping = self.of("net_status")[-1]["ping"]
        self.assertEqual(("192.168.1.1", True, 2.0, 0), tuple(ping[k] for k in ("target", "isGateway", "ms", "loss")))
        await self.s.handle({"action": "net_unsubscribe", "topics": ["status"]})
        await asyncio.sleep(0.05)
        n = len(self.echoes)
        await asyncio.sleep(0.15)
        self.assertEqual(n, len(self.echoes))

    async def test_unknown_gateway_is_not_packet_loss(self):
        self.gateway = ""
        await self.s.handle({"action": "net_subscribe", "topics": ["status"]})
        await self.until(lambda: self.of("net_status"))
        ping = self.of("net_status")[0]["ping"]
        self.assertEqual((None, None, None), (ping["target"], ping["ms"], ping["loss"]))
        self.s.close()

    async def test_ping_run_and_cancel(self):
        await self.s.handle({"action": "net_ping_start", "request": "p1", "target": "10.0.0.5", "interval": 0})
        await self.until(lambda: len(self.of("net_ping")) >= 3)
        await self.s.handle({"action": "net_job_cancel", "job": "p1"})
        await self.until(lambda: self.state() == "cancelled")
        self.assertEqual([1, 2, 3], [m["sent"] for m in self.of("net_ping")][:3])

    async def test_bad_target_is_reported(self):
        for action in ("net_ping_start", "net_trace_start"):
            self.out.clear()
            await self.s.handle({"action": action, "request": "x", "target": "no good"})
            await self.until(lambda: self.state() == "error")
            self.assertIn("Enter an IP address", self.of("net_job")[-1]["error"])

    async def test_trace(self):
        await self.s.handle({"action": "net_trace_start", "request": "t1", "target": "192.0.2.9"})
        await self.until(lambda: self.state() == "done")
        last = self.of("net_trace")[-1]
        self.assertTrue(last["reached"])
        self.assertEqual([(1, "192.168.1.1", "router", 1.0), (2, None, None, None), (3, "192.0.2.9", None, 9.0)],
                         [(h["ttl"], h["ip"], h["host"], h["ms"]) for h in last["hops"]])

    async def test_trace_gives_up_on_silence(self):
        self.route = {1: ("192.168.1.1", 1.0)}
        await self.s.handle({"action": "net_trace_start", "request": "t1", "target": "192.0.2.9"})
        await self.until(lambda: self.state() == "done")
        self.assertEqual((7, False), (len(self.of("net_trace")[-1]["hops"]), self.of("net_trace")[-1]["reached"]))

    async def discover(self, sweep=False):
        self.out.clear()
        await self.s.handle({"action": "net_discover_start", "request": "d", "sweep": sweep})
        await self.until(lambda: self.state() in ("done", "error"))
        return {d["mac"]: d for d in self.of("net_devices")[-1]["devices"]} if self.state() == "done" else None

    async def test_discovery(self):
        gw, me, tv, phone = "c8:7f:54:00:00:01", "a8:3b:76:00:00:05", "80:e4:ba:00:00:20", "fa:45:2a:00:00:92"
        here = {"192.168.1.1": gw, "192.168.1.32": tv}
        arp_table, asked = {"192.168.1.32", "192.168.1.92"}, []
        def ask(ip, own):
            asked.append(ip)
            return here.get(ip)
        iface = {"name": "Wi-Fi", "ip": "192.168.1.5", "netmask": "255.255.255.0", "mac": me}
        for obj, name, new in ((service, "active_interface", lambda: iface), (discovery, "ask_mac", ask),
                               (discovery, "remembered", lambda ip, net: set(arp_table))):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)

        # .92 is still in Windows' table but has left: it must not be listed
        got = await self.discover()
        self.assertEqual({gw: ("gateway", True), me: ("this_pc", True), tv: ("unknown", False)},
                         {m: (d["type"], d["known"]) for m, d in got.items()})
        self.assertEqual("router", got[gw]["host"])
        self.assertEqual(socket.gethostname(), got[me]["host"])
        self.assertLess(len(asked), 5)

        # A sweep asks everyone except us, and finds the phone
        asked.clear()
        here["192.168.1.92"] = phone
        got = await self.discover(sweep=True)
        self.assertEqual(253, len(set(asked)))
        self.assertNotIn("192.168.1.5", asked)
        self.assertTrue(got[phone]["online"] and got[phone]["privateMac"])
        self.assertIsNone(got[phone]["vendor"])
        self.assertEqual((253, 253), tuple(self.of("net_discover")[-1][k] for k in ("asked", "total")))

        # Name it, mark it known; then it leaves, and is remembered as offline
        await self.s.handle({"action": "net_device_update", "macs": [phone], "name": "  My   phone ", "known": True})
        del here["192.168.1.92"]
        got = await self.discover()
        self.assertEqual(("My phone", True, False, "phone"), tuple(got[phone][k] for k in ("name", "known", "online", "type")))

        # Another network keeps its own list; unknown input is ignored
        here["192.168.1.1"] = "dc:ed:83:00:00:02"
        self.assertNotIn(phone, await self.discover())
        here["192.168.1.1"] = gw
        self.assertIn(phone, await self.discover())
        await self.s.handle({"action": "net_device_forget", "mac": "' OR 1=1"})
        await self.s.handle({"action": "net_device_forget", "mac": phone})
        self.assertNotIn(phone, {d["mac"] for d in self.of("net_devices")[-1]["devices"]})

        # Problems are explained
        for change, text in (({"netmask": "255.255.255.255"}, "VPN"), ({"ip": None}, "Not connected"),
                             ({"netmask": "255.255.0.0"}, "at most 1,024")):
            with mock.patch.dict(iface, change):
                self.assertIsNone(await self.discover(sweep=True))
                self.assertIn(text, self.of("net_job")[-1]["error"])
        del here["192.168.1.1"]
        self.assertIsNone(await self.discover())
        self.assertIn("doesn't answer", self.of("net_job")[-1]["error"])

    async def test_traffic(self):
        nic, packets, names = {"sent": 1000, "recv": 5000}, {"TCP": (0, 0), "UDP": (0, 0), "ICMP": (2**32 - 3, 0)}, ["Wi-Fi"]
        def read():
            nic["sent"] += 100
            nic["recv"] += 400
            packets["TCP"] = tuple(v + 5 for v in packets["TCP"])
            packets["ICMP"] = tuple((v + 2) % 2**32 for v in packets["ICMP"])     # wraps round
            return names[0], nic["sent"], nic["recv"], dict(packets)
        with mock.patch.object(service, "_read_traffic", read), mock.patch.object(service, "TRAFFIC_INTERVAL", 0.06):
            await self.s.handle({"action": "net_subscribe", "topics": ["traffic", "nonsense"]})
            await self.until(lambda: len(self.of("net_traffic")) >= 4)
            first, *rest = self.of("net_traffic")
            self.assertEqual((None, None, None), (first["down"], first["up"], first["protocols"]))
            self.assertAlmostEqual(4, rest[1]["down"] / rest[1]["up"], places=1)
            self.assertEqual(("packets", {"TCP": 20, "UDP": 0, "ICMP": 8, "DNS": None}), (rest[1]["unit"], rest[1]["protocols"]))

            # Measured bytes take over, and only the last minute counts
            self.service.record_protocol_bytes({"TCP": 100, "UDP": 10, "DNS": 1})
            self.service._protocol_bytes[0] = (time.monotonic() - 61, self.service._protocol_bytes[0][1])
            self.service.record_protocol_bytes({"TCP": 7, "UDP": 0, "DNS": 2})
            self.out.clear()
            await self.until(lambda: self.of("net_traffic"))
            self.assertEqual(("bytes", {"TCP": 7, "UDP": 0, "DNS": 2, "ICMP": None}), tuple(self.of("net_traffic")[-1][k] for k in ("unit", "protocols")))
            self.service.record_protocol_bytes(None)

            # Another adapter has its own counters: no rate until the next sample
            names[0], nic["recv"] = "Ethernet", 10**9
            self.out.clear()
            await self.until(lambda: any(m["adapter"] == "Ethernet" for m in self.of("net_traffic")))
            self.assertIsNone(next(m for m in self.of("net_traffic") if m["adapter"] == "Ethernet")["down"])
            self.s.close()
            self.assertFalse(self.service._loops)

    async def test_capture(self):
        closed, opened = [], []
        class FakeNpcap:
            def open(self, ip, flt):
                opened.append((ip, flt))
                if flt == "bad":
                    raise ValueError("That filter isn't valid: syntax error")
                self.n = 0
                return 1
            def read(self):
                time.sleep(0.002)
                self.n += 1
                return capture.Packet(100, self.n, 1500, PacketText.udp(50000, 53)) if self.n <= 500 else None
            def close(self):
                closed.append(1)
        iface = {"ip": "192.168.1.5"}
        with mock.patch.object(capture, "_Npcap", FakeNpcap), mock.patch.object(service, "active_interface", lambda: iface), \
             mock.patch.object(service, "CAPTURE_INTERVAL", 0.05):
            async def start(request, flt=""):
                self.out.clear()
                await self.s.handle({"action": "net_capture_start", "request": request, "filter": flt})
            await start("c1", "bad")
            await self.until(lambda: self.state() == "error")
            self.assertIn("syntax error", self.of("net_job")[-1]["error"])

            await start("c2", " port 53 ")
            await self.until(lambda: self.of("net_capture") and self.of("net_capture")[-1]["count"] > 20)
            await self.s.handle({"action": "net_job_cancel", "job": "c2"})
            await self.until(lambda: self.state() == "cancelled")
            self.assertEqual(("192.168.1.5", "port 53"), opened[-1])
            self.assertEqual(2, len(closed))
            rows = [r["no"] for m in self.of("net_capture") for r in m["rows"]]
            self.assertEqual(list(range(1, self.of("net_capture")[-1]["count"] + 1)), rows)

            await self.s.handle({"action": "net_capture_export", "capture": "c1"})     # not the current one
            self.assertFalse(self.of("net_capture_saved"))
            await self.s.handle({"action": "net_capture_export", "capture": "c2"})
            saved = self.of("net_capture_saved")[0]
            data = Path(saved["path"]).read_bytes()
            self.assertEqual((0xA1B2C3D4, 2, 4, 1), (*struct.unpack_from("<IHH", data), struct.unpack_from("<I", data, 20)[0]))
            size = len(PacketText.udp(50000, 53))
            self.assertEqual(24 + saved["packets"] * (16 + size), len(data))
            self.assertEqual((100, 1, size, 1500), struct.unpack_from("<IIII", data, 24))

            with mock.patch.object(capture, "MAX_PACKETS", 30):
                await start("c3")
                await self.until(lambda: self.state() == "done")
            self.assertEqual((30, True), tuple(self.of("net_capture")[-1][k] for k in ("count", "full")))

            await start("c4")
            await self.until(lambda: self.of("net_capture"))
            self.s.close()
            await self.until(lambda: len(closed) == 4)
            self.assertIsNone(self.s._capture)

    async def test_capture_without_npcap(self):
        with mock.patch.object(capture, "installed", lambda: False), mock.patch.object(service, "active_interface", lambda: {"ip": "192.168.1.5"}):
            await self.s.handle({"action": "net_capture_start", "request": "c"})
            await self.until(lambda: self.state() == "error")
            self.assertIn("Npcap isn't installed", self.of("net_job")[-1]["error"])
            await self.s.handle({"action": "net_subscribe", "topics": ["status"]})
            await self.until(lambda: self.of("net_status"))
            self.assertIs(False, self.of("net_status")[0]["npcap"])
            self.s.close()

    async def test_scan(self):
        tried = []
        def probe(ip, port, timeout):
            tried.append((ip, port))
            return 1.5 if port in (22, 80) else None
        iface = {"ip": "192.168.1.5", "netmask": "255.255.255.0"}
        with mock.patch.object(portscan, "probe", probe), mock.patch.object(service, "active_interface", lambda: iface):
            async def ask(action, **more):
                self.out.clear()
                await self.s.handle({"action": action, "request": "s", "target": "192.168.1.9", "ports": "20-25,80", **more})
            await ask("net_scan_plan")
            plan = self.of("net_scan_plan")[0]
            self.assertEqual(("192.168.1.9", 1, 7, False), tuple(plan[k] for k in ("target", "hosts", "ports", "public")))
            for confirm in (None, "true", 1):
                await ask("net_scan_start", confirm=confirm)
                await self.until(lambda: self.state() == "error")
            self.assertEqual([], tried)
            await ask("net_scan_start", confirm=True, target="8.8.8.8")
            await self.until(lambda: self.state() == "error")
            self.assertIn("outside your local network", self.of("net_job")[-1]["error"])
            self.assertEqual([], tried)

            await ask("net_scan_start", confirm=True)
            await self.until(lambda: self.state() == "done")
            self.assertEqual({("192.168.1.9", p) for p in (20, 21, 22, 23, 24, 25, 80)}, set(tried))
            last_open = [m["open"] for m in self.of("net_scan") if "open" in m][-1]
            self.assertEqual([(22, "ssh"), (80, "http")], [(p["port"], p["service"]) for p in last_open])
            self.assertEqual((7, 7), tuple(self.of("net_scan")[-1][k] for k in ("done", "total")))
            self.assertFalse(self.service.scanning)

    async def test_scan_is_limited_and_can_be_cancelled(self):
        tried, now, peak = [], [0], [0]
        def probe(ip, port, timeout):
            tried.append(port)
            now[0] += 1
            peak[0] = max(peak[0], now[0])
            time.sleep(0.2)
            now[0] -= 1
        with mock.patch.object(portscan, "probe", probe), mock.patch.object(portscan, "AT_ONCE", 10), \
             mock.patch.object(service, "active_interface", lambda: {"ip": None, "netmask": None}):
            start = {"action": "net_scan_start", "confirm": True, "target": "10.0.0.9", "ports": "1-5000"}
            await self.s.handle({**start, "request": "a"})
            await self.until(lambda: len(tried) > 15)
            self.assertEqual(frozenset({"10.0.0.9"}), self.service.scanning)
            other = self.service.session(self.s._send)
            await other.handle({**start, "request": "b"})
            await self.until(lambda: any(m["request"] == "b" and m["state"] == "error" for m in self.of("net_job")))
            await self.s.handle({"action": "net_job_cancel", "job": "a"})
            await self.until(lambda: not self.service.scanning)
            count = len(tried)
            await asyncio.sleep(0.4)
            self.assertLessEqual(len(tried) - count, 1)
            self.assertLessEqual(peak[0], 10)

    async def test_search_can_be_cancelled(self):
        # unittest switches on asyncio's debug mode, which the app doesn't use. With it,
        # cancelling 254 questions is so slow that more are asked in the meantime.
        asyncio.get_running_loop().set_debug(False)
        asked = []
        def slow(ip, own):
            asked.append(ip)
            if ip != "192.168.1.1":
                time.sleep(0.3)
            return "c8:7f:54:00:00:01" if ip == "192.168.1.1" else None
        iface = {"name": "x", "ip": "192.168.1.5", "netmask": "255.255.255.0", "mac": None}
        with mock.patch.object(service, "active_interface", lambda: iface), mock.patch.object(discovery, "ask_mac", slow), \
             mock.patch.object(discovery, "remembered", lambda ip, net: set()):
            await self.s.handle({"action": "net_discover_start", "request": "d", "sweep": True})
            await self.until(lambda: len(asked) > 20)
            await self.s.handle({"action": "net_job_cancel", "job": "d"})
            await self.until(lambda: self.state() == "cancelled")
            count = len(asked)
            self.assertLess(count, 254)
            await asyncio.sleep(0.6)
            self.assertEqual(count, len(asked))
        self.assertFalse(self.service.discovering.locked())

    async def test_through_the_real_handler(self):
        monitor = NS(net=self.service, ws_clients=set())
        async with fb.websockets.serve(lambda ws: fb.ws_handler(monitor, ws), "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            async with fb.websockets.connect(f"ws://127.0.0.1:{port}") as ws:
                async def ask(**m):
                    await ws.send(json.dumps(m))
                    return json.loads(await asyncio.wait_for(ws.recv(), 5))
                self.assertEqual("auth_ok", (await ask(action="auth", token="test"))["type"])
                self.assertEqual({"type": "net_echo", "request": "e"}, await ask(action="net_echo", request="e"))
                await ask(action="net_subscribe", topics=["status"])
                self.assertTrue(self.service._watchers["status"])
            await self.until(lambda: not monitor.ws_clients)
        self.assertFalse(self.service._watchers["status"] or self.service._loops)

    async def test_leaving_stops_everything(self):
        await self.s.handle({"action": "net_subscribe", "topics": ["status"]})
        await self.s.handle({"action": "net_ping_start", "request": "p", "target": "10.0.0.5", "interval": 0})
        await self.until(lambda: self.of("net_ping"))
        self.s.close()
        await asyncio.sleep(0.05)
        n = len(self.echoes)
        await asyncio.sleep(0.15)
        self.assertEqual(n, len(self.echoes))


class Watchdog(unittest.TestCase):
    def test_exits_when_parent_dies(self):
        parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import sys,time; sys.path.insert(0, sys.argv.pop()); import flowstate_backend as f;"
             "f._start_parent_watchdog(); print('up', flush=True); time.sleep(60)",
             "--data-dir", str(DATA), "--parent-pid", str(parent.pid), str(ROOT)],
            stdout=subprocess.PIPE, text=True)
        try:
            while child.stdout.readline().strip() != "up":
                self.assertIsNone(child.poll())
            time.sleep(0.5)
            self.assertIsNone(child.poll(), "must keep running while the parent lives")
            parent.kill()
            self.assertEqual(0, child.wait(timeout=5))
        finally:
            for p in (parent, child):
                p.kill()
                p.wait()
            child.stdout.close()


if __name__ == "__main__":
    unittest.main()
