import { useState } from "react";
import { INC_SEV } from "../../lib/colors";
import { fmtRelTime } from "../../lib/format";
import { T } from "../../lib/theme";
import { Action } from "../../shell/Controls";
import { DataTable, Empty, Notice, Panel, Tile } from "../../shell/ui";
import { N } from "../../shell/theme";
import { Fold, Part, Severity, Tag } from "../components/parts";

// What soar/correlator.py looks for
const RULES = [
  { id: "R1", name: "Repeated Connection",   severity: "LOW",      looks: "One app keeps connecting to the same destination within 5 minutes" },
  { id: "R2", name: "Multi-Threat Contact",  severity: "HIGH",     looks: "One app contacts 2 or more threat-listed addresses within 10 minutes" },
  { id: "R3", name: "Multi-Process Fan-out", severity: "CRITICAL", looks: "2 or more apps contact the same threat-listed address within 15 minutes" },
  { id: "R4", name: "Bandwidth Anomaly",     severity: "MEDIUM",   looks: "An app uses at least twice its average bandwidth of the last hour" },
  { id: "R5", name: "New Process",           severity: "LOW",      looks: "An app makes its first outbound connection" },
];
const RULE_LABELS = Object.fromEntries(RULES.map((r) => [r.id, r.name]));

const STATUS_COLOR = { OPEN: T.danger, ACKNOWLEDGED: T.warning, RESOLVED: T.success };

function Incident({ incident, soar }) {
  const [open, setOpen] = useState(false);
  const { apps, triggerAction } = soar;
  const color = (INC_SEV[incident.severity] || INC_SEV.LOW).color;
  const isResolved = incident.status === "RESOLVED";
  const facts = [
    incident.source === "playbook" ? (incident.playbook_display || incident.rule) : (RULE_LABELS[incident.rule] || incident.rule),
    `${incident.alert_count} event${incident.alert_count !== 1 ? "s" : ""}`,
    fmtRelTime(incident.created_at),
    incident.processes.slice(0, 3).join(", ") + (incident.processes.length > 3 ? ` +${incident.processes.length - 3}` : ""),
  ].filter(Boolean);

  return (
    <Fold open={open} onToggle={() => setOpen((o) => !o)} color={color} dim={isResolved}
      head={<>
        <span style={{ width: 78 }}><Severity level={incident.severity} /></span>
        <span className="net-fold-text">
          <div><b>{incident.title}</b></div>
          <div>{facts.join(" · ")}</div>
        </span>
        {incident.source === "playbook" && <Tag color={N.cyan}>PLAYBOOK</Tag>}
        <Tag color={STATUS_COLOR[incident.status]}>{incident.status}</Tag>
      </>}>
      <div className="net-columns">
        {incident.processes.length > 0 && <Part label="PROCESSES">{incident.processes.join(", ")}</Part>}
        {incident.ips.length > 0 && (
          <Part label="IPs / DESTINATIONS">{incident.ips.slice(0, 6).join(", ")}{incident.ips.length > 6 && ` +${incident.ips.length - 6} more`}</Part>
        )}
      </div>

      <Part label="ALERT TIMELINE">
        <ul className="net-log">
          {incident.alerts.map((a, i) => (
            <li key={i}><time>{a.time}</time><span style={{ flex: 1 }}>{a.message}</span>{a.rule && <span style={{ color: N.textFaint }}>{a.rule}</span>}</li>
          ))}
        </ul>
      </Part>

      <Part label="RECOMMENDED ACTIONS">
        <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.6 }}>
          {incident.recommended_actions.map((action, i) => <li key={i}>{action}</li>)}
        </ul>
      </Part>

      {!isResolved && (incident.ips.length > 0 || incident.processes.length > 0) && (
        <Part label="RESPONSE ACTIONS">
          <div className="net-buttons">
            {incident.ips.slice(0, 5).map((ip) => (
              <Action key={ip} small tone={N.red} onClick={() => triggerAction(
                "block_ip", { ip },
                `Block IP ${ip}`,
                `Add Windows Firewall rules blocking all inbound and outbound traffic to/from ${ip}. Triggered by incident: "${incident.title}".`,
                `netsh advfirewall firewall add rule name="FlowState Block OUT ${ip}" dir=out action=block remoteip=${ip}`,
                false,
              )}>Block {ip}</Action>
            ))}
            {incident.processes.slice(0, 3).map((proc) => {
              const app = apps.find((a) => a.name === proc);
              if (!app?.pid) return null;
              return (
                <Action key={proc} small tone={N.amber} onClick={() => triggerAction(
                  "kill_process", { pid: app.pid, name: proc },
                  `Kill Process: ${proc}`,
                  `Terminate ${proc} (PID ${app.pid}) immediately. This cannot be undone.`,
                  `taskkill /PID ${app.pid} /F`,
                  true,
                )}>Kill {proc}</Action>
              );
            })}
            {incident.ips.slice(0, 3).map((ip) => (
              <Action key={`bl-${ip}`} small quiet onClick={() => triggerAction(
                "add_blocklist", { ip },
                `Add ${ip} to Blocklist`,
                `Append ${ip} to data/blocklist.txt for persistent tracking. This does not automatically block the IP — use "Block IP" for that.`,
                `echo ${ip} >> data/blocklist.txt`,
                false,
              )}>Blocklist {ip}</Action>
            ))}
          </div>
        </Part>
      )}

      {!isResolved && (
        <div className="net-buttons">
          <Action small onClick={() => triggerAction(
            "capture_snapshot", {},
            "Capture System Snapshot",
            "Save the current process list and all active connections to data/snapshots/. Useful for forensic analysis.",
            "snapshot → data/snapshots/snapshot_{timestamp}.json",
            false,
          )}>Snapshot</Action>
          {incident.status === "OPEN" && <Action small tone={T.warning} onClick={() => soar.acknowledgeIncident(incident.id)}>Acknowledge</Action>}
          <Action small tone={N.green} onClick={() => soar.resolveIncident(incident.id)}>Resolve</Action>
        </div>
      )}
    </Fold>
  );
}

