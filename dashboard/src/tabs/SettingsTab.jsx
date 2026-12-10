import { APP_VERSION } from "../lib/version";
import { useState, useEffect } from "react";
import { INPUT_STYLE } from "../lib/styles";
import { PANEL, T, withAlpha } from "../lib/theme";

// ════════════════════════════════════════════════════════════════════
// SETTINGS TAB
// ════════════════════════════════════════════════════════════════════

function SettingsSection({ title, children }) {
  return (
    <div style={{
      marginBottom: 24, padding: "20px 24px", ...PANEL,
    }}>
      <div style={{ fontFamily: T.fontLabel, fontSize: 11, color: T.textSecondary, letterSpacing: 2, marginBottom: 16, fontWeight: 700 }}>
        {title}
      </div>
      {children}
    </div>
  );
}

function SettingsField({ label, hint, children }) {
  return (
    <div style={{ marginBottom: 14 }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8, marginBottom: 6 }}>
        <label style={{ fontSize: 11, color: T.textSecondary, fontWeight: 600 }}>{label}</label>
        {hint && <span style={{ fontSize: 11, color: T.textMuted }}>{hint}</span>}
      </div>
      {children}
    </div>
  );
}

export function SettingsTab({ settings, onSave, onOpenSoar, wsReady }) {
  // Draft mirrors settings; user edits draft, saves to backend
  const [draft, setDraft]     = useState(() => settings);
  const [saving, setSaving]   = useState(false);

  // Sync draft when settings change from backend
  useEffect(() => { setDraft(settings); }, [settings]);

  const set = (section, key, value) =>
    setDraft((prev) => ({
      ...prev,
      [section]: { ...prev[section], [key]: value },
    }));

  const handleSave = (section) => {
    onSave({ [section]: draft[section] });
    setSaving(true);
    setTimeout(() => setSaving(false), 1500);
  };

  const alerts    = draft.alerts        || {};
  const display   = draft.display       || {};

  return (
    <div style={{ maxWidth: 760 }}>

      {/* ── Alert Thresholds ─────────────────────────────────────── */}
      <SettingsSection title="ALERT THRESHOLDS">
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
          <SettingsField label="Bandwidth alert threshold (MB/hr)" hint="per app">
            <input
              type="number" min={1} max={10000}
              value={alerts.bandwidth_threshold_mb ?? 100}
              onChange={(e) => set("alerts", "bandwidth_threshold_mb", Number(e.target.value))}
              style={INPUT_STYLE}
            />
          </SettingsField>
          <SettingsField label="Poll interval (seconds)" hint="1–10">
            <input
              type="number" min={1} max={10} step={0.5}
              value={alerts.poll_interval_seconds ?? 1}
              onChange={(e) => set("alerts", "poll_interval_seconds", Number(e.target.value))}
              style={INPUT_STYLE}
            />
          </SettingsField>
        </div>
        <SaveRow onSave={() => handleSave("alerts")} wsReady={wsReady} saving={saving} />
      </SettingsSection>

      {/* ── Display Settings ─────────────────────────────────────── */}
      <SettingsSection title="DISPLAY SETTINGS">
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
          <SettingsField label="Max connections shown" hint="per poll">
            <input
              type="number" min={10} max={1000}
              value={display.max_connections_shown ?? 100}
              onChange={(e) => set("display", "max_connections_shown", Number(e.target.value))}
              style={INPUT_STYLE}
            />
          </SettingsField>
          <SettingsField label="Max apps shown" hint="per poll">
            <input
              type="number" min={5} max={200}
              value={display.max_apps_shown ?? 30}
              onChange={(e) => set("display", "max_apps_shown", Number(e.target.value))}
              style={INPUT_STYLE}
            />
          </SettingsField>
        </div>
        <SaveRow onSave={() => handleSave("display")} wsReady={wsReady} saving={saving} />
      </SettingsSection>

      {/* ── Moved to FlowState-SOAR ──────────────────────────────── */}
      <SettingsSection title="API KEYS AND THREAT FEEDS">
        <div style={{ fontSize: 12, color: T.textSecondary, lineHeight: 1.7 }}>
          These are in FlowState-SOAR: <SoarLink onClick={() => onOpenSoar("settings")}>API keys</SoarLink>{" "}
          and <SoarLink onClick={() => onOpenSoar("intel")}>threat feeds</SoarLink>.
        </div>
      </SettingsSection>

      {/* ── About ────────────────────────────────────────────────── */}
      <SettingsSection title="ABOUT FLOWSTATE">
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div style={{
              width: 40, height: 40, borderRadius: 10,
              background: "linear-gradient(135deg,#0ea5e9,#06b6d4)",
              display: "flex", alignItems: "center", justifyContent: "center",
              fontSize: 20, color: T.panel, fontWeight: 900,
            }}>⚡</div>
            <div>
              <div style={{ fontFamily: T.fontLabel, fontSize: 14, fontWeight: 700, color: T.accent, letterSpacing: 1 }}>FLOWSTATE</div>
              <div style={{ fontFamily: T.fontLabel, fontSize: 11, color: T.textMuted, letterSpacing: 1.5 }}>
                v{APP_VERSION} · LOCAL NETWORK MONITOR
              </div>
            </div>
          </div>

          <div style={{
            padding: "12px 16px", borderRadius: 8,
            background: withAlpha(T.accent, 0.05), border: `1px solid ${withAlpha(T.accent, 0.12)}`,
            fontSize: 11, color: T.textSecondary, lineHeight: 1.8,
          }}>
            Made for the community — add your own API keys to enable live threat lookups.
            All monitoring is local. No data leaves your machine. Alert-only SOAR:
            nothing is blocked without your explicit confirmation.
          </div>

          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            {[
              { label: "⭐ GitHub", color: T.warning },
              { label: "📄 MIT License", color: T.success },
              { label: "🛡️ Alert-Only Mode", color: T.accent },
            ].map((b) => (
              <span key={b.label} style={{
                padding: "5px 12px", borderRadius: 6, fontSize: 11, fontWeight: 600,
                background: `${b.color}12`, border: `1px solid ${b.color}30`, color: b.color,
              }}>
                {b.label}
              </span>
            ))}
          </div>

          <div style={{ fontSize: 11, color: "#334155", marginTop: 4 }}>
            Stack: Python 3.10+ · psutil · websockets · React 18 · Vite · d3
          </div>
        </div>
      </SettingsSection>
    </div>
  );
}

function SoarLink({ onClick, children }) {
  return <button onClick={onClick} style={{ padding: 0, border: "none", background: "none", color: T.accent, font: "inherit", textDecoration: "underline", cursor: "pointer" }}>{children}</button>;
}

// Small inline save row used inside threshold/display sections
function SaveRow({ onSave, wsReady, saving }) {
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 8 }}>
      <button
        disabled={!wsReady || saving}
        onClick={onSave}
        style={{
          padding: "7px 18px", borderRadius: 7, border: "none",
          cursor: wsReady ? "pointer" : "not-allowed",
          background: "linear-gradient(135deg,#0ea5e9,#0284c7)", color: "#fff",
          fontSize: 11, fontWeight: 700, fontFamily: "inherit",
          opacity: wsReady ? 1 : 0.5,
        }}
      >
        {saving ? "Saving…" : "Save"}
      </button>
    </div>
  );
}
