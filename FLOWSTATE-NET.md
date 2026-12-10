# FlowState-NET: design

Network tools and network enrichment inside the existing FlowState app.
Written in Phase 0 (10 Dec 2026) from the code as it is on disk. Progress is in [PROGRESS.md](PROGRESS.md).

## 1. What the codebase really looks like

The brief differs from the code in a few places. The code wins:

| Brief | Code today |
|---|---|
| `netwatch_backend_win.py` | `flowstate_backend.py` (renamed in November), plus `etw_traffic.py`, `history.py`, `geoip.py` and the `soar/` package |
| Backend has no login | Every client must first send `{"action":"auth","token":…}`, or it is closed with code 4401 |
| — | `tests/test_flowstate.py`, run with `py -m unittest discover tests` |

How data flows:

- `broadcast()` calls `monitor.poll()` once per interval and sends one large frame to every client. That frame has **no `type`** field.
- Everything else is a request (`action`) with a typed reply (`type`).
- `App.jsx` owns the socket and all state. Tabs are plain components.
- Theme values are in `lib/theme.js` (`T`, `PANEL`, `withAlpha`). Fonts (Rajdhani, JetBrains Mono) are bundled.
- Runtime data lives in `%APPDATA%\com.coerie.flowstate` when installed, or `data/` when run from source.

### Two traps for new code

1. **An unknown `type` crashes the dashboard.** `App.jsx` treats any message it doesn't recognise as a poll frame and runs `data.apps.map(...)`. (Since Phase 2 it ignores unknown types.) NET messages must be routed before that point, and only sent to clients that asked for them.
2. **`poll()` runs on the event loop**, and took 35 ms on average, 120 ms at worst, when measured. Pings and scans must run in their own threads, or their timings will be wrong and the dashboard will stall.

## 2. Where the module fits

**Frontend**

```
dashboard/src/
  App.jsx                  + top-level FlowState / FlowState-NET switch, + routes "net_*" messages
  net/
    NetApp.jsx             shell: status strip, left nav, page area, core engine
    useNet.js              NET state, requests and subscriptions over the existing socket
    demo.js                demo data, only used when DEMO is on
    theme.js               NET tokens, built on lib/theme.js
    components/            ui.jsx (NetPanel with angled corners, Tile, Notice, AdminNotice,
                           DataTable, BarList), Shell.jsx (StatusStrip, NetNav, CoreEngine),
                           panels.jsx, LineChart, TopologyMap, Icon, Controls
    pages/                 Topology, Ping, Traceroute, PortScan, Traffic, Capture, Settings
```

The socket stays in `App.jsx` and is shared, so switching views never reconnects. Magenta for upload is a NET token; FlowState keeps its violet.

**DEMO flag:** `VITE_NET_DEMO=1`, honoured only by the dev server (`import.meta.env.DEV`), with a permanent amber "DEMO DATA" badge. A release build cannot switch it on, and fails if any demo data ends up in it.

**Backend:** a new `flownet/` package. `flowstate_backend.py` gets only a few lines that hand `net_*` actions to it.

| File | Phase | Job |
|---|---|---|
| `flownet/service.py` | 3 | Handles `net_*` actions, subscriptions, running jobs and cancelling |
| `flownet/icmp.py` | 3 | Ping and traceroute through Windows' ICMP API (ctypes) |
| `flownet/interfaces.py` | 3 | Active adapter: name, IP, subnet, link speed, state |
| `flownet/discovery.py` | 4 | ARP requests, names, device inventory |
| `flownet/oui.py`, `flownet/data/oui.tsv.gz` | 4 | Offline MAC vendor lookup |
| `flownet/portscan.py` | 5 | TCP connect scan with limits and cancel |
| `flownet/connections.py` | 5 | Full connection table, including listeners |
| `flownet/counters.py` | 6 | Protocol packet counters |
| `flownet/capture.py` | 7 | Npcap capture (ctypes), `.pcap` export |
| `flownet/packets.py` | 7 | One-line packet summaries |

