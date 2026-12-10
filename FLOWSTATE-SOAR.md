# FlowState-SOAR: move plan

Moves the existing SOAR features into their own module next to FlowState-NET.
**Restructure only:** no new features, no behaviour changes. Written in Phase 0 (10 Dec 2026)
from the code on disk, version 1.4.0, and kept up to date since. **All phases are done.** Progress is in [PROGRESS.md](PROGRESS.md).

## 1. What existed before the move

The brief's list checks out, with these additions:

- The backend file is `flowstate_backend.py`, not `netwatch_backend_win.py`.
- AbuseIPDB lookups exist next to VirusTotal, and URLhaus needs its own key.
- Response actions also include blocking whole apps, a blocklist, and undo.
- The shared look already exists, but inside `dashboard/src/net/`.

### Backend: already in the `soar/` package (no move needed)

| File | Job |
|---|---|
| `models.py` | `ThreatMatch`, `FeedInfo` |
| `threat_intel.py` | Loads the feeds, checks addresses |
| `feed_updater.py` | Downloads the feeds; also a command-line tool |
| `threat_intel_api.py` | VirusTotal and AbuseIPDB lookups, cached in `history.db` |
| `correlator.py` | The 5 correlation rules, incidents |
| `playbooks.py` | Playbook engine |
| `responder.py` | Block/unblock IP and app, kill, snapshot, blocklist, undo, audit log |

### Backend: SOAR code that was inside `flowstate_backend.py`

Moved in Phase 1. The line numbers are those of version 1.4.0.

| What | Where (line) |
|---|---|
| Optional imports of the engines | 88–132 |
| `_needs_feed_update`, `_copy_bundled_playbooks` | 718–746 |
| Creating the engines in `NetworkMonitor.__init__` | 795–873 |
| Reloading and downloading feeds | 917–962 |
| Saving and restoring incidents | 1047–1076 |
| `poll()`: threat matching and its alerts | 1277–1329 |
| `poll()`: attaching lookups, automatic lookups | 1363–1398 |
| `poll()`: correlator and playbooks | 1400–1434 |
| `poll()`: SOAR fields of the frame | 1451–1481 |
| Settings: new keys reach the engines | 1535–1551 |
| `refresh_feeds`, `execute_response` | 1559–1597 |
| Message handling in `ws_handler` | 1648–1662, 1693–1827 |

### Frontend

| Screen or part | File | Today |
|---|---|---|
| Alerts | `tabs/AlertsTab.jsx` | SOAR group |
| Incidents, with rule names | `tabs/IncidentsTab.jsx` | SOAR group |
| Playbooks, editor | `tabs/PlaybooksTab.jsx`, `components/PlaybookEditor.jsx` | SOAR group |
| Audit log, undo | `tabs/AuditTab.jsx` | SOAR group |
| API keys, threat feeds | two sections of `tabs/SettingsTab.jsx` | Settings |
| IP blocks, blocklist | lower part of `tabs/FirewallTab.jsx` | Monitor group |
| App blocking | upper part of `tabs/FirewallTab.jsx` | Monitor group |
| Threat badge, lookup button, lookup panel | `components/ThreatBadge.jsx`, `LookupBtn.jsx`, `ThreatIntelPanel.jsx` | Used by Connections |

## 2. Messages (all stay exactly as they are)

**Requests:** `acknowledge_incident`, `resolve_incident`, `refresh_feeds`, `lookup_ip`, `toggle_playbook`,
`dry_run_playbook`, `save_playbook`, `delete_playbook`, `reload_playbooks`, and the response actions
`block_ip`, `unblock_ip`, `block_app`, `unblock_app`, `kill_process`, `add_blocklist`, `remove_blocklist`,
`capture_snapshot`, `undo_action`. Keys are read and saved with the general `get_settings` and `save_settings`.

**Replies:** `action_result`, `threat_intel_result`, `dry_run_result`, `settings_response` (keys masked).

**Fields of every poll frame:** `alerts`, `threats`, `threat_count`, `soar_stats`, `incidents`, `incident_count`,
`audit_log`, `blocklist`, `blocked_ips`, `blocked_apps`, `undo_stack`, `playbooks`, `playbook_activity`.
Connections also carry `threat` and `threat_intel`.

## 3. Data (nothing moves)

In `%APPDATA%\com.coerie.flowstate` when installed, or `data/` when run from source:

| Path | Contents |
|---|---|
| `feeds/` | Downloaded threat lists. **This is the folder the app reads** |
| `playbooks/` | The user's playbooks, copied from the bundled four on first run |
| `incidents.json` | Incidents |
| `audit.log`, `blocklist.txt`, `blocked_apps.json`, `snapshots/` | Response actions |
| `history.db` | Tables `alerts` and `threat_cache`, next to the traffic history |
| `settings.json` | Sections `threat_intel` (keys) and `alerts` |

**Bundled in the sidecar:** the `soar/` folder, including `soar/feeds/`, and `playbooks/` with the four starter files.

## 4. Target

### Backend

```
soar/
  service.py      new: SoarService. The code listed above, moved out of NetworkMonitor
  messages.py     new: the SOAR branches of ws_handler, moved
  (the seven existing files: unchanged)
flowstate_backend.py   creates a SoarService and calls it from poll()
```

It mirrors `flownet/service.py`. `poll()` keeps its order, because the order matters:

1. match threats → 2. bandwidth alerts → 3. store alerts → 4. attach lookups →
5. leave out NET's own port scan → 6. correlator → 7. playbooks

The alert list itself stays in `NetworkMonitor`: "new app" and "bandwidth" alerts come from there, not from SOAR.

