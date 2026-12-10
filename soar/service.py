"""
Runs the SOAR engines for FlowState.

NetworkMonitor.poll() hands every snapshot to one SoarService, in this order:

    check_threats → attach_lookups → auto_lookup → correlate → frame_fields

Nothing here blocks or stops anything by itself. Only execute_response() does,
and that needs a confirmed request from the dashboard.
"""

from __future__ import annotations

import json
import shutil
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

# Each engine is optional: without it, FlowState runs without that feature.
try:
    from .threat_intel import ThreatIntelEngine
except ImportError as _ti_err:
    ThreatIntelEngine = None           # type: ignore[assignment,misc]
    print(f"[TI] Threat intel unavailable: {_ti_err}")

try:
    from .correlator import IncidentCorrelator
except ImportError as _corr_err:
    IncidentCorrelator = None          # type: ignore[assignment,misc]
    print(f"[SOAR] Correlator unavailable: {_corr_err}")

try:
    from .responder import ResponseEngine
except ImportError as _resp_err:
    ResponseEngine = None              # type: ignore[assignment,misc]
    print(f"[SOAR] Responder unavailable: {_resp_err}")

try:
    from .threat_intel_api import ThreatIntelAPI
except ImportError as _tiapi_err:
    ThreatIntelAPI = None              # type: ignore[assignment,misc]
    print(f"[TIAPI] Threat Intel API unavailable: {_tiapi_err}")

try:
    from .playbooks import PlaybookEngine
except ImportError as _pb_err:
    PlaybookEngine = None              # type: ignore[assignment,misc]
    print(f"[PB] Playbook engine unavailable: {_pb_err}")


def needs_feed_update(feeds_dir: Path) -> bool:
    """Return True if any feed is missing or older than 24 h."""
    from .feed_updater import FEEDS
    files = list(feeds_dir.glob("*.txt")) + list(feeds_dir.glob("*.csv"))
    # One can be missing if FlowState was closed during the first download.
    # Feeds that need a key don't count: the user may not have one.
    if any("{key}" not in f["url"] and not (feeds_dir / f["filename"]).exists() for f in FEEDS):
        return True
    threshold = time.time() - 86400
    return any(f.stat().st_mtime < threshold for f in files)


def copy_bundled_playbooks(playbooks_dir: Path) -> None:
    """Copy bundled default playbooks into playbooks_dir on first run."""
    if getattr(sys, "frozen", False):
        src = Path(sys._MEIPASS) / "playbooks"      # type: ignore[attr-defined]
    else:
        src = Path(__file__).parent.parent / "playbooks"
    if not src.exists():
        print(f"[PB] Bundled playbooks source not found: {src}")
        return
    for yml in src.glob("*.yml"):
        dest = playbooks_dir / yml.name
        if not dest.exists():
            shutil.copy2(yml, dest)
            print(f"[PB] Copied bundled playbook: {yml.name}")


