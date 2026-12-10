import { useState } from "react";
import { Action } from "../../shell/Controls";
import { Panel } from "../../shell/ui";
import { N } from "../../shell/theme";

function generatePlaybookYaml(f) {
  const slug = f.name || (f.display_name || "playbook").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  const lines = [
    `name: ${slug}`,
    `display_name: ${f.display_name || slug}`,
    `description: >`,
    `  ${(f.description || "").trim() || "No description."}`,
    `enabled: ${f.enabled !== false ? "true" : "false"}`,
    ``,
    `trigger:`,
    `  type: ${f.trigger_type || "threat_flagged"}`,
  ];
  if (f.trigger_type === "threat_flagged" && f.min_severity)
    lines.push(`  min_severity: ${f.min_severity}`);
  if (f.trigger_type === "port_scan")
    lines.push(`  min_port_count: ${f.min_port_count || 5}`);
  lines.push(
    ``, `enrichment:`,
    `  virustotal: ${f.enrich_vt ? "true" : "false"}`,
    `  abuseipdb: ${f.enrich_ab ? "true" : "false"}`,
    ``, `incident:`,
    `  severity: ${(f.severity || "MEDIUM").toUpperCase()}`,
    `  recommended_actions:`,
  );
  (f.recommended_actions || []).filter((a) => a.trim()).forEach((a) => {
    lines.push(`    - ${a.trim()}`);
  });
  if (!(f.recommended_actions || []).filter((a) => a.trim()).length)
    lines.push(`    - Review and investigate the flagged event`);
  return lines.join("\n") + "\n";
}

export function PlaybookEditor({ playbook, onSave, onCancel, wsReady }) {
  const isNew = !playbook;
  const [form, setForm] = useState(() => isNew ? {
    name: "", display_name: "", description: "", trigger_type: "threat_flagged",
    min_severity: "medium", min_port_count: 5,
    severity: "HIGH", enrich_vt: true, enrich_ab: false,
    enabled: true, recommended_actions: [""],
  } : {
    name:               playbook.name,
    display_name:       playbook.display_name,
    description:        playbook.description || "",
    trigger_type:       playbook.trigger_type || "threat_flagged",
    min_severity:       playbook.min_severity || "medium",
    min_port_count:     playbook.min_port_count || 5,
    severity:           playbook.severity || "HIGH",
    enrich_vt:          playbook.enrich_vt || false,
    enrich_ab:          playbook.enrich_ab || false,
    enabled:            playbook.enabled !== false,
    recommended_actions: playbook.recommended_actions?.length ? [...playbook.recommended_actions] : [""],
  });

  const slug = form.name || (form.display_name || "playbook").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  const filename = slug + ".yml";

  const setF = (key, val) => setForm((p) => ({ ...p, [key]: val }));
  const setAction = (i, val) => setF("recommended_actions", form.recommended_actions.map((a, j) => j === i ? val : a));
  const addAction = () => setF("recommended_actions", [...form.recommended_actions, ""]);
  const removeAction = (i) => setF("recommended_actions", form.recommended_actions.filter((_, j) => j !== i));

  return (
    <Panel title={isNew ? "CREATE NEW PLAYBOOK" : `EDIT: ${playbook.display_name}`} right={`playbooks/${filename}`}>
      <form style={{ display: "grid", gap: 16 }} onSubmit={(e) => { e.preventDefault(); onSave(generatePlaybookYaml({ ...form, name: slug }), filename); }}>
        <div className="net-columns">
          <Labelled text="Display name">
            <input className="net-input" value={form.display_name} onChange={(e) => setF("display_name", e.target.value)} placeholder="e.g. Suspicious Outbound Traffic" />
          </Labelled>
          <Labelled text="Trigger type">
            <select className="net-input" value={form.trigger_type} onChange={(e) => setF("trigger_type", e.target.value)}>
              <option value="threat_flagged">Threat Flagged</option>
              <option value="bandwidth_spike">Bandwidth Spike</option>
              <option value="new_process">New Process</option>
              <option value="port_scan">Port Scan</option>
            </select>
          </Labelled>
          {form.trigger_type === "threat_flagged" && (
            <div role="group" aria-label="Minimum threat severity">
              <div className="net-label" style={{ marginBottom: 4 }}>Minimum threat severity</div>
              <div className="net-buttons">
                {["low", "medium", "high"].map((level) => (
                  <Action key={level} small quiet aria-pressed={form.min_severity === level} onClick={() => setF("min_severity", level)}>{level.toUpperCase()}</Action>
                ))}
              </div>
            </div>
          )}
          {form.trigger_type === "port_scan" && (
            <Labelled text="Minimum ports to trigger">
              <input className="net-input" type="number" min={2} max={100} value={form.min_port_count} onChange={(e) => setF("min_port_count", Number(e.target.value))} />
            </Labelled>
          )}
        </div>

        <Labelled text="Description">
          <textarea className="net-input" rows={2} value={form.description} onChange={(e) => setF("description", e.target.value)} placeholder="What does this playbook detect and why…" />
        </Labelled>

        <div className="net-columns">
          <Labelled text="Incident severity">
            <select className="net-input" value={form.severity} onChange={(e) => setF("severity", e.target.value)}>
              {["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((level) => <option key={level} value={level}>{level}</option>)}
            </select>
          </Labelled>
          <div>
            <div className="net-label" style={{ marginBottom: 4 }}>Enrichment</div>
            <Check label="VirusTotal" checked={form.enrich_vt} onChange={(v) => setF("enrich_vt", v)} />
            <Check label="AbuseIPDB" checked={form.enrich_ab} onChange={(v) => setF("enrich_ab", v)} />
          </div>
          <div>
            <div className="net-label" style={{ marginBottom: 4 }}>Status</div>
            <Check label="Enabled" checked={form.enabled} onChange={(v) => setF("enabled", v)} />
          </div>
        </div>

        <div>
          <div className="net-label" style={{ marginBottom: 6 }}>Recommended actions</div>
          <div style={{ display: "grid", gap: 8, justifyItems: "start" }}>
            {form.recommended_actions.map((action, i) => (
              <div key={i} style={{ display: "flex", gap: 8, width: "100%", alignItems: "start" }}>
                <textarea className="net-input" style={{ flex: 1 }} rows={1} aria-label={`Action ${i + 1}`} value={action} onChange={(e) => setAction(i, e.target.value)} placeholder={`Action ${i + 1}…`} />
                <Action small quiet disabled={form.recommended_actions.length <= 1} onClick={() => removeAction(i)} aria-label={`Remove action ${i + 1}`}>Remove</Action>
              </div>
            ))}
            <Action small quiet onClick={addAction}>Add action</Action>
          </div>
        </div>

        <div className="net-buttons">
          <Action type="submit" disabled={!wsReady || !form.display_name.trim()}>{isNew ? "Create playbook" : "Save changes"}</Action>
          <Action quiet onClick={onCancel}>Cancel</Action>
        </div>
      </form>
    </Panel>
  );
}

function Labelled({ text, children }) {
  return <label style={{ display: "grid", gap: 4, alignContent: "start" }}><span className="net-label">{text}</span>{children}</label>;
}

function Check({ label, checked, onChange }) {
  return (
    <label style={{ display: "flex", gap: 8, alignItems: "center", cursor: "pointer", lineHeight: 1.8 }}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} style={{ accentColor: N.cyan }} />{label}
    </label>
  );
}
