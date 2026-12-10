import { useState } from "react";
import { INC_SEV } from "../../lib/colors";
import { Action } from "../../shell/Controls";
import { Dialog } from "../../shell/Dialog";
import { NONE } from "../../shell/format";
import { Empty, Panel, Tile } from "../../shell/ui";
import { N } from "../../shell/theme";
import { Fold, Part, Severity, Tag } from "../components/parts";
import { PlaybookEditor } from "../components/PlaybookEditor";

const TRIGGER_LABELS = {
  threat_flagged:  "Threat Flagged",
  bandwidth_spike: "Bandwidth Spike",
  new_process:     "New Process",
  port_scan:       "Port Scan",
};

function triggerPlainEnglish(pb) {
  if (pb.trigger_type === "threat_flagged")
    return `Fires when a connection is flagged by a local threat feed${pb.min_severity ? ` with severity ≥ ${pb.min_severity.toUpperCase()}` : ""}.`;
  if (pb.trigger_type === "bandwidth_spike")
    return "Fires when a process exceeds 2× its rolling 1-hour bandwidth average.";
  if (pb.trigger_type === "new_process")
    return "Fires when a process makes its first observed outbound connection.";
  if (pb.trigger_type === "port_scan")
    return `Fires when a single remote IP is seen connecting to ${pb.min_port_count || 5}+ distinct local ports.`;
  return pb.trigger_type;
}

function Pipeline({ pb }) {
  const actions = (pb.recommended_actions || []).length;
  const stages = [
    ["TRIGGER", TRIGGER_LABELS[pb.trigger_type] || pb.trigger_type, true],
    ["ENRICH", [pb.enrich_vt && "VirusTotal", pb.enrich_ab && "AbuseIPDB"].filter(Boolean).join(", ") || "None", pb.enrich_vt || pb.enrich_ab],
    ["CORRELATE", "Link to incidents", true],
    ["RECOMMEND", `${actions} action${actions !== 1 ? "s" : ""}`, actions > 0],
  ];
  return (
    <div className="net-tiles" style={{ gap: 8 }}>
      {stages.map(([label, detail, active], i) => (
        <div key={label} className="net-cut" style={{ "--cut": "8px", padding: "8px 12px", opacity: active ? 1 : 0.5 }}>
          <div className="net-label">{i > 0 && "→ "}{label}</div>
          <div style={{ color: active ? N.text : N.textFaint }}>{detail}</div>
        </div>
      ))}
    </div>
  );
}

function DryRun({ result }) {
  if (!result) return null;
  if (!result.would_fire) return <div style={{ color: N.green }}>Would not fire — no matches in current connections</div>;
  return (
    <div>
      <div style={{ color: N.amber, fontWeight: 600, marginBottom: 6 }}>Would fire — {result.matches.length} match{result.matches.length !== 1 ? "es" : ""}</div>
      <ul className="net-log">
        {result.matches.slice(0, 5).map((m, i) => (
          <li key={i}><span>{m.app || m.ip || NONE} → {m.host || m.ip || NONE}</span><span style={{ color: N.textFaint }}>{m.reason}</span></li>
        ))}
      </ul>
      {result.matches.length > 5 && <div style={{ color: N.textFaint }}>+{result.matches.length - 5} more</div>}
    </div>
  );
}

