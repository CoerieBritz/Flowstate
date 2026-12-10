// The data behind every FlowState-NET page.
//
// Rule: a value that isn't measured is null (shown as "—"), and a list nobody
// has asked for yet is null too. Never 0, never an estimate.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useDemoNet } from "./demo";

const PACKET_ROWS = 500;    // packets kept in the capture table
const HISTORY = 120;        // samples kept for graphs
const TOPICS = ["status", "traffic"];
const ECHO_EVERY = 2000;    // ms between core engine latency checks

export const NET_EMPTY = {
  demo: false,
  actions: null,      // functions behind the buttons; null = buttons disabled
  admin: null,
  iface:   { name: null, ip: null, linkMbps: null, connected: null },
  engine:  { online: false, ms: null, history: [] },
  // Status strip ping. history: [{ t, v }], v === null means "no reply"
  ping:    { target: null, isGateway: null, ms: null, avg: null, loss: null, jitter: null, jitterHistory: [] },
  // Ping page: { target, ip, running, error, sent, ms, avg, loss, jitter, history, changes }
  pingRun: null,
  trace:   null,      // { target, ip, running, error, reached, hops: [{ ttl, ip, host, ms }] }
  // [{ mac, ip, name, host, vendor, privateMac, type, known, online, firstSeen, lastSeen }]
  devices: null,
  search:  null,      // { sweep, running, error, asked, total, found }
  // What a scan would do, waiting for confirmation:
  // { typed, typedPorts, error } or { …, target, hosts, ports, public, seconds }
  scanPlan: null,
  scan:    null,      // { target, running, error, done, total, open: [{ ip, port, service, ms }] }
  // [{ protocol, local, remote, port, service, state, tx, rx, process, pid }]; tx and rx in bytes
  connections: null,
  // down/up in bytes per second. protocols: { TCP, UDP, ICMP, DNS } over the last
  // minute, counted in unit "packets" or "bytes"; null = can't be measured
  traffic: { adapter: null, down: null, up: null, downHistory: [], upHistory: [], unit: null, protocols: null },
  npcap:   null,      // is Npcap installed?
  // { filter, running, listening, error, count, bytes, full, rows, saving, saved: { path, packets }, saveError }
  // rows, newest first: [{ no, time, source, destination, protocol, length, info }]
  capture: null,
};

/** Add a sample. After a pause the old ones go, or the graph would hide the gap. */
function push(history, t, v) {
  const fresh = history.length && t - history.at(-1).t > 5 ? [] : history;
  return [...fresh.slice(1 - HISTORY), { t, v }];
}

/** Same for jitter: the first reply has nothing to compare with yet. */
const pushChange = (history, t, ms, change) =>
  ms !== null && change === null ? history : push(history, t, change);

let lastId = 0;
const newId = () => `${Date.now()}-${++lastId}`;

const newPingRun = (request, target) => ({
  request, target, ip: null, running: true, error: null, sent: 0,
  ms: null, avg: null, loss: null, jitter: null, history: [], changes: [],
});
const newTrace = (request, target) => ({ request, target, ip: null, running: true, error: null, reached: false, hops: [] });

const newSearch = (request, sweep) => ({ request, sweep, running: true, error: null, asked: 0, total: null, found: 0 });

const newCapture = (request, filter) => ({
  request, filter, running: true, listening: false, error: null, count: 0, bytes: 0, full: false, rows: [],
  saving: false, saved: null, saveError: null,
});
const newScan = (request, target) => ({ request, target, running: true, error: null, done: 0, total: null, open: [] });

/** Fold one "net_*" message into the state. */
function reduce(state, m) {
  switch (m.type) {
    case "net_status":
      return {
        ...state, admin: m.admin, npcap: m.npcap, iface: m.iface ?? NET_EMPTY.iface,
        ping: {
          ...m.ping,
          jitterHistory: m.ping.target && m.ping.target === state.ping.target
            ? pushChange(state.ping.jitterHistory, m.t, m.ping.ms, m.ping.change) : [],
        },
      };
    case "net_ping": {
      const run = state.pingRun;
      if (run?.request !== m.request) return state;
      return {
        ...state,
        pingRun: {
          ...run, ip: m.ip, sent: m.sent, ms: m.ms, avg: m.avg, loss: m.loss, jitter: m.jitter,
          history: push(run.history, m.t, m.ms),
          changes: pushChange(run.changes, m.t, m.ms, m.change),
        },
      };
    }
    case "net_trace":
      if (state.trace?.request !== m.request) return state;
      return { ...state, trace: { ...state.trace, ip: m.ip, hops: m.hops, reached: m.reached } };
    case "net_traffic": {
      const old = state.traffic.adapter === m.adapter ? state.traffic : NET_EMPTY.traffic;
      const add = (history, v) => (v === null ? history : push(history, m.t, v));
      return {
        ...state,
        traffic: {
          adapter: m.adapter, down: m.down, up: m.up, unit: m.unit, protocols: m.protocols,
          downHistory: add(old.downHistory, m.down), upHistory: add(old.upHistory, m.up),
        },
      };
    }
    case "net_scan_plan": {
      if (state.scanPlan?.request !== m.request) return state;
      const { type: _, ...plan } = m;
      return { ...state, scanPlan: { ...state.scanPlan, ...plan } };
    }
    case "net_scan":
      if (state.scan?.request !== m.request) return state;
      return { ...state, scan: { ...state.scan, done: m.done, total: m.total, open: m.open ?? state.scan.open } };
    case "net_capture": {
      const c = state.capture;
      if (c?.request !== m.request) return state;
      const rows = m.rows.length ? [...m.rows.toReversed(), ...c.rows].slice(0, PACKET_ROWS) : c.rows;
      return { ...state, capture: { ...c, listening: m.listening, count: m.count, bytes: m.bytes, full: m.full, rows } };
    }
    case "net_capture_saved":
      if (state.capture?.request !== m.request) return state;
      return { ...state, capture: { ...state.capture, saving: false, saveError: m.error ?? null, saved: m.path ? { path: m.path, packets: m.packets } : null } };
    case "net_connections":
      return { ...state, connections: m.connections };
    case "net_devices":
      return { ...state, devices: m.devices };
    case "net_discover":
      if (state.search?.request !== m.request) return state;
      return { ...state, search: { ...state.search, asked: m.asked, total: m.total, found: m.found } };
    case "net_job": {
      const key = { ping: "pingRun", trace: "trace", discover: "search", scan: "scan", capture: "capture" }[m.kind];
      if (!key || state[key]?.request !== m.request) return state;
      return { ...state, [key]: { ...state[key], running: m.state === "running", error: m.error ?? null } };
    }
    case "net_closed":      // the backend has gone, and its jobs with it
      return {
        ...state,
        pingRun: state.pingRun && { ...state.pingRun, running: false },
        trace: state.trace && { ...state.trace, running: false },
        scan: state.scan && { ...state.scan, running: false },
        capture: null,      // the backend forgot the packets too
        search: null,
        scanPlan: null,
      };
    default:
      return state;
  }
}

