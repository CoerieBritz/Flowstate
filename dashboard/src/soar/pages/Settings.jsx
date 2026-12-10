import { useState } from "react";
import { openLink } from "../../lib/links";
import { Action } from "../../shell/Controls";
import { Notice, Panel } from "../../shell/ui";
import { N } from "../../shell/theme";
import { Tag } from "../components/parts";

const KEYS = [
  { id: "virustotal_api_key", label: "VirusTotal API key", unset: "Not configured", note: "Free tier: 4 requests/min, 500/day.", site: "virustotal.com", url: "https://www.virustotal.com/gui/join-us" },
  { id: "abuseipdb_api_key", label: "AbuseIPDB API key", unset: "Not configured", note: "Free tier: 1 000 checks/day.", site: "abuseipdb.com", url: "https://www.abuseipdb.com/register" },
  { id: "urlhaus_auth_key", label: "URLhaus Auth-Key (abuse.ch)", unset: "Not configured — the URLhaus malware feed is off", note: "Needed to download the malware feed.", site: "auth.abuse.ch", url: "https://auth.abuse.ch/" },
];
const BLANK = Object.fromEntries(KEYS.map((k) => [k.id, ""]));

export function Settings({ soar, wsReady }) {
  const saved = soar.settings.threat_intel || {};      // keys arrive masked
  const [typed, setTyped] = useState(BLANK);           // blank = unchanged
  const [saving, setSaving] = useState(false);

  const save = (e) => {
    e.preventDefault();
    const entered = Object.entries(typed).map(([id, key]) => [id, key.trim()]).filter(([, key]) => key);
    soar.saveSettings({ threat_intel: { ...saved, ...Object.fromEntries(entered) } });
    setSaving(true);
    setTimeout(() => setSaving(false), 1500);
    setTyped(BLANK);
  };

  return (
    <>
      <Panel title="API KEYS">
        <p style={{ margin: "0 0 16px", color: N.textDim, lineHeight: 1.6 }}>
          Add your own API keys to enable live threat lookups. Free tiers are sufficient for personal use.
          Keys are stored locally in data/settings.json and only ever sent to the service they belong to.
        </p>
        <form onSubmit={save} style={{ display: "grid", gap: 18, maxWidth: 640 }}>
          {KEYS.map((k) => (
            <label key={k.id} style={{ display: "grid", gap: 5 }}>
              <span className="net-buttons"><span className="net-label">{k.label}</span>{saved[k.id] ? <Tag color={N.green}>KEY SET</Tag> : <Tag>NOT SET</Tag>}</span>
              <input className="net-input" type="password" autoComplete="new-password" value={typed[k.id]}
                placeholder={saved[k.id] ? "Enter new key to replace…" : "Paste your key…"}
                onChange={(e) => setTyped((t) => ({ ...t, [k.id]: e.target.value }))} />
              <span style={{ color: N.textFaint, fontSize: 12 }}>
                {saved[k.id] ? `Currently set: ${saved[k.id]}` : k.unset} · {k.note}{" "}
                <button type="button" className="net-link" onClick={() => openLink(k.url)}>Get a free key at {k.site} ↗</button>
              </span>
            </label>
          ))}
          <div className="net-buttons">
            <Action type="submit" disabled={!wsReady || saving}>{saving ? "Saving…" : "Save API keys"}</Action>
            <span style={{ color: N.textFaint }}>{wsReady ? "Keys are stored locally only." : "Backend offline"}</span>
          </div>
        </form>
      </Panel>
      <Notice title="The bandwidth alert limit">and the poll interval stay in FlowState's own Settings: they affect the whole app.</Notice>
    </>
  );
}
