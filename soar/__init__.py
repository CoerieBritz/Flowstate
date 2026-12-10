"""
FlowState-SOAR: threat feeds, alert correlation, playbooks and response actions.

Nothing is blocked or stopped automatically. Response actions only run after
the user confirms them in the dashboard.

Package layout:
    service.py           SoarService: runs the engines below for FlowState
    messages.py          Answers the SOAR messages of the dashboard
    models.py            Data classes (ThreatMatch, FeedInfo)
    threat_intel.py      Loads the feeds and checks addresses against them
    feed_updater.py      Downloads the feeds
    threat_intel_api.py  VirusTotal and AbuseIPDB lookups
    correlator.py        The five correlation rules, and their incidents
    playbooks.py         YAML playbooks; the bundled ones are in ../playbooks
    responder.py         Block, kill, snapshot, blocklist, undo, audit log
"""

from .models import ThreatMatch, FeedInfo
from .threat_intel import ThreatIntelEngine

__all__ = ["ThreatMatch", "FeedInfo", "ThreatIntelEngine"]