function Playbook({ pb, incidents, soar, wsReady, open, onToggleOpen, onEdit, onDelete }) {
  const { dryRunResults, dryRunLoading, dryRunPlaybook, togglePlaybook } = soar;
  const dryRun = dryRunResults[pb.name];
  const testing = dryRunLoading === pb.name;
  return (
    <Fold open={open} onToggle={onToggleOpen} color={pb.enabled ? N.green : undefined} dim={!pb.enabled}
      head={<>
        <span className="net-fold-text">
          <div><b>{pb.display_name}</b></div>
          <div>{pb.description}</div>
        </span>
        <Tag color={N.cyan}>{(TRIGGER_LABELS[pb.trigger_type] || pb.trigger_type).toUpperCase()}</Tag>
        <Severity level={pb.severity} />
        <span style={{ width: 200, textAlign: "right", fontSize: 12, color: N.textDim, whiteSpace: "nowrap" }}>
          {pb.times_triggered || 0} triggered · {incidents.length} incident{incidents.length !== 1 && "s"}
          {pb.last_triggered_at && <><br />last {new Date(pb.last_triggered_at * 1000).toLocaleTimeString()}</>}
        </span>
      </>}
      aside={<span className="net-buttons" style={{ flexWrap: "nowrap" }}>
        <Action small quiet={!pb.enabled} tone={pb.enabled ? N.green : undefined} disabled={!wsReady} aria-label={`${pb.display_name}: ${pb.enabled ? "on" : "off"}`}
          title={pb.enabled ? "Switch off" : "Switch on"} onClick={() => togglePlaybook(pb.name, !pb.enabled)}>{pb.enabled ? "ON" : "OFF"}</Action>
        <Action small quiet onClick={onEdit} aria-label={`Edit ${pb.display_name}`}>Edit</Action>
        <Action small tone={N.red} onClick={onDelete} aria-label={`Delete ${pb.display_name}`}>Delete</Action>
      </span>}>
      <div><b style={{ color: N.cyan }}>Trigger: </b>{triggerPlainEnglish(pb)}</div>
      <Part label="EXECUTION PIPELINE"><Pipeline pb={pb} /></Part>
      {pb.description && <div style={{ lineHeight: 1.6 }}>{pb.description}</div>}
      <div className="net-columns">
        <Part label="RECOMMENDED ACTIONS">
          <ol style={{ margin: 0, paddingLeft: 20, lineHeight: 1.6 }}>
            {(pb.recommended_actions || []).map((action, i) => <li key={i}>{action}</li>)}
          </ol>
        </Part>
        <Part label={`INCIDENTS GENERATED (${incidents.length})`}>
          {incidents.length === 0 ? <span style={{ color: N.textFaint }}>No incidents yet.</span> : (
            <ul className="net-log">
              {incidents.slice(0, 5).map((inc) => (
                <li key={inc.id}><Severity level={inc.severity} /><span style={{ flex: 1 }}>{inc.title}</span><span style={{ color: N.textFaint }}>{inc.status}</span></li>
              ))}
            </ul>
          )}
          {incidents.length > 5 && <div style={{ color: N.textFaint }}>+{incidents.length - 5} more under Correlation Rules</div>}
        </Part>
      </div>
      <div className="net-buttons">
        <Action small disabled={!wsReady || testing} onClick={() => dryRunPlaybook(pb.name)}>{testing ? "Testing…" : "Test playbook"}</Action>
        <span style={{ color: N.textFaint }}>Dry run — checks against current connections. No incidents created.{dryRun && ` Tested at ${new Date(dryRun.ts).toLocaleTimeString()}.`}</span>
      </div>
      <DryRun result={dryRun?.results?.find((res) => res.playbook_name === pb.name)} />
    </Fold>
  );
}

