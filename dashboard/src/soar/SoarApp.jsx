import { Module } from "../shell/Shell";
import { SoarStrip } from "./components/SoarStrip";
import { Alerts } from "./pages/Alerts";
import { CorrelationRules } from "./pages/CorrelationRules";
import { Playbooks } from "./pages/Playbooks";
import { ResponseActions } from "./pages/ResponseActions";
import { Settings } from "./pages/Settings";
import { ThreatIntel } from "./pages/ThreatIntel";

const PAGES = {
  alerts: Alerts, rules: CorrelationRules, playbooks: Playbooks,
  actions: ResponseActions, intel: ThreatIntel, settings: Settings,
};

/**
 * FlowState-SOAR. page: one of the keys of PAGES. Its data and actions (soar) and the socket live in App.jsx.
 */
export function SoarApp({ soar, wsStatus, onView, page, onPage }) {
  const Page = PAGES[page];
  const nav = [
    { id: "alerts",    label: "ALERTS", badge: soar.alerts.filter((a) => a.severity !== "info").length },
    { id: "rules",     label: "CORRELATION RULES", badge: soar.incidents.filter((i) => i.status === "OPEN").length },
    { id: "playbooks", label: "PLAYBOOKS" },
    { id: "actions",   label: "RESPONSE ACTIONS" },
    { id: "intel",     label: "THREAT INTEL" },
    { id: "settings",  label: "SETTINGS" },
  ];
  return (
    <Module name="FlowState-SOAR" view="soar" onView={onView} strip={<SoarStrip soar={soar} online={wsStatus === "connected"} />}
      status={wsStatus} nav={nav} page={page} onPage={onPage}>
      <Page soar={soar} wsReady={wsStatus === "connected"} />
    </Module>
  );
}
