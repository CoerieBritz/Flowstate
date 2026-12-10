# FlowState progress

**Read this first in every session.** Designs: [FLOWSTATE-NET.md](FLOWSTATE-NET.md), [FLOWSTATE-SOAR.md](FLOWSTATE-SOAR.md).
Look and feel: `docs/flowstate-net-reference.jpg`.

## FlowState-NET

**All eight phases are done. The user installed and tested 1.4.0 on 10 Dec 2026.**

| Phase | State |
|---|---|
| 0 Read the codebase, write the design | Done, 10 Dec 2026 |
| 1 Empty traffic graph | Done and tested by the user, 10 Dec 2026 |
| 2 UI shell with demo data | Done and accepted by the user, 10 Dec 2026 |
| 3 Interface info, ping, traceroute | Done and tested by the user, 10 Dec 2026 |
| 4 Discovery and topology | Done and tested by the user, 10 Dec 2026 |
| 5 Port scan and connections | Done and tested by the user, 10 Dec 2026 |
| 6 Traffic monitor | Done and tested by the user, 10 Dec 2026 |
| 7 Packet capture | Done, 10 Dec 2026; never run with the real Npcap |
| 8 Packaging | Done and installed by the user, 10 Dec 2026 |

## FlowState-SOAR (moving the SOAR features into their own module)

Plan and reasons: [FLOWSTATE-SOAR.md](FLOWSTATE-SOAR.md). Restructure only: no behaviour changes.

**All phases are done and tested by the user, 10 Dec 2026.** The build of 18:23 is installed.
The user accepted the recommendations for decisions A-D.

| Phase | State |
|---|---|
| 0 Map the code, write the plan | Done, 10 Dec 2026. No code changed |
| 1 Backend: `soar/service.py`, `soar/messages.py` | Done and tested by the user, 10 Dec 2026 |
| 2 Frontend: the new module | Done and tested by the user, 10 Dec 2026 |
| 3 Remove the old screens, link, check the build | Done and tested by the user, 10 Dec 2026 |

## Working rules

- One phase at a time. Stop, give step-by-step test instructions, wait for "continue".
- Update this file after every completed step.
- The user runs the backend in Windows PowerShell. Never start it from WSL.
- Use `py` and `py -m pip`.
- No fake data outside the DEMO flag. Unknown values show "—".
- Tests: `py -m unittest discover tests` from this folder.
- Start the backend once before copying the dashboard to WSL: it writes the login token to `dashboard/.env.local`, which is copied along.
- Vite's dev server fails on the `##` path, but `npx vite build` works.

## What is left

