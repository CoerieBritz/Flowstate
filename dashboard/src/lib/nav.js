// Two-level navigation: group row + sub-tab row for the active group.
// Alerts, incidents and playbooks are in FlowState-SOAR (src/soar).
export const NAV_GROUPS = [
  { id: "monitor", label: "MONITOR", tabs: [
    { id: "graph",       label: "Traffic" },
    { id: "analytics",   label: "Analytics" },
    { id: "history",     label: "History" },
    { id: "firewall",    label: "Firewall" },
  ] },
  { id: "network", label: "NETWORK", tabs: [
    { id: "map",         label: "Map" },
    { id: "connections", label: "Connections" },
  ] },
];

export function groupOfTab(tabId) {
  return NAV_GROUPS.find((g) => g.tabs.some((t) => t.id === tabId))?.id ?? null;
}