class SoarService:
    def __init__(
        self,
        data_dir: Path,
        settings: Callable[[], dict],
        known_apps: "set[str]",
        add_alert: Callable[[dict], None],
    ) -> None:
        """
        settings   → the current settings, with the real keys
        known_apps → apps seen before, which are no news to the correlator
        add_alert  → shows an alert in the dashboard
        """
        self._settings = settings
        self._add_alert = add_alert
        self.incidents_path = data_dir / "incidents.json"

        # ── Threat Intel Engine ───────────────────────────────────────────
        # Loads blocklists from <data-dir>/feeds/ on startup.
        # ALERT-ONLY: never modifies firewall rules or blocks traffic.
        #
        # The engine and its per-IP result cache are always swapped together
        # under _ti_lock (see _reload_threat_intel); check_threats() snapshots
        # both under the same lock, so a reload never exposes a half-loaded
        # engine or clears the cache under a running poll.
        self._ti_lock = threading.Lock()          # guards the engine/cache pair
        self._ti_reload_lock = threading.Lock()   # serialises reloads
        self._feed_download_lock = threading.Lock()   # one download at a time
        self.feeds_dir: "Path | None" = None
        # Per-IP lookup cache: avoids re-checking the same remote IP every second.
        # Maps ip_str → ThreatMatch.to_dict() or None.
        self._threat_cache: dict[str, dict | None] = {}
        self.threat_intel: "ThreatIntelEngine | None" = None
        if ThreatIntelEngine:
            feeds_dir = data_dir / "feeds"
            feeds_dir.mkdir(parents=True, exist_ok=True)
            self.feeds_dir = feeds_dir
            self.threat_intel = ThreatIntelEngine(feeds_dir)
            # Start background feed update if feeds are missing or stale
            if needs_feed_update(feeds_dir):
                self.start_background_feed_update()

        # IPs for which we have already raised a threat alert this session
        # (prevents duplicate alerts flooding the feed).
        self._alerted_threat_ips: set[str] = set()

        # ── Incident Correlator ───────────────────────────────────────
        # Groups raw events into higher-level incidents using 5 rules.
        # ALERT-ONLY: never blocks traffic or executes system commands.
        self.correlator: "IncidentCorrelator | None" = None
        if IncidentCorrelator:
            self.correlator = IncidentCorrelator(known_processes=known_apps)

        # ── Response Engine ───────────────────────────────────────────
        # Executes confirmed one-click actions (block IP, kill process…).
        # Nothing runs without confirm=True from the dashboard.
        self.responder: "ResponseEngine | None" = None
        if ResponseEngine:
            self.responder = ResponseEngine(data_dir)

        # ── External Threat Intel API ─────────────────────────────────
        # VirusTotal + AbuseIPDB lookups with SQLite caching.
        # Keys loaded from settings; lookups run on demand or auto.
        self.ti_api: "ThreatIntelAPI | None" = None
        if ThreatIntelAPI:
            ti_cfg = settings().get("threat_intel", {})
            self.ti_api = ThreatIntelAPI(
                data_dir       = data_dir,
                vt_key         = ti_cfg.get("virustotal_api_key", ""),
                ab_key         = ti_cfg.get("abuseipdb_api_key",  ""),
                cache_ttl_hours= float(ti_cfg.get("cache_ttl_hours", 24)),
            )
            print("[TIAPI] Threat Intel API engine ready")

        # IPs auto-looked-up this session (avoids redundant auto-lookups)
        self._auto_looked_up: set[str] = set()

        # ── Playbook Engine ───────────────────────────────────────────
        # Evaluates YAML playbooks against each poll snapshot.
        # ALERT-ONLY: never executes actions automatically.
        self.playbook_engine: "PlaybookEngine | None" = None
        if PlaybookEngine:
            playbooks_dir = data_dir / "playbooks"
            playbooks_dir.mkdir(parents=True, exist_ok=True)
            if not any(playbooks_dir.glob("*.yml")):
                copy_bundled_playbooks(playbooks_dir)
            self.playbook_engine = PlaybookEngine(playbooks_dir)
            print(f"[PB] Playbook engine ready — {len(self.playbook_engine.playbooks)} playbook(s)")

        self._saved_incidents = ""
        self._load_incidents()

    # ── Threat feeds ──────────────────────────────────────────────────

    def _reload_threat_intel(self) -> None:
        """
        Build a fresh ThreatIntelEngine from disk, then swap it in together
        with an empty result cache. The old engine keeps serving lookups
        until the swap, so there is never a half-loaded window.
        """
        if self.feeds_dir is None or ThreatIntelEngine is None:
            return
        with self._ti_reload_lock:
            new_engine = ThreatIntelEngine(self.feeds_dir)
            with self._ti_lock:
                self.threat_intel = new_engine
                self._threat_cache = {}

    def _download_feeds(self) -> dict[str, dict]:
        """Download every feed, reload the engine, and return per-feed results."""
        from .feed_updater import update_all_feeds
        with self._feed_download_lock:
            results = update_all_feeds(
                self.feeds_dir, verbose=True,
                urlhaus_key=self._settings()["threat_intel"]["urlhaus_auth_key"],
            )
            self._reload_threat_intel()
        return results

    def _background_feed_update(self) -> None:
        """Download threat feeds in a background thread; reload engine when done."""
        try:
            print("[FEEDS] Starting background feed update...")
            self._download_feeds()
            print("[FEEDS] Threat intel engine reloaded after background update")
        except Exception as exc:
            print(f"[FEEDS] Background update failed: {exc}")

    def start_background_feed_update(self) -> None:
        threading.Thread(target=self._background_feed_update, daemon=True,
                         name="feed-updater").start()

    def refresh_feeds(self) -> dict:
        """Download the latest threat feeds, reload them, and return the result."""
        if not self.threat_intel:
            return {"type": "action_result", "action": "refresh_feeds",
                    "success": False, "error": "Threat intel engine not loaded."}
        try:
            results = self._download_feeds()
            updated = sum(1 for r in results.values() if r["ok"])
            problems = "; ".join(
                f"{name}: {r['message']}" for name, r in results.items() if not r["ok"]
            )
            if not updated:
                return {"type": "action_result", "action": "refresh_feeds",
                        "success": False, "error": f"No feeds updated. {problems}"}
            total = self.threat_intel.stats()["total_indicators"]
            details = f"Updated {updated} of {len(results)} feeds ({total:,} indicators)."
            if problems:
                details += f" Not updated — {problems}"
            return {"type": "action_result", "action": "refresh_feeds",
                    "success": True, "details": details}
        except Exception as e:
            return {"type": "action_result", "action": "refresh_feeds",
                    "success": False, "error": str(e)}

    def settings_changed(self, new_urlhaus_key: bool) -> None:
        """Pass new settings on to the engines."""
        # Reload feed data with a fresh engine and empty threat cache
        # (atomic swap — safe while poll() is running)
        if self.threat_intel:
            self._reload_threat_intel()
        # Refresh external API keys and clear session memo
        if self.ti_api:
            ti = self._settings().get("threat_intel", {})
            self.ti_api.update_keys(
                vt_key         = ti.get("virustotal_api_key", ""),
                ab_key         = ti.get("abuseipdb_api_key",  ""),
                cache_ttl_hours= float(ti.get("cache_ttl_hours", 24)),
            )
            self._auto_looked_up.clear()
        # A new URLhaus key unlocks that feed: fetch it straight away
        if self.feeds_dir is not None and new_urlhaus_key:
            self.start_background_feed_update()

    # ── Incidents across restarts ─────────────────────────────────────

    def _incident_sources(self) -> dict:
        sources = {"correlator": self.correlator, "playbooks": self.playbook_engine}
        return {name: engine for name, engine in sources.items() if engine}

    def _load_incidents(self) -> None:
        try:
            saved = json.loads(self.incidents_path.read_text(encoding="utf-8"))
            for name, engine in self._incident_sources().items():
                engine.import_incidents(saved.get(name, []))
        except FileNotFoundError:
            pass
        except Exception as exc:
            print(f"[SOAR] Could not restore incidents: {exc}")

    def save_incidents(self) -> None:
        """Write incidents to disk if they changed."""
        data = json.dumps({name: engine.export_incidents()
                           for name, engine in self._incident_sources().items()})
        if data == self._saved_incidents:
            return
        try:
            tmp = self.incidents_path.with_suffix(".json.tmp")
            tmp.write_text(data, encoding="utf-8")
            tmp.replace(self.incidents_path)
            self._saved_incidents = data
        except OSError as exc:
            print(f"[SOAR] Could not save incidents: {exc}")

    # ── Steps of a poll ───────────────────────────────────────────────

    def blocked_apps(self) -> "set[str]":
        return set(self.responder.get_blocked_apps()) if self.responder else set()

    def check_threats(self, connections: "list[dict]") -> "tuple[list[dict], list[dict]]":
        """
        Look up the remote IP of every connection in the loaded blocklists and
        mark the connections that match. Returns (threat hits, new alerts).

        Results are cached per IP until the feeds are reloaded. An alert is
        emitted the first time each threat IP is seen.

        ALERT-ONLY: this only reads data. It does not block or execute anything.
        """
        threat_hits: list[dict] = []
        new_alerts: list[dict] = []
        # Snapshot the engine/cache pair so a concurrent reload (feed update,
        # settings save, refresh_feeds) cannot swap or clear it mid-loop.
        with self._ti_lock:
            ti_engine, threat_cache = self.threat_intel, self._threat_cache
        if ti_engine:
            for conn in connections:
                ip = conn.get("remote", "")
                if not ip or ip == "N/A":
                    continue
                # Cache miss: run the lookup (expensive only on first encounter)
                if ip in threat_cache:
                    threat = threat_cache[ip]
                else:
                    threat = ti_engine.check_connection(conn)
                    threat_cache[ip] = threat
                if threat:
                    # Annotate the connection dict so the dashboard can badge it
                    conn["threat"] = threat
                    threat_hits.append({
                        **threat,
                        "app":      conn.get("app", "unknown"),
                        "host":     conn.get("host", ip),
                        "port":     conn.get("port", 0),
                        "protocol": conn.get("protocol", ""),
                    })
                    # Emit one alert per unique threat IP per session
                    if ip not in self._alerted_threat_ips:
                        self._alerted_threat_ips.add(ip)
                        feed_name = threat.get("feed", "unknown feed")
                        category  = threat.get("category", "")
                        sev_label = threat.get("severity", "high")
                        new_alerts.append({
                            "time":     datetime.now().strftime("%H:%M:%S"),
                            "type":     "threat_intel",
                            "message":  (
                                f"Threat detected: {conn.get('app', 'unknown')} "
                                f"→ {conn.get('host', ip)} "
                                f"[{feed_name}] ({category})"
                            ),
                            "severity": "danger" if sev_label == "high" else "warning",
                        })
                        print(
                            f"[TI] ⚠  {conn.get('app','?')} → {conn.get('host', ip)} "
                            f"({ip})  [{feed_name}]"
                        )
        return threat_hits, new_alerts

    def attach_lookups(self, connections: "list[dict]") -> None:
        """
        For any IP that has already been looked up (manually or auto), attach
        the cached result to the connection dict so the dashboard can show the
        TI panel inline without a new request.
        """
        if self.ti_api:
            for conn in connections:
                ip = conn.get("remote", "")
                if not ip or ip in ("N/A", "", "0.0.0.0"):
                    continue
                cached = self.ti_api.get_cached(ip)
                if cached is not None:
                    conn["threat_intel"] = cached

    def auto_lookup(self, threat_hits: "list[dict]") -> None:
        """
        If auto_lookup_flagged is enabled and an API is configured, queue a
        lookup for any newly-flagged IP (once per session).
        """
        ti_cfg = self._settings().get("threat_intel", {})
        if (
            self.ti_api
            and self.ti_api.is_available()
            and ti_cfg.get("auto_lookup_flagged", True)
        ):
            for hit in threat_hits:
                ip = hit.get("ip", "")
                if ip and ip not in self._auto_looked_up:
                    self._auto_looked_up.add(ip)
                    # Run in a thread so we don't block the event loop.
                    # We fire-and-forget here; result lands in the memo
                    # cache and will appear on the next poll.
                    threading.Thread(
                        target=self.ti_api.lookup,
                        args=(ip,),
                        daemon=True,
                        name=f"ti-auto-{ip}",
                    ).start()

    def correlate(self, connections: "list[dict]", apps: "list[dict]", threats: "list[dict]",
                  new_app_names: "set[str]", timestamp: float) -> "list[dict]":
        """
        Group raw events into incidents: first by the correlation rules, then
        by the playbooks, which also see the correlator's incidents.

        ALERT-ONLY: no system commands are ever executed.
        """
        incidents: list[dict] = []
        if self.correlator:
            incidents = self.correlator.correlate(
                connections=connections,
                apps=apps,
                threats=threats,
                new_app_names=new_app_names,
                timestamp=timestamp,
            )

        playbook_incidents: list[dict] = []
        if self.playbook_engine:
            playbook_incidents = self.playbook_engine.run(
                connections          = connections,
                apps                 = apps,
                threats              = threats,
                correlator_incidents = incidents,
            )

        return incidents + playbook_incidents

    def frame_fields(self, threats: "list[dict]", incidents: "list[dict]",
                     blocked_apps: "set[str]") -> dict:
        """The SOAR part of a poll frame."""
        return {
            "threats":      threats,
            "threat_count": len(threats),
            "soar_stats":   (
                self.threat_intel.stats()
                if self.threat_intel else
                {"total_indicators": 0, "feeds": [], "loaded_at": None}
            ),
            "incidents":      incidents,
            "incident_count": sum(
                1 for i in incidents if i.get("status") == "OPEN"
            ),
            "audit_log":   self.responder.get_audit_log()   if self.responder else [],
            "blocklist":   self.responder.get_blocklist()   if self.responder else [],
            "blocked_ips": self.responder.get_blocked_ips() if self.responder else [],
            # Listed separately from apps: a blocked app soon has no connections
            # and drops out of that list, but must stay unblockable.
            "blocked_apps": sorted(blocked_apps),
            "undo_stack":  self.responder.get_undo_stack()  if self.responder else [],
            # playbooks : list of loaded playbook metadata dicts
            "playbooks":   (
                self.playbook_engine.get_playbooks_list()
                if self.playbook_engine else []
            ),
            "playbook_activity": (
                self.playbook_engine.get_activity_log(50)
                if self.playbook_engine else []
            ),
        }

    # ── Response actions ──────────────────────────────────────────────

    def execute_response(self, cmd: dict) -> dict:
        """Run a response action; raise an alert only if an app was really blocked."""
        result = self.responder.execute(cmd)
        if result.get("success") and result.get("action") == "block_app":
            self._add_alert({
                "time": datetime.now().strftime("%H:%M:%S"),
                "type": "blocked",
                "message": f"Blocked {result['target']} from network access",
                "severity": "danger",
            })
        return result
