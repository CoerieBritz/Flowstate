import { ActionBtn } from "../components/ActionBtn";
import { formatRate } from "../lib/format";
import { PANEL, T, withAlpha } from "../lib/theme";
import { Sparkline } from "../components/charts/Sparkline";

export function FirewallTab({ apps, appHistory, blockedApps, searchFilter, setSearchFilter, toggleBlock, triggerAction, onOpenBlocks }) {
  const filteredApps = apps.filter((a) => a.name.toLowerCase().includes(searchFilter.toLowerCase()));

  return (
    <div>
      {/* Blocked apps soon have no connections and leave the list below, so they get their own */}
      {blockedApps.size > 0 && (
        <div style={{ marginBottom: 16, padding: 16, ...PANEL }}>
          <div style={{ fontFamily: T.fontLabel, fontSize: 11, color: T.textSecondary, letterSpacing: 1.5, marginBottom: 10 }}>BLOCKED APPS (Windows Firewall rules)</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {[...blockedApps].map((name) => (
              <div key={name} style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 14px", borderRadius: 8, background: "rgba(239,68,68,0.06)", border: "1px solid rgba(239,68,68,0.2)" }}>
                <span style={{ color: T.danger, fontSize: 12 }}>🚫</span>
                <span style={{ flex: 1, fontSize: 12, color: "#fca5a5" }}>{name}</span>
                <ActionBtn icon="✅" label="Unblock" color={T.success} onClick={() => toggleBlock(name)} />
              </div>
            ))}
          </div>
        </div>
      )}
      <div style={{ marginBottom: 12 }}>
        <input type="text" placeholder="Search apps..." value={searchFilter} onChange={(e) => setSearchFilter(e.target.value)}
          style={{ width: "100%", padding: "8px 14px", borderRadius: 8, background: T.inset, border: `1px solid ${withAlpha(T.accent, 0.1)}`, color: T.text, fontSize: 12, fontFamily: "inherit", outline: "none", boxSizing: "border-box" }} />
      </div>
      {filteredApps.length === 0 ? (
        <div style={{ color: T.textMuted, fontSize: 12, padding: "20px 0" }}>{apps.length === 0 ? "Waiting for data…" : "No apps match."}</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          {filteredApps.map((app) => (
            <div key={app.name} style={{ display: "flex", alignItems: "center", gap: 12, padding: "12px 16px", ...PANEL }}>
              <span style={{ fontSize: 22 }}>{app.icon}</span>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 12, fontWeight: 600 }}>{app.name}</div>
                <div style={{ fontSize: 11, color: T.textSecondary }}>PID: {app.pid} · {app.connections} conns · ↓ {formatRate(app.recv)} · ↑ {formatRate(app.sent)}</div>
              </div>
              <Sparkline data={(appHistory[app.name] || []).slice(-60)} color={blockedApps.has(app.name) ? T.danger : T.accent} w={60} h={40} />
              {app.pid > 0 && (
                <ActionBtn icon="☠️" label="Kill" color={T.orange}
                  onClick={() => triggerAction(
                    "kill_process", { pid: app.pid, name: app.name },
                    `Kill Process: ${app.name}`,
                    `Terminate ${app.name} (PID ${app.pid}) immediately using taskkill /F.`,
                    `taskkill /PID ${app.pid} /F`,
                    true,
                  )}
                />
              )}
              {app.name !== "unknown" && <button onClick={() => toggleBlock(app.name)} style={{ padding: "6px 14px", borderRadius: 6, border: "none", background: blockedApps.has(app.name) ? "rgba(239,68,68,0.15)" : "rgba(34,197,94,0.15)", color: blockedApps.has(app.name) ? T.danger : T.success, fontSize: 11, fontWeight: 700, cursor: "pointer", fontFamily: "inherit", minWidth: 80 }}>
                {blockedApps.has(app.name) ? "🚫 BLOCKED" : "✓ ALLOWED"}
              </button>}
            </div>
          ))}
        </div>
      )}

      <div style={{ marginTop: 16, fontSize: 12, color: T.textSecondary }}>
        Blocked IP addresses and the blocklist are in FlowState-SOAR, under{" "}
        <button onClick={onOpenBlocks} style={{ padding: 0, border: "none", background: "none", color: T.accent, font: "inherit", textDecoration: "underline", cursor: "pointer" }}>Response Actions</button>.
      </div>
    </div>
  );
}
