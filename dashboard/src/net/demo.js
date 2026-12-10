// INVENTED DATA for designing the pages. Only reachable through useNet.js when
// the dev server runs with VITE_NET_DEMO=1. vite.config.js fails any release
// build that contains any part of this file.
import { useEffect, useState } from "react";

const HISTORY = 120;
const now = () => Date.now() / 1000;

// Repeatable wobble between 0 and 1
const noise = (i, seed) => {
  const s = Math.sin(i * 12.9898 + seed * 78.233) * 43758.5453;
  return s - Math.floor(s);
};
const wave = (i, seed, spike) => 0.35 + 0.3 * noise(i, seed) + 0.12 * Math.sin(i / 6 + seed) + (noise(i, seed + 9) > 0.93 ? spike : 0);

const pingAt = (i) => (noise(i, 4) > 0.975 ? null : 11 + 6 * noise(i, 1) + (noise(i, 2) > 0.95 ? 22 : 0));
const series = (i, f) => Array.from({ length: HISTORY }, (_, k) => ({ t: Math.floor(now()) - HISTORY + k + 1, v: f(i + k) }));

const DAY = 86400;
const device = (ip, name, type, vendor, mac, firstDays, lastSec, known = true) => ({
  ip, name, host: null, type, vendor, privateMac: type === "phone", mac, known, online: lastSec < 300, firstSeen: now() - firstDays * DAY, lastSeen: now() - lastSec,
});
// Built inside a function so that nothing of it runs, or ships, unless the
// demo is really used.
function makeLists() {
  const devices = [
    device("192.168.1.1", "GW_CORE", "gateway", "Demo Networks", "02:00:00:00:00:01", 320, 2),
    device("192.168.1.104", "WORKSTATION-01", "this_pc", "Demo Computers", "02:00:00:00:00:02", 320, 0),
    device("192.168.1.58", null, "unknown", null, "02:00:00:00:00:03", 0.02, 20, false),
    device("192.168.1.60", "NAS-STORAGE", "storage", "Demo Storage", "02:00:00:00:00:04", 210, 14),
    device("192.168.1.23", "PIXEL-PHONE", "phone", "Private address", "02:00:00:00:00:05", 40, 60),
    device("192.168.1.31", "OFFICE-PRINTER", "printer", "Demo Print", "02:00:00:00:00:06", 180, 120),
    device("192.168.1.42", "LIVING-ROOM-TV", "tv", "Demo Media", "02:00:00:00:00:07", 95, 7200),
    device("192.168.1.200", "DEV-SERVER", "pc", "Demo Computers", "02:00:00:00:00:08", 150, 8),
  ];

  const connections = [
    ["192.168.1.104:54221", "198.51.100.46:443", 443, "https", "ESTABLISHED", 1887436, 25270682, "chrome.exe"],
    ["192.168.1.104:49822", "192.168.1.60:22", 22, "ssh", "ESTABLISHED", 127795, 3565158, "ssh.exe"],
    ["192.168.1.104:38290", "192.168.1.1:53", 53, "domain", "ESTABLISHED", 12698, 46182, "svchost.exe"],
    ["192.168.1.104:51004", "203.0.113.88:8080", 8080, "http-alt", "TIME_WAIT", null, null, null],
    ["0.0.0.0:445", null, 445, "microsoft-ds", "LISTEN", null, null, "System"],
  ].map(([local, remote, port, service, state, tx, rx, process], pid) => ({ protocol: "TCP", pid, local, remote, port, service, state, tx, rx, process }));

  const hops = [
    ["192.168.1.1", "gw_core", 1.2], ["203.0.113.1", "demo-isp-gateway", 6.8], [null, null, null],
    ["203.0.113.77", null, 9.4], ["198.51.100.9", "demo-exchange", 12.9], ["198.51.100.46", "demo.example", 14.1],
  ].map(([ip, host, ms], i) => ({ ttl: i + 1, ip, host, ms }));

  const packets = [
    ["192.168.1.104", "192.168.1.1", "DNS", 74, "Query A demo.example"],
    ["192.168.1.1", "192.168.1.104", "DNS", 90, "Answer 198.51.100.46"],
    ["192.168.1.104", "198.51.100.46", "TCP", 66, "54221 → 443 [SYN]"],
    ["198.51.100.46", "192.168.1.104", "TCP", 66, "443 → 54221 [SYN, ACK]"],
    ["192.168.1.104", "198.51.100.46", "TLS", 583, "Client Hello"],
    ["192.168.1.104", "192.168.1.1", "ICMP", 74, "Echo request"],
  ].map(([source, destination, protocol, length, info], i) => ({ no: i + 1, time: i * 0.0137, source, destination, protocol, length, info }));

  return { devices, connections, hops, packets };
}

const ignore = () => {};

export function useDemoNet() {
  const [tick, setTick] = useState(0);
  const [lists] = useState(makeLists);
  useEffect(() => {
    const timer = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  const history = series(tick, pingAt);
  const answers = history.filter((p) => p.v !== null).map((p) => p.v);
  const jitterHistory = series(tick, (i) => 0.8 + 2.4 * noise(i, 6) + (noise(i, 7) > 0.95 ? 5 : 0));
  const downHistory = series(tick, (i) => wave(i, 1, 0.45) * 130e6);
  const upHistory = series(tick, (i) => wave(i, 5, 0.5) * 26e6);
  const engineHistory = series(tick, (i) => 2 + 3 * noise(i, 8) + (noise(i, 3) > 0.9 ? 9 : 0));

  const net = {
    demo: true,
    actions: null,
    admin: false,
    iface: { name: "eth0", ip: "192.168.1.104", linkMbps: 1200, connected: true },
    engine: { online: true, ms: engineHistory.at(-1).v, history: engineHistory },
    pingRun: {
      target: "192.168.1.1", ip: "192.168.1.1", running: true, error: null, sent: HISTORY + tick, history, changes: jitterHistory,
      ms: history.at(-1).v, avg: answers.reduce((a, b) => a + b, 0) / answers.length,
      loss: (1 - answers.length / history.length) * 100, jitter: jitterHistory.at(-1).v,
    },
    ping: {
      target: "192.168.1.1", isGateway: true, ms: history.at(-1).v, avg: answers.reduce((a, b) => a + b, 0) / answers.length,
      loss: (1 - answers.length / history.length) * 100, jitter: jitterHistory.at(-1).v, jitterHistory,
    },
    trace: { target: "demo.example", ip: "198.51.100.46", running: false, error: null, reached: true, hops: lists.hops },
    devices: lists.devices,
    search: null,
    scanPlan: null,
    scan: {
      target: "192.168.1.60", running: true, error: null, done: (tick * 20) % 1025, total: 1024,
      open: [[22, "ssh", 1.1], [80, "http", 1.4], [443, "https", 1.3], [445, "microsoft-ds", 0.9]].map(([port, service, ms]) => ({ ip: "192.168.1.60", port, service, ms })),
    },
    connections: lists.connections,
    traffic: {
      down: downHistory.at(-1).v, up: upHistory.at(-1).v, downHistory, upHistory, unit: "packets", adapter: "eth0",
      protocols: { TCP: 84210, UDP: 51877, ICMP: 412, DNS: null },
    },
    npcap: true,
    capture: {
      filter: "", running: false, listening: true, error: null, count: lists.packets.length, bytes: 953, full: false,
      rows: lists.packets.toReversed(), saving: false, saved: null, saveError: null,
    },
  };
  return [net, ignore];
}
