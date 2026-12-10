import { useState } from "react";
import { Module } from "../shell/Shell";
import { CoreEngine, NetStrip } from "./components/Shell";
import { Capture } from "./pages/Capture";
import { Ping } from "./pages/Ping";
import { PortScan } from "./pages/PortScan";
import { Settings } from "./pages/Settings";
import { Topology } from "./pages/Topology";
import { Traceroute } from "./pages/Traceroute";
import { Traffic } from "./pages/Traffic";

const NAV = [
  { id: "topology", label: "TOPOLOGY" },
  { id: "ping",     label: "PING / ICMP" },
  { id: "route",    label: "TRACEROUTE" },
  { id: "scan",     label: "PORT SCAN" },
  { id: "traffic",  label: "TRAFFIC / MONITOR" },
  { id: "capture",  label: "PACKET CAPTURE" },
  { id: "settings", label: "SETTINGS" },
];

const PAGES = {
  topology: Topology, ping: Ping, route: Traceroute, scan: PortScan,
  traffic: Traffic, capture: Capture, settings: Settings,
};

/** FlowState-NET. Its data (net, see useNet.js) and socket live in App.jsx. */
export function NetApp({ net, wsStatus, onView, settings, onSaveSettings }) {
  const [page, setPage] = useState("topology");
  const Page = PAGES[page];
  return (
    <Module name="FlowState-NET" view="net" onView={onView} strip={<NetStrip net={net} />} status={net.demo ? undefined : wsStatus}
      nav={NAV} page={page} onPage={setPage} side={<CoreEngine engine={net.engine} />}>
      <Page net={net} settings={settings} onSave={wsStatus === "connected" ? onSaveSettings : undefined} />
    </Module>
  );
}