function Activity({ playbooks, entries }) {
  const [name, setName] = useState("");
  const [severity, setSeverity] = useState("");
  const [opened, setOpened] = useState(new Set());
  const shown = entries.filter((e) => (!name || e.playbook_name === name) && (!severity || e.severity === severity));
  const toggle = (i) => setOpened((prev) => {
    const next = new Set(prev);
    if (next.has(i)) next.delete(i); else next.add(i);
    return next;
  });
  return (
    <Panel title="PLAYBOOK ACTIVITY" right={`last ${shown.length} entries, resets on backend restart`}>
      <div className="net-buttons" style={{ marginBottom: 12 }}>
        <select className="net-input" aria-label="Playbook" value={name} onChange={(e) => setName(e.target.value)}>
          <option value="">All playbooks</option>
          {playbooks.map((pb) => <option key={pb.name} value={pb.name}>{pb.display_name}</option>)}
        </select>
        <select className="net-input" aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">All severities</option>
          {Object.keys(INC_SEV).map((level) => <option key={level} value={level}>{level}</option>)}
        </select>
      </div>
      {shown.length === 0 ? <Empty>{entries.length === 0 ? "No playbook activity yet." : "No entries match the filter."}</Empty> : shown.map((entry, i) => {
        const isNew = entry.result === "new_incident";
        return (
          <Fold key={i} open={opened.has(i)} onToggle={() => toggle(i)} color={isNew ? N.green : undefined}
            head={<>
              <span style={{ color: N.textFaint }}>{entry.time_str}</span>
              <span className="net-fold-text"><div>{entry.trigger_event}</div><div>{entry.playbook_display}</div></span>
              <Severity level={entry.severity} />
              <Tag color={isNew ? N.green : undefined}>{isNew ? "NEW INCIDENT" : "DEDUP"}</Tag>
              <span />
            </>}>
            <div>Incident ID: <span style={{ color: N.cyan }}>{entry.incident_id}</span> · Result: {isNew ? "New incident created" : "Merged into existing open incident"}</div>
          </Fold>
        );
      })}
    </Panel>
  );
}

export function Playbooks({ soar, wsReady }) {
  const { playbooks, incidents, playbookActivity } = soar;
  const [opened, setOpened] = useState(null);             // name of the open playbook
  const [editing, setEditing] = useState(null);           // { playbook }, playbook null for a new one
  const [deleting, setDeleting] = useState(null);         // name, while asking
  const generated = incidents.filter((i) => i.source === "playbook");

  return (
    <>
      <div className="net-tiles">
        <Tile label="PLAYBOOKS LOADED" value={playbooks.length} color={N.cyan} />
        <Tile label="ENABLED" value={playbooks.filter((p) => p.enabled).length} color={N.green} />
        <Tile label="INCIDENTS GENERATED" value={generated.length} color={N.amber} />
      </div>

      {editing && (
        <PlaybookEditor key={editing.playbook?.name ?? ""} playbook={editing.playbook} wsReady={wsReady} onCancel={() => setEditing(null)}
          onSave={(yaml, filename) => { soar.savePlaybook(yaml, filename); setEditing(null); }} />
      )}

      <Panel title="PLAYBOOK LIBRARY" right={
        <span className="net-buttons">
          <Action small quiet disabled={!wsReady} onClick={soar.reloadPlaybooks} title="Reload playbooks from disk">Reload</Action>
          <Action small disabled={!wsReady} onClick={() => setEditing({ playbook: null })}>Create new playbook</Action>
        </span>}>
        {playbooks.length === 0 && <Empty>No playbooks loaded. Add YAML files to playbooks/ or use "Create new playbook".</Empty>}
        {playbooks.map((pb) => (
          <Playbook key={pb.name} pb={pb} soar={soar} wsReady={wsReady} incidents={generated.filter((i) => i.playbook_name === pb.name)}
            open={opened === pb.name} onToggleOpen={() => setOpened(opened === pb.name ? null : pb.name)}
            onEdit={() => { setEditing({ playbook: pb }); setOpened(null); }} onDelete={() => setDeleting(pb.name)} />
        ))}
      </Panel>

      <Activity playbooks={playbooks} entries={playbookActivity} />

      {deleting && (
        <Dialog title={`Delete "${deleting}"?`} onClose={() => setDeleting(null)}>
          <p>This removes the YAML file permanently.</p>
          <div className="net-buttons">
            <Action quiet onClick={() => setDeleting(null)}>Cancel</Action>
            <Action tone={N.red} disabled={!wsReady} onClick={() => { soar.deletePlaybook(deleting); setDeleting(null); setOpened(null); }}>Delete</Action>
          </div>
        </Dialog>
      )}
    </>
  );
}