`playbooks/` stays where it is. Moving it to `soar/playbooks/` would clash with the module `soar/playbooks.py`.

### Frontend: files that moved (Phase 2, done)

| From `dashboard/src/` | To `dashboard/src/` |
|---|---|
| `net/theme.js` | `shell/theme.js` (`NET_VARS` is now `SHELL_VARS`) |
| `net/format.js` | `shell/format.js` |
| `net/net.css` | `shell/shell.css` (class names unchanged) |
| `net/components/Controls.jsx`, `Dialog.jsx`, `Icon.jsx`, `LineChart.jsx` | `shell/`, same names |
| `net/components/ui.jsx` | `shell/ui.jsx` (`NetPanel` is now `Panel`) |
| `net/components/Shell.jsx` | split: frame and numbered menu to `shell/Shell.jsx`; NET's status strip and core engine stay |

New: `soar/SoarApp.jsx`, `soar/components/SoarStrip.jsx`, `soar/components/parts.jsx`.
`components/ViewSwitch.jsx` has a third button. The socket and all state stay in `App.jsx`, as for NET.

The screens were carried over into new files in Phase 2; the originals were removed in Phase 3:

| Original | New | Original in Phase 3 |
|---|---|---|
| `tabs/AlertsTab.jsx` | `soar/pages/Alerts.jsx` | deleted |
| `tabs/IncidentsTab.jsx` | `soar/pages/CorrelationRules.jsx` | deleted |
| `tabs/PlaybooksTab.jsx` | `soar/pages/Playbooks.jsx` | deleted |
| `components/PlaybookEditor.jsx` | `soar/components/PlaybookEditor.jsx` | deleted |
| `tabs/AuditTab.jsx` | `soar/pages/ResponseActions.jsx` | deleted |
| `tabs/FirewallTab.jsx`, IP blocks and blocklist | `soar/pages/ResponseActions.jsx` | that part removed |
| `tabs/SettingsTab.jsx`, feeds | `soar/pages/ThreatIntel.jsx` | that part removed |
| `tabs/SettingsTab.jsx`, API keys | `soar/pages/Settings.jsx` | that part removed |

Links to the new module: **SOAR ALERTS** in the FlowState menu (alerts), the Firewall tab (Response Actions) and
FlowState's Settings (API keys, threat feeds). They use `openSoar(page)` in `App.jsx`.

**Stay where they are**, because FlowState's Connections tab uses them: `ThreatBadge`, `LookupBtn`, `ThreatIntelPanel`.

### Screens

| Nav | Shows |
|---|---|
| 01 Alerts | The alert list |
| 02 Correlation Rules | The five rules by name, and the incidents they created (decision A) |
| 03 Playbooks | Library, editor, dry run, activity |
| 04 Response Actions | Audit log, undo, IP blocks, blocklist |
| 05 Threat Intel | Feeds, indicator counts, update button |
| 06 Settings | API keys |

### Status strip

| Field | Source, already in today's messages |
|---|---|
| Feeds last updated | oldest `soar_stats.feeds[].last_updated` |
| Active alerts | decision C |
| Playbooks enabled | `playbooks[].enabled`, as "3 of 4" |
| VirusTotal | "KEY SET" or "NOT SET". The page only ever receives a masked key, and the strip won't show even that |

## 5. How "no behaviour change" is proven (Phase 1)

Before anything moves, a test records today's behaviour with a fixed script of traffic:
threat hits, all five rules, all four playbooks, acknowledge and resolve, a restart in between, and every
message above with its reply. Windows commands are faked, so nothing is really blocked or killed.
The recording is saved as `tests/soar_baseline.json`. After the move the same script must give the
**same recording**: `tests/test_soar_unchanged.py` checks it. The existing 79 tests must pass too; only the places they hook into may change.

Then the user checks the real thing: same playbooks load, and a block and an undo work.

## 6. Packaging

- `build_backend.bat` already bundles `soar` and `playbooks`. New Python files in `soar/` are included automatically.
- Checked in Phase 3: the new sidecar has every file and module of the previous one, plus `service.py` and `messages.py`.

## 7. Found on the way, deliberately not changed

These are existing quirks. Fixing them would change behaviour, so they wait for a separate decision.

1. ~~Switching a playbook on or off isn't saved.~~ Fixed on 10 Dec 2026: it is saved in the `enabled:` line of the playbook's file.
2. **A playbook's VirusTotal/AbuseIPDB switches do nothing.** Addresses are collected but never looked up. Lookups run only for threat-flagged addresses (a general setting) or by hand.
3. **The README says you can drop in your own feed files.** The code only loads its four known feeds.
4. **The bundled `soar/feeds/` files are never read by the app.** They date from April; the app downloads its own. They add 2.7 MB before compression.
5. The sidecar also contains old compiled leftovers in `soar/__pycache__`, from modules deleted in the past.

## 8. Decisions

All four recommendations were accepted on 10 Dec 2026.

- **A. Where do incidents go?** The new nav has no Incidents page. Recommended: under 02 Correlation Rules, since the rules create them.
- **B. The Firewall tab.** Recommended: IP blocks and the blocklist move to 04 Response Actions; blocking apps stays in FlowState's Firewall tab next to the app list.
- **C. What counts as "active alerts"?** Alerts can't be closed, incidents can. Recommended: the number of **open incidents**, which is what the red SOAR badge shows today.
- **D. Alert thresholds in Settings** (bandwidth limit and poll interval). Recommended: stay in FlowState's Settings, because the poll interval affects the whole app.
