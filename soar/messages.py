"""
Answers the SOAR messages of the dashboard: incidents, feeds, lookups,
playbooks and response actions.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

import websockets

if TYPE_CHECKING:
    from .service import SoarService

try:
    from .responder import RESPONSE_ACTIONS
except ImportError:             # reported by service.py
    RESPONSE_ACTIONS = frozenset()     # type: ignore[assignment]


async def handle(soar: SoarService, websocket, cmd: dict) -> None:
    """Handle one message. Unknown actions are ignored."""
    action = cmd.get("action", "")

    # ── Incident status ─────────────────────────────────────
    if action == "acknowledge_incident":
        inc_id = cmd.get("id", "")
        if soar.correlator:
            soar.correlator.acknowledge(inc_id)
        if soar.playbook_engine:
            soar.playbook_engine.acknowledge(inc_id)
        soar.save_incidents()

    elif action == "resolve_incident":
        inc_id = cmd.get("id", "")
        if soar.correlator:
            soar.correlator.resolve(inc_id)
        if soar.playbook_engine:
            soar.playbook_engine.resolve(inc_id)
        soar.save_incidents()

    elif action == "refresh_feeds":
        # Downloads take several seconds: don't hold up other commands
        async def _do_refresh():
            result = await asyncio.to_thread(soar.refresh_feeds)
            try:
                await websocket.send(json.dumps(result))
            except websockets.exceptions.ConnectionClosed:
                pass
        asyncio.ensure_future(_do_refresh())

    # ── Manual IP lookup ───────────────────────────
    elif action == "lookup_ip":
        ip = cmd.get("ip", "").strip()
        if ip and soar.ti_api:
            async def _do_lookup(ip=ip):
                try:
                    result = await asyncio.to_thread(
                        soar.ti_api.lookup, ip
                    )
                    await websocket.send(json.dumps({
                        "type":   "threat_intel_result",
                        "ip":     ip,
                        "result": result,
                    }))
                except Exception as exc:
                    await websocket.send(json.dumps({
                        "type":   "threat_intel_result",
                        "ip":     ip,
                        "result": {"ip": ip, "error": str(exc)},
                    }))
            asyncio.ensure_future(_do_lookup())
        else:
            await websocket.send(json.dumps({
                "type":   "threat_intel_result",
                "ip":     ip,
                "result": {
                    "ip":    ip,
                    "error": (
                        "No API keys configured — add VirusTotal or AbuseIPDB "
                        "keys in the Settings of FlowState-SOAR."
                    ),
                },
            }))

    # ── Playbook toggle ────────────────────────────
    elif action == "toggle_playbook":
        name    = cmd.get("name", "")
        enabled = bool(cmd.get("enabled", True))
        if soar.playbook_engine and name:
            result = await asyncio.to_thread(soar.playbook_engine.set_enabled, name, enabled)
            await websocket.send(json.dumps({
                "type":    "action_result",
                "action":  "toggle_playbook",
                **result,
            }))

    # ── Playbook dry run ───────────────────────────
    elif action == "dry_run_playbook":
        name = cmd.get("name") or None
        if soar.playbook_engine:
            results = await asyncio.to_thread(
                soar.playbook_engine.dry_run, name
            )
            await websocket.send(json.dumps({
                "type":    "dry_run_result",
                "name":    name,
                "results": results,
            }))
        else:
            await websocket.send(json.dumps({
                "type":    "dry_run_result",
                "name":    name,
                "results": [],
                "error":   "Playbook engine not loaded",
            }))

    # ── Save playbook YAML ─────────────────────────
    elif action == "save_playbook":
        if not cmd.get("confirm"):
            await websocket.send(json.dumps({
                "type":    "action_result",
                "action":  "save_playbook",
                "success": False,
                "error":   "requires_confirm",
            }))
        elif soar.playbook_engine:
            result = await asyncio.to_thread(
                soar.playbook_engine.save_playbook_yaml,
                cmd.get("yaml", ""),
                cmd.get("filename", ""),
            )
            await websocket.send(json.dumps({
                "type":    "action_result",
                "action":  "save_playbook",
                **result,
            }))

    # ── Delete playbook ────────────────────────────
    elif action == "delete_playbook":
        if not cmd.get("confirm"):
            await websocket.send(json.dumps({
                "type":    "action_result",
                "action":  "delete_playbook",
                "success": False,
                "error":   "requires_confirm",
            }))
        elif soar.playbook_engine:
            result = await asyncio.to_thread(
                soar.playbook_engine.delete_playbook,
                cmd.get("name", ""),
            )
            await websocket.send(json.dumps({
                "type":    "action_result",
                "action":  "delete_playbook",
                **result,
            }))

    # ── Reload all playbooks ───────────────────────
    elif action == "reload_playbooks":
        if soar.playbook_engine:
            await asyncio.to_thread(soar.playbook_engine.reload)
            await websocket.send(json.dumps({
                "type":    "action_result",
                "action":  "reload_playbooks",
                "success": True,
                "details": f"{len(soar.playbook_engine.playbooks)} playbook(s) loaded",
            }))

    # ── Response actions (require confirm=True) ─────────────
    # Each action is run in a thread to avoid blocking the
    # event loop during subprocess calls (netsh / taskkill).
    elif action in RESPONSE_ACTIONS and soar.responder:
        result = await asyncio.to_thread(soar.execute_response, cmd)
        await websocket.send(json.dumps(result))
