import { openLink } from "../lib/links";
import { formatRateDetailed } from "../lib/format";
import { PANEL, T, withAlpha } from "../lib/theme";
import { AppBandwidthBarsWithDrillIn } from "../components/charts/AppBandwidthBarsWithDrillIn";
import { EstimateNote } from "../components/EstimateNote";
import { GlobalConnectionMap } from "../components/charts/GlobalConnectionMap";
import { TrafficGraph } from "../components/charts/TrafficGraph";
import { TrendBadge } from "../components/charts/TrendBadge";

export function TrafficTab({ history, emptyText, measured, apps, blockedApps, connections, soarStats, incidents, graphContainerRef, graphWidth, toggleBlock, triggerAction, threatCount, openIncidentCount }) {
  // Smoothed rates: average last 5 polls to avoid 0-spike display
  const smoothRate = (field) => {
    if (history.length === 0) return 0;
    const s = history.slice(-5);
    return s.reduce((acc, h) => acc + (h[field] || 0), 0) / s.length;
  };
  const criticalIncidentCount = incidents.filter((i) => i.status === "OPEN" && i.severity === "CRITICAL").length;
  const _dlRate = formatRateDetailed(smoothRate("recv"));
  const _ulRate = formatRateDetailed(smoothRate("sent"));
  const statCards = [
    { label: "DOWNLOAD RATE", value: _dlRate.main, rateSub: _dlRate.sub, accent: T.download, trend: <TrendBadge history={history} field="recv" /> },
    { label: "UPLOAD RATE", value: _ulRate.main, rateSub: _ulRate.sub, accent: T.upload, trend: <TrendBadge history={history} field="sent" /> },
    { label: "ACTIVE APPS", value: apps.filter((a) => !blockedApps.has(a.name)).length, accent: T.apps, trend: null },
    { label: "CONNECTIONS", value: connections.length, accent: T.connections, trend: null },
    {
      label: "THREATS",
      value: threatCount,
      // grey when quiet; red while any connection matches a threat feed
      accent: threatCount > 0 ? T.danger : T.threats,
      trend: soarStats
        ? <div style={{ fontSize: 11, color: T.textSecondary, marginTop: 6 }}>{(soarStats.total_indicators || 0).toLocaleString()} indicators loaded</div>
        : <div style={{ fontSize: 11, color: T.textMuted, marginTop: 6 }}>no feeds loaded</div>,
    },
    {
      label: "INCIDENTS",
      value: openIncidentCount,
      accent: T.incidents,
      critical: criticalIncidentCount > 0,   // glows red
      trend: <div style={{ fontSize: 11, color: criticalIncidentCount > 0 ? T.incidents : T.textSecondary, marginTop: 6, fontWeight: criticalIncidentCount > 0 ? 700 : 400 }}>
        {criticalIncidentCount > 0 ? `${criticalIncidentCount} CRITICAL` : openIncidentCount > 0 ? "open incidents" : "all clear"}
      </div>,
    },
  ];

  return (
    <div>
      {/* Stat cards */}
      <div style={{ display: "flex", gap: 16, marginBottom: 16 }}>
        {statCards.map((card) => {
          const glow = card.critical
            ? `0 0 26px ${withAlpha(T.danger, 0.55)}, inset 0 0 22px ${withAlpha(T.danger, 0.18)}`
            : `0 0 18px ${card.accent}40`;
          return (
            <div key={card.label} style={{
              flex: 1, minWidth: 0, padding: "14px 18px", borderRadius: T.radius,
              border: `1.5px solid ${card.critical ? T.danger : card.accent}`,
              boxShadow: glow,
              background: `linear-gradient(160deg, ${withAlpha(card.accent, 0.14)} 0%, ${withAlpha(card.accent, 0.03)} 55%, ${T.panel} 100%)`,
            }}>
              <div style={{ fontFamily: T.fontLabel, fontSize: 11, fontWeight: 600, textTransform: "uppercase", color: T.textSecondary, letterSpacing: 1.5, marginBottom: 4 }}>{card.label}</div>
              <div style={{ fontFamily: T.fontMono, fontSize: 30, fontWeight: 700, lineHeight: 1.15, color: card.accent, textShadow: `0 0 14px ${card.accent}55`, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", fontVariantNumeric: "tabular-nums" }}>{card.value}</div>
              {card.rateSub && <div style={{ fontFamily: T.fontMono, fontSize: 11, color: withAlpha(card.accent, 0.7), marginTop: 2, fontVariantNumeric: "tabular-nums" }}>{card.rateSub}</div>}
              {card.trend}
            </div>
          );
        })}
      </div>

      {/* Real-time traffic graph */}
      <div ref={graphContainerRef} style={{ ...PANEL, padding: 16, marginBottom: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 10 }}>
          <div style={{ fontFamily: T.fontLabel, fontSize: 11, color: T.textSecondary, letterSpacing: 1 }}>REAL-TIME TRAFFIC <span style={{ color: T.textMuted, fontWeight: 400 }}>(last 2 min)</span></div>
          <div style={{ display: "flex", gap: 16, fontSize: 11 }}>
            <span><span style={{ display: "inline-block", width: 8, height: 8, borderRadius: "50%", background: T.download, marginRight: 4 }} />Download</span>
            <span><span style={{ display: "inline-block", width: 8, height: 8, borderRadius: "50%", background: T.upload, marginRight: 4 }} />Upload</span>
          </div>
        </div>
        <TrafficGraph history={history} width={graphWidth} height={260} emptyText={emptyText} />
      </div>

      {/* Per-app bandwidth bars with drill-in */}
      <div style={{ ...PANEL, padding: 16, marginBottom: 16 }}>
        <div style={{ fontFamily: T.fontLabel, fontSize: 11, color: T.textSecondary, letterSpacing: 1, marginBottom: 12 }}>
          TOP APPS BY BANDWIDTH <span style={{ color: T.textMuted, fontWeight: 400 }}>(per app · cyan = download, violet = upload)</span>
        </div>
        <EstimateNote measured={measured} />
        <AppBandwidthBarsWithDrillIn
          apps={apps}
          connections={connections}
          blockedApps={blockedApps}
          triggerAction={triggerAction}
          toggleBlock={toggleBlock}
        />
      </div>

      {/* Global connection map */}
      <div style={{ ...PANEL, padding: 16, marginBottom: 0 }}>
        <div style={{ fontFamily: T.fontLabel, fontSize: 11, color: T.textSecondary, letterSpacing: 1, marginBottom: 12 }}>
          GLOBAL CONNECTION MAP <span style={{ color: T.textMuted, fontWeight: 400 }}>(dot size = bandwidth · hover for details · click to inspect)</span>
        </div>
        <GlobalConnectionMap connections={connections} />
        <div style={{ fontSize: 11, color: T.textMuted, marginTop: 8 }}>
          Dots mark the country, or the data centre if its name gives it away ·{" "}
          <span style={{ color: T.accent, cursor: "pointer" }} onClick={() => openLink("https://db-ip.com")}>IP Geolocation by DB-IP</span>
        </div>
      </div>
    </div>
  );
}
