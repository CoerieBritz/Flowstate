<img width="1900" height="998" alt="image" src="https://github.com/user-attachments/assets/933003ca-eca1-4872-bc9c-a5c3d63ab4b9" /><p align="center">
  <img src="dashboard/app-icon.png" width="120" alt="FlowState logo">
</p>

<h1 align="center">FlowState</h1>

<p align="center">
  <b>Open-source, self-hosted network monitor for Windows with built-in SOAR.</b><br>
  See every connection leaving your machine, match it against threat intel, and respond — all locally.<br>
  No cloud. No subscriptions. No telemetry.
</p>

<p align="center">
  <a href="https://github.com/CoerieBritz/flowstate/releases/latest"><b>⬇ Download the latest release</b></a>
</p>

---

## Download & Install

1. Go to the [latest release](https://github.com/CoerieBritz/flowstate/releases/latest) and download the file ending in `_x64-setup.exe`.
2. Run the installer. Windows SmartScreen may warn because the installer isn't code-signed yet — click **More info → Run anyway**.
3. Launch **FlowState** from the Start menu. It asks for Administrator rights, which it needs to see which process owns each connection.

**Requirements:** Windows 10 or 11 (64-bit). Nothing else — the backend is bundled.

---

## Features

The switch at the top right changes between three views.

### FlowState
| Tab | What it does |
|-----|--------------|
| **Traffic** | Live download/upload chart, top apps by bandwidth, session totals, global connection map |
| **Analytics** | Sankey flow (process → host → port), bandwidth treemap, top talkers |
| **History** | Traffic per app for up to 30 days, and the addresses and countries each app contacted |
| **Firewall** | Block whole apps with Windows Firewall rules, or stop a process |
| **Map** | Force-directed topology of your machine, gateway, LAN devices and remote hosts |
| **Connections** | Every active connection with process, host, port, status, threat score, and one-click Block IP / Kill Process / Snapshot |

**Settings** (gear icon): bandwidth alert limit, poll interval, display limits.

### FlowState-NET
| Page | What it does |
|------|--------------|
| **Topology** | Map and list of the devices on your network, with a warning for new ones |
| **Ping / Traceroute** | Latency, jitter and packet loss over time; the route to a host |
| **Port scan** | TCP connect scan of your own network, plus this PC's open connections |
| **Traffic monitor** | Throughput and traffic distribution |
| **Packet capture** | Needs [Npcap](https://npcap.com/), which you install yourself |

### FlowState-SOAR
| Page | What it does |
|------|--------------|
| **Alerts** | Live alert feed — new processes, bandwidth spikes, threat feed matches |
| **Correlation Rules** | The built-in rules, and the incidents they and the playbooks created, with severity, status and recommended actions |
| **Playbooks** | YAML automation — create, edit, enable/disable and dry-run playbooks in the app |
| **Response Actions** | Record of every response action with undo, blocked IPs, persistent blocklist |
| **Threat Intel** | Loaded threat feeds and a button to update them |
| **Settings** | API keys |

### Threat intelligence
- Local blocklist feeds: [Feodo Tracker](https://feodotracker.abuse.ch/), [URLhaus](https://urlhaus.abuse.ch/), [Spamhaus DROP/EDROP](https://www.spamhaus.org/drop/), [Emerging Threats](https://rules.emergingthreats.net/) — downloaded automatically on first run
- Optional live enrichment with **VirusTotal** and **AbuseIPDB** (bring your own free API keys)
- Lookups cached locally in SQLite

### Correlation rules
| Rule | Detects |
|------|---------|
| R1 | One process connecting to the same destination again and again, on an unusual port |
| R2 | One process connecting to several flagged destinations |
| R3 | Two or more processes contacting the same flagged destination |
| R4 | Process exceeding 2× its 1-hour bandwidth average |
| R5 | First outbound connection from a process |

### Response actions
All actions are **alert-only by default** and need your confirmation:
- Block IP (Windows Firewall rule) — refuses private, loopback and gateway addresses
- Block app (Windows Firewall rules for that program) — needs Administrator rights
- Kill process — refuses critical Windows processes and FlowState itself
- Capture connection snapshot to JSON
- Add to persistent blocklist, with undo

### Security
- The dashboard ↔ backend WebSocket is bound to `localhost`, requires a per-launch token, and rejects unknown origins
- API keys are stored locally and never sent back to the UI in plain text

---

## Known limitations

- **Without Administrator rights, per-app bandwidth is an estimate.** The app says so. With them, real traffic is measured per process (Windows ETW).
- **Windows only.** Linux/macOS are not supported yet.
- **Alerts can be noisy** on a busy machine — tune thresholds in Settings.

---

## Configuration

### API keys (optional)
Add them in **FlowState-SOAR → Settings**. Without them, local threat feed matching still works.

| Service | Free tier | Sign up |
|---------|-----------|---------|
| VirusTotal | 4 req/min, 500/day | [virustotal.com](https://www.virustotal.com/gui/join-us) |
| AbuseIPDB | 1,000 checks/day | [abuseipdb.com](https://www.abuseipdb.com/register) |
| URLhaus | Free Auth-Key, needed for the URLhaus feed | [auth.abuse.ch](https://auth.abuse.ch/) |

### Playbooks
Edit them in **FlowState-SOAR → Playbooks**, or as YAML files in the `playbooks` folder of the data directory:

```yaml
name: my_custom_playbook
display_name: My Custom Playbook
description: Triggers when a process connects to a flagged destination.
enabled: true

trigger:
  type: threat_flagged   # threat_flagged | bandwidth_spike | new_process | port_scan
  min_severity: medium   # low | medium | high

enrichment:
  virustotal: true
  abuseipdb: true

incident:
  severity: HIGH         # LOW | MEDIUM | HIGH | CRITICAL
  recommended_actions:
    - Review VirusTotal results for the destination IP
    - Kill the process if it cannot be explained
```

### Where your data lives
Installed app: `%APPDATA%\com.coerie.flowstate\`

| Path | Contents |
|------|----------|
| `history.db` | Traffic history (30 days), known apps, alerts, threat cache |
| `network.db` | Devices found on your network |
| `incidents.json` | Incidents |
| `settings.json` | Settings and API keys |
| `feeds\` | Downloaded threat feeds |
| `geo\` | Country database, [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0) |
| `playbooks\` | Your playbooks |
| `snapshots\` | Captured connection snapshots |
| `audit.log` | Response action log |
| `flowstate.log` | App and backend log — check this first if something breaks |

Nothing about your traffic leaves your machine, except the addresses you look up with VirusTotal or AbuseIPDB (with your own keys; addresses on a threat feed are looked up automatically) and normal DNS queries for host names. FlowState downloads its threat feeds and country database.

---

## Build from source

**Prerequisites:** Python 3.12+, Node.js 18+, Rust ([rustup.rs](https://rustup.rs/)), Windows.

```bash
git clone https://github.com/CoerieBritz/flowstate.git
cd flowstate
py -m pip install psutil websockets pyyaml pyinstaller
cd dashboard && npm install && cd ..
```

| Script | Does |
|--------|------|
| `build_backend.bat` | Compiles the Python backend into the Tauri sidecar |
| `build_dev.bat` | Runs the desktop app in dev mode (run `build_backend.bat` first) |
| `build_release.bat` | Builds the installer into `dashboard\src-tauri\target\release\bundle\nsis\` |

**Browser-only dev mode (no Tauri):**
1. As Administrator: `py flowstate_backend.py` — it puts the login token in `dashboard/.env.local`
2. `cd dashboard && npm run dev`, then open http://localhost:5173

**Tests:** `py -m unittest discover tests`

---

## Tech stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.12, psutil, websockets, SQLite |
| Frontend | React, Vite, D3, Recharts |
| Desktop | Tauri v2 (NSIS installer), PyInstaller sidecar |

---

## Contributing

Contributions welcome — especially:
- New threat feeds (`soar/threat_intel.py`) and correlation rules (`soar/correlator.py`)
- New playbook triggers (`soar/playbooks.py`)
- More tests (`tests/`)

Fork, create a branch, keep each PR to one feature or fix, and open a pull request.

---

## License

FlowState is **dual-licensed**:

- **Community edition — [AGPL-3.0](LICENSE).** Free to use, modify and share. If you run a modified version as a network service, you must publish your changes under the same licence.
- **Commercial licence** — for use in closed-source products or without AGPL obligations. Contact **waspcb@gmail.com**.
<img width="1900" height="998" alt="image" src="https://github.com/user-attachments/assets/6f5945ec-0859-4cbf-bfe3-88a70e28f5f2" />
<img width="1909" height="1011" alt="image" src="https://github.com/user-attachments/assets/17724888-1345-485c-bb2f-65ad2b74ccc3" />
<img width="1896" height="1021" alt="image" src="https://github.com/user-attachments/assets/7b6a824a-e413-436f-9399-f922c5da6a10" />

Copyright © 2026 Coerie Britz