export function CorrelationRules({ soar }) {
  const { incidents } = soar;
  const withStatus = (status) => incidents.filter((i) => i.status === status);
  const unresolved = incidents.filter((i) => i.status !== "RESOLVED");
  const groups = [["OPEN INCIDENTS", withStatus("OPEN")], ["ACKNOWLEDGED", withStatus("ACKNOWLEDGED")], ["RESOLVED (LAST 10)", withStatus("RESOLVED")]];
  const columns = [
    { key: "id", label: "RULE", color: () => N.cyan },
    { key: "name", label: "NAME" },
    { key: "looks", label: "LOOKS FOR", color: () => N.textDim, render: (r) => <span style={{ whiteSpace: "normal" }}>{r.looks}</span> },
    { key: "severity", label: "SEVERITY", render: (r) => <Severity level={r.severity} /> },
    { key: "count", label: "UNRESOLVED", num: true, render: (r) => unresolved.filter((i) => i.source !== "playbook" && i.rule === r.id).length },
  ];
  return (
    <>
      <div className="net-tiles">
        <Tile label="OPEN" value={groups[0][1].length} color={T.danger} />
        <Tile label="ACKNOWLEDGED" value={groups[1][1].length} color={T.warning} />
        <Tile label="RESOLVED" value={groups[2][1].length} color={T.success} />
        {Object.keys(INC_SEV).map((sev) => [sev, unresolved.filter((i) => i.severity === sev).length]).filter(([, n]) => n > 0)
          .map(([sev, n]) => <Tile key={sev} label={sev} value={n} color={INC_SEV[sev].color} />)}
      </div>
      <Notice title="Alert-only mode.">The correlator groups and recommends, never executes. No traffic has been blocked automatically.</Notice>
      <Panel title="CORRELATION RULES" right="always on">
        <DataTable columns={columns} rows={RULES} rowKey={(r) => r.id} />
      </Panel>
      {incidents.length === 0 && <Panel title="INCIDENTS"><Empty>No incidents yet — the correlator is watching for patterns.</Empty></Panel>}
      {groups.filter(([, list]) => list.length > 0).map(([title, list]) => (
        <Panel key={title} title={title} right={list.length}>
          {list.map((inc) => <Incident key={inc.id} incident={inc} soar={soar} />)}
        </Panel>
      ))}
    </>
  );
}