Device inventory goes in its own `network.db`, so scans never compete with `history.db` for locks. Devices are stored per network (identified by the gateway's MAC), so another Wi-Fi network doesn't mix with home.

## 3. WebSocket messages

All names start with `net_`. Existing messages don't change.

- Every request carries a `request` ID, and every reply repeats it.
- Long jobs reply with `net_job` updates until `state` is `done`, `cancelled` or `error`.
- Values that can't be measured are `null`, shown as "—". Never 0, never an estimate.

| Request (`action`) | Reply (`type`) | Phase |
|---|---|---|
| `net_subscribe` / `net_unsubscribe` `{topics}` | `net_status` about once a second: adapter, IP, link speed, connected, ping, loss, jitter, admin, Npcap | 3 |
| `net_ping_start` `{target, interval}` | `net_ping` per reply: rtt or timeout, running loss and jitter | 3 |
| `net_trace_start` `{target, max_hops}` | `net_trace`: all hops so far, after each hop | 3 |
| `net_echo` | `net_echo`, to time the backend's answer | 3 |
| `net_job_cancel` `{job}` | `net_job` with `state: "cancelled"` | 3 |
| `net_discover_start` `{sweep}` | `net_discover` with progress, and `net_devices` | 4 |
| `net_device_update` `{macs, name, known}`, `net_device_forget` `{mac}` | `net_devices` | 4 |
| `net_scan_plan` `{target, ports}` | `net_scan_plan`: what a scan would do, or why it isn't allowed. Scans nothing | 5 |
| `net_scan_start` `{target, ports, confirm}` | `net_scan`: progress and open ports | 5 |
| `net_connections_get` | `net_connections`: local, foreign, service, state, TX/RX, process | 5 |
| subscribe topic `traffic` | `net_traffic` once a second: adapter, down, up, and `protocols` in `unit` packets or bytes over the last minute | 6 |
| `net_capture_start` `{filter}`, stopped with `net_job_cancel` | `net_capture`: counts and packet summaries | 7 |
| `net_capture_export` `{capture}` | `net_capture_saved`: the file path | 7 |

NET settings are a new `net` section in the existing `settings.json`, checked by the existing validation. `allow_public_targets` defaults to `false`.

**Enforced by the backend, not just the UI:** target limits, `confirm`, concurrency and rate.

## 4. What can be measured without admin

Tested on this PC on 10 Dec, without admin rights:

| Measurement | Without admin | How |
|---|---|---|
| Ping | Yes | `IcmpSendEcho`; gateway 2.8–3.3 ms, 1.1.1.1 6.6 ms |
| Traceroute | Yes | Same call with a rising TTL; 8 hops to 1.1.1.1 |
| Adapter, IP, link speed | Yes | psutil; Wi-Fi, 432 Mbps |
| Total throughput | Yes | psutil, already in the poll frame |
| TCP / UDP / ICMP **packet** counts | Yes | Windows IP statistics |
| TCP / UDP / DNS **bytes** | **Admin** | Existing `etw_traffic.py` |
| TX/RX per connection | **Admin** | Existing `etw_traffic.py` |
| ICMP bytes | No | Show "—" |
| Process of every connection | Mostly (5 of 126 rows had none) | psutil; complete with admin |
| Connection table incl. listeners | Yes | psutil |
| Packet capture | Needs Npcap, and admin if Npcap was installed that way | `wpcap.dll` |

So Traffic Distribution shows **packets** without admin and **bytes** with admin, and says which. DNS is "—" without admin.

The existing poll frame contains *estimated* per-connection rates when not admin. **NET must not use those**: show TX/RX only when `bandwidth_measured` is true.

### The Windows ICMP API instead of `ping` / `tracert`

Both work without admin. The API is better here because it:

- times to a fraction of a millisecond (`ping.exe` reports whole ones), which jitter needs
- works in every Windows language, with no text to parse
- starts no process per ping, so sweeping 254 addresses is cheap
- can be cancelled at once

## 5. Dependencies

**New Python packages: none.** Everything uses the standard library, ctypes, and the existing psutil and websockets.

| Considered | Decision |
|---|---|
| scapy (capture) | No. It is large, and its GPL-2.0-only licence conflicts with FlowState's AGPL-3.0. A small ctypes wrapper around `wpcap.dll` covers capture, filter and export. |
| OUI package | No. The three IEEE lists are bundled: 54,286 vendor blocks, 551 KB compressed. |

**New npm package (Phase 1):** `world-atlas`, so the map's outlines ship with the app instead of coming from the internet.

**PyInstaller:** `flownet` is found through normal imports. Only `flownet/data` needs an extra `--add-data` in `build_backend.bat`.

## 6. Safety rules in practice

- **Scanner:** TCP connect only. Targets must be private (RFC 1918) addresses or in the local subnet. Host names are resolved first and the *address* is checked. 64 connections at once, 200 per second, at most 256 addresses and 70,000 checks per scan.
- **Other targets:** off by default; turning it on shows a warning.
- **Device search:** one ARP request per address, which never leaves the local network. Only the adapter that holds the default route, at most 1,024 addresses. This PC also has a Hyper-V adapter (172.26.160.0/20, 4,096 addresses) that must be skipped.
- **FlowState's own alerts:** scanning makes `flowstate-backend.exe` open many connections. The incident rules skip its connections to the addresses being scanned, and only those.
- **Topology:** lines mean "found on this network, reached through the gateway", nothing more. Only this PC's link gets a speed.
- **Randomised MACs:** phones often use private addresses. Show "private address", not a vendor. Such a device can reappear as new.
- **Secrets:** stay in `settings.json`, stay masked, and are never logged.

## 7. Status of the three known bugs

*Findings from Phase 0. The "Phase 1" fixes below were made on 10 Dec 2026.*

### Empty real-time traffic graph: cause found, not a drawing fault

The graph draws correctly with data, in both the installed UI and a dev build. It is empty when the dashboard **fails to log in to the backend**. Reproduced: an empty grid saying "Waiting for data…" under a red "Authentication failed" bar.

The WSL test steps in the brief always cause this:

- The dev dashboard needs `VITE_WS_TOKEN` in `dashboard/.env.local`. That file doesn't exist.
- The backend makes a **new** token on every start, so a saved one goes stale.
- The red bar says "restart FlowState", which doesn't help here.

Another possible cause: starting the backend by hand while the installed app is open. Both need port 8765, so the second one exits.

**Phase 1:** keep the dev token between starts, so `.env.local` is set once and copied along by `cp -r`; make the graph and banner say what is wrong; explain a busy port.

### World map: works here, one weak spot

It renders, with dots in the right countries. The outlines are downloaded from jsdelivr.net each time, so without internet, or if that site is blocked, it shows "Map unavailable". When login fails, it shows the world without dots.

**Phase 1:** bundle the outlines.

### Sidecar not auto-starting: works on this PC

The installed app (built 10 Dec) started its own backend one second after opening, with its dashboard connected. `main.rs` creates the folders before anything writes to them, so the directory fix is in place and runs.

Phase 8 also tested a first run without a data folder, and the app now explains why when its backend stops, as happened five times on 20 Nov with port 8765 busy.

### Also noticed

- The window title in `index.html` still says NETWATCH, the footer says v1.0, and the package says 1.3.0. The status strip needs one true version.
- The map's starting point is fixed to Johannesburg.

## 8. Decisions made

1. **Ping and traceroute use the ICMP API**, not `ping`/`tracert` (section 4).
2. **The status strip pings the gateway**, which keeps traffic at home. Another address can be set in NET's settings.