- 1.4.0 is on GitHub, as tag and release v1.4.0 (10 Dec 2026). `git` and `gh` run through WSL; they aren't installed on Windows.
- The version is 1.4.0, set in `dashboard/package.json` (the app and installer) and `dashboard/src-tauri/Cargo.toml` (the exe's Windows properties). Change both, then build again.
- Known problems in SOAR, left alone during the move: FLOWSTATE-SOAR.md, section 7.
- Never tried: packet capture with the real Npcap.
- Ideas not started: signing the installer; splitting `App.jsx`'s state; the map's starting point is fixed to Johannesburg.

## Decisions

- Ping and traceroute use Windows' ICMP API, not `ping`/`tracert`. IPv4 only.
- The status strip pings the router by default; changeable in NET's settings.
- Devices are found by asking for their hardware address (ARP), not by pinging: some devices ignore pings, and Windows' own ARP table still lists devices that have left.

## Log

- **10 Dec 2026, playbook switch.** Switching a playbook on or off now changes the `enabled:` line of its file, so it
  survives a reload and a restart; comments and layout stay. If the file can't be changed, the switch doesn't move and the
  dashboard says why. Checked with the packaged backend. `tests/soar_baseline.json` was recorded again: the only
  differences are that the switched-off playbook stays off, and the message for an unknown playbook. 83 tests pass.
  1.4.0 was built again (same version number); installed and tested by the user.
- **10 Dec 2026, SOAR Phase 3.** Old SOAR tabs deleted; IP blocks, blocklist, API keys and feeds removed from Firewall and
  Settings, with links to their new place. The menu has **SOAR ALERTS** with the number of open incidents. One backend text
  changed ("keys in the Settings of FlowState-SOAR"), and with it one line of `tests/soar_baseline.json`.
  Release build 1.4.0 rebuilt (same version number): the sidecar has everything it had plus `soar/service.py` and
  `soar/messages.py`. The built app was opened with the real data: all pages fine, no backend left after closing.
  `test_search_can_be_cancelled`: unittest turns on asyncio's slow debug mode, which the app doesn't use. With it off, the
  search stops within 3 ms. 80 tests passed in 24 of 24 runs under load.
  A copy of the source from before this phase: `Netwatch\backup-before-soar-phase3-2026-12-10`.
- **10 Dec 2026, SOAR Phase 2.** New view FlowState-SOAR (`dashboard/src/soar/`) with its six pages and status strip.
  The look it shares with FlowState-NET moved from `net/` to `dashboard/src/shell/`; the list of files is in
  FLOWSTATE-SOAR.md, section 4. The old SOAR tabs, Firewall and Settings are untouched and still work; they go in Phase 3.
  Checked in a browser against the real backend code with faked Windows commands: every page, block, undo, blocklist,
  playbook create/switch/test/delete, saving a key, updating feeds, a narrow window, and no backend.
- **10 Dec 2026, SOAR Phase 1.** SOAR code moved out of `flowstate_backend.py` (2,011 to 1,468 lines) into
  `soar/service.py` (`SoarService`) and `soar/messages.py`. `tests/soar_replay.py` recorded the behaviour before the move
  (`tests/soar_baseline.json`); the result after it is identical, byte for byte. `tests/test_soar_unchanged.py` repeats the
  comparison with every test run. 80 tests pass. A trial sidecar, built outside the project, contains both new files and works.
  The real sidecar and installer are **not** rebuilt yet (Phase 3). `test_search_can_be_cancelled` depended on the PC's speed
  (it also failed before the move); see Phase 3 for the real cause.
  A copy of the source from before the move: `Netwatch\backup-before-soar-move-2026-12-10`.
- **10 Dec 2026, SOAR Phase 0.** Wrote FLOWSTATE-SOAR.md. No code changed. A GitHub upload was asked for and then stopped by the user: nothing was committed or pushed.

- **10 Dec 2026, Phase 8.** Packaging.
  - Release build made with `build_release.bat`. Inside: all `flownet` modules and the vendor list. Not inside: dev token, demo data, any Npcap file.
  - The packaged app was started and operated: backend connects in about 4 seconds, every NET page works, closing leaves nothing running.
  - First run without a data folder works: folders, databases, feeds and country list are created.
  - If the backend stops, the app now says why (for example port 8765 in use). Links open in the user's browser, limited to a fixed list in `main.rs`.
  - Feeds missing after an interrupted first download are fetched at the next start.
  - Testing trap: a program started from inside the Claude app sees a private copy of AppData, where renames fail with WinError 17. Start it through `explorer.exe` to test first runs.
  - 79 tests pass.

- **10 Dec 2026, Phase 7.** Packet capture through Npcap, if the user installed it.
  - `flownet/capture.py`: ctypes, read-only (functions that send packets are not loaded), this PC's traffic only, at most 20,000 packets or 64 MB. Packets stay in memory, are dropped when the page closes, and reach the disk only through Export (`captures/` in the data folder).
  - `flownet/packets.py`: one-line summaries. Tested with thousands of damaged packets.
  - The page shows "Npcap required" on this PC and notices by itself when Npcap appears.
  - **Not tested with the real Npcap**, which isn't installed here. The library calls were checked against a stand-in DLL with the same C interface (adapter choice, filters, limits, no leaks).
  - 78 tests pass.

- **10 Dec 2026, Phase 6.** Live bandwidth and traffic breakdown, on the Traffic and Topology pages.
  - Throughput comes from the adapter in use, not the sum of all adapters, sampled once a second while NET is on screen.
  - `flownet/counters.py`: packets per protocol from Windows' IP statistics (no admin). They include traffic between programs on this PC; the page says so.
  - With admin: bytes for TCP, UDP and DNS from `etw_traffic.py`, whose flows now carry their protocol. ICMP bytes are never available, and DNS is "—" without admin.
  - Also fixed: UDP traffic could be added to a TCP connection that used the same ports.
  - Checked against a 90 MB download. The byte breakdown with admin rights is covered by tests only.
  - 74 tests pass.

- **10 Dec 2026, Phase 5.** Port scanner and connections table.
  - `flownet/portscan.py`: limits are enforced here, not in the page. Private addresses and the local subnet only; at most 256 addresses and 70,000 checks; 64 at once, 200 per second; needs `confirm: true`; one scan at a time.
  - `net.allow_public_targets`, off by default. When on: one address at a time, with a stronger warning.
  - `flownet/connections.py`: all connections and listeners. TX/RX are measured totals, only with admin rights; otherwise "—".
  - FlowState's incident rules ignore its own scan, and nothing else (tested both ways).
  - Checked against the user's own router. No outside address was scanned. TX/RX with admin rights is covered by tests only.
  - 71 tests pass.

- **10 Dec 2026, Phase 4.** Device discovery and the Topology page.
  - `flownet/discovery.py` (SendARP, inventory in `network.db`, one list per network), `flownet/oui.py` with `flownet/data/oui.tsv.gz` (54,286 vendor blocks, 551 KB). `py tools/update_oui.py` rebuilds the list.
  - Topology page: quiet check of known addresses every minute while open, full search on request, name / mark as known / forget.
  - `build_backend.bat` bundles the vendor list. Not built yet: Phase 8 must check it inside the exe.
  - On the user's network it found all 7 devices present, including one that ignores pings, and left out one that had gone.
  - 59 tests pass.

- **10 Dec 2026, Phase 3.** Real adapter info, ping and traceroute.
  - New package `flownet/`: `icmp.py`, `interfaces.py`, `service.py`. No new Python packages, no admin rights.
  - Status strip and core engine are live. Pings are sent only while NET is on screen; a ping run stops when the user leaves NET or the page closes.
  - New setting `net.ping_target` in `settings.json`, checked before saving.
  - `useNet()` now runs in `App.jsx`, so readings survive switching pages.
  - Compared with Windows' `ping` and `tracert`: same times and path. Checked in a browser using the real service behind a stand-in server; the user's own backend was not started.
  - 54 tests pass. Five older lint errors remain.

- **10 Dec 2026, Phase 2.** FlowState-NET look, in `dashboard/src/net/`.
  - `theme.js` holds every NET colour; `net.css` uses them as variables. Shared parts are in `components/`, one file per page in `pages/`.
  - Switch between FlowState and NET in both headers. The socket stays in `App.jsx`, so switching keeps the connection and graph history. The last view is remembered.
  - `useNet.js` supplies all page data. Live values are null ("—") until their phase; only backend online/offline is real so far. Controls are disabled.
  - Demo: `VITE_NET_DEMO=1` with the dev server. `vite.config.js` fails a release build that contains any of `demo.js`.
  - `App.jsx` now ignores unknown typed messages instead of crashing.
  - Checked in a browser with demo on and off, at 1400 and 820 px wide. No new lint errors (five old ones remain).

- **10 Dec 2026, Phase 1.** Graph, login and map.
  - Backend: one dev token kept in `data/ws_token.txt` and put in `dashboard/.env.local`. A second copy stops with a clear message before touching any data. `data/` is now ignored by git.
  - Dashboard: `connectionProblem()` in `lib/ws.js` supplies the banner and the empty graph's text. Map outlines bundled (`world-atlas`). Version comes from `package.json` through `lib/version.js`.
  - Checked with the user's own copy-and-`npm run dev` steps against a stand-in server: no token, wrong token, right token, server stopped. The real backend was not run; that is the user's test.
  - The dev token must never reach a release build. It is read only through `DEV_TOKEN` in `lib/ws.js`, and `vite.config.js` fails a release build that contains it.
  - 41 tests pass. Five older lint errors remain, none from this work.
  - The installed app does not have these changes until the next build.

- **10 Dec 2026, Phase 0.** Wrote FLOWSTATE-NET.md and this file. No code changed.
  - Graph: reproduced empty when the dashboard can't log in. The brief's WSL steps always cause that, because no token is set.
  - Map: renders; its outlines depend on an internet download.
  - Sidecar: the installed app starts its backend on this PC.
  - Starting point: three earlier batches of FlowState work (blocking, ETW traffic, history) are **not committed**. Last commit: v1.3.0, 20 Nov.