/**
 * send(message)  over App's socket; does nothing while disconnected
 * active         whether FlowState-NET is on screen
 * Returns [net, receive]; App passes every "net_*" message to receive, and
 * { type: "net_closed" } when the connection drops.
 */
function useLiveNet({ send, wsStatus, active }) {
  const [state, setState] = useState(NET_EMPTY);
  const [engine, setEngine] = useState({ ms: null, history: [] });
  const echo = useRef(null);          // { request, at } of the check under way
  const connected = wsStatus === "connected";

  const receive = useCallback((m) => {
    if (m.type === "net_echo") {
      if (echo.current?.request !== m.request) return;
      const ms = performance.now() - echo.current.at;
      echo.current = null;
      setEngine((e) => ({ ms, history: push(e.history, Date.now() / 1000, ms) }));
    } else setState((s) => reduce(s, m));
  }, []);

  // Only measure while someone is looking
  useEffect(() => {
    if (!connected || !active) return;
    const check = () => {
      echo.current = { request: newId(), at: performance.now() };
      send({ action: "net_echo", request: echo.current.request });
    };
    send({ action: "net_subscribe", topics: TOPICS });
    check();
    const timer = setInterval(check, ECHO_EVERY);
    return () => {
      clearInterval(timer);
      send({ action: "net_unsubscribe", topics: TOPICS });
    };
  }, [connected, active, send]);

  // Pinging and capturing must not go on unseen
  const pingJob = state.pingRun?.running ? state.pingRun.request : null;
  const captureJob = state.capture?.running ? state.capture.request : null;
  useEffect(() => {
    if (active) return;
    for (const job of [pingJob, captureJob]) if (job) send({ action: "net_job_cancel", job });
  }, [active, pingJob, captureJob, send]);

  const actions = useMemo(() => {
    const start = (key, action, create) => (target) => {
      const request = newId();
      setState((s) => ({ ...s, [key]: create(request, target) }));
      send({ action, request, target });
    };
    return {
      startPing:  start("pingRun", "net_ping_start", newPingRun),
      startTrace: start("trace", "net_trace_start", newTrace),
      discover: (sweep) => {
        const request = newId();
        // A quiet check must not interrupt a search of the whole network
        setState((s) => {
          if (!sweep && s.search?.running) return s;
          return { ...s, search: newSearch(request, sweep) };
        });
        send({ action: "net_discover_start", request, sweep });
      },
      planScan: (typed, typedPorts) => {
        const request = newId();
        setState((s) => ({ ...s, scanPlan: { request, typed, typedPorts } }));
        send({ action: "net_scan_plan", request, target: typed, ports: typedPorts });
      },
      dropPlan: () => setState((s) => ({ ...s, scanPlan: null })),
      // Only called from the confirmation dialog. Scans the address shown there.
      startScan: (plan) => {
        const request = newId();
        setState((s) => ({ ...s, scanPlan: null, scan: newScan(request, plan.target) }));
        send({ action: "net_scan_start", request, target: plan.target, ports: plan.typedPorts, confirm: true });
      },
      startCapture: (filter) => {
        const request = newId();
        setState((s) => ({ ...s, capture: newCapture(request, filter) }));
        send({ action: "net_capture_start", request, filter });
      },
      exportCapture: (capture) => {
        setState((s) => ({ ...s, capture: { ...s.capture, saving: true, saved: null, saveError: null } }));
        send({ action: "net_capture_export", capture: capture.request });
      },
      loadConnections: () => send({ action: "net_connections_get" }),
      updateDevices: (macs, change) => send({ action: "net_device_update", macs, ...change }),
      forgetDevice: (mac) => send({ action: "net_device_forget", mac }),
      cancel: (job) => send({ action: "net_job_cancel", job: job.request }),
    };
  }, [send]);

  const net = connected
    ? { ...state, actions, engine: { online: true, ...engine } }
    // Old readings must not look current. A finished run or trace may stay.
    : { ...NET_EMPTY, pingRun: state.pingRun, trace: state.trace, scan: state.scan };
  return [net, receive];
}

// Both conditions are fixed when the page is built, and DEV is false in every
// release build, so demo.js is left out of those entirely.
const DEMO = import.meta.env.DEV && import.meta.env.VITE_NET_DEMO === "1";

export const useNet = DEMO ? useDemoNet : useLiveNet;
