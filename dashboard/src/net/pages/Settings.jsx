import { useState } from "react";
import { Action, Field } from "../../shell/Controls";
import { Panel, Notice } from "../../shell/ui";
import { N } from "../../shell/theme";

const ROUTER = "gateway";

export function Settings({ settings, onSave }) {
  const saved = settings?.net?.ping_target ?? ROUTER;
  // null: not edited since the last save, so show what is saved
  const [draft, setDraft] = useState(null);
  const target = draft ?? saved;
  const other = target !== ROUTER;
  const allowPublic = settings?.net?.allow_public_targets === true;

  const save = (e) => {
    e.preventDefault();
    onSave({ net: { ping_target: target.trim() } });
  };
  const option = (checked, choose, label, note) => (
    <label style={{ display: "flex", gap: 10, alignItems: "baseline", cursor: "pointer" }}>
      <input type="radio" name="ping-target" checked={checked} onChange={choose} style={{ accentColor: N.cyan }} />
      <span>{label}<br /><span style={{ color: N.textFaint, fontSize: 12 }}>{note}</span></span>
    </label>
  );

  return (
    <>
      <Panel title="STATUS STRIP PING">
        <form onSubmit={save} style={{ display: "grid", gap: 14, justifyItems: "start" }}>
          {option(!other, () => setDraft(ROUTER), "Your router", "Shows the health of your own network. Nothing leaves it.")}
          {option(other, () => setDraft(saved === ROUTER ? "" : saved), "Another address", "For example an internet server, to watch your internet connection. It gets one ping a second while FlowState-NET is open.")}
          <div className="net-form">
            {other && <Field label="Address or host name" value={target} onChange={setDraft} placeholder="1.1.1.1" maxLength={253} />}
            <Action type="submit" disabled={!onSave || !target.trim() || target.trim() === saved}>Save</Action>
          </div>
        </form>
      </Panel>
      <Panel title="PORT SCANNER">
        <label style={{ display: "flex", gap: 10, alignItems: "baseline", cursor: onSave ? "pointer" : "default" }}>
          <input type="checkbox" checked={allowPublic} disabled={!onSave} onChange={(e) => onSave({ net: { allow_public_targets: e.target.checked } })} style={{ accentColor: N.amber }} />
          <span>Allow scanning outside my local network<br /><span style={{ color: N.textFaint, fontSize: 12 }}>Off: only private addresses (10.x, 172.16–31.x, 192.168.x) and your own subnet.</span></span>
        </label>
        {allowPublic && (
          <div style={{ marginTop: 12 }}>
            <Notice tone="warning" title="This is on.">Only scan systems you own or have permission to test. Scanning others can be illegal and may break your provider's rules. One address at a time.</Notice>
          </div>
        )}
      </Panel>
      <Notice title="API keys">are in FlowState-SOAR, under Settings.</Notice>
    </>
  );
}
