import { openLink } from "../lib/links";
import { useEffect, useState } from "react";
import { BAR_DOWNLOAD, BAR_UPLOAD, HistoryChart } from "../components/charts/HistoryChart";
import { formatBytes } from "../lib/format";
import { PANEL, T, withAlpha } from "../lib/theme";

const HOUR = 3600, DAY = 86400;
const REFRESH_MS = 60_000;

const midnight = (daysAgo = 0) => {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() - daysAgo);
  return d.getTime() / 1000;
};
const nextHour = () => Math.ceil(Date.now() / 1000 / HOUR) * HOUR;

// step = minutes per column
const RANGES = [
  { id: "24h",       label: "Last 24 hours", step: 60,   tickEvery: 4, span: () => [nextHour() - DAY, nextHour()] },
  { id: "today",     label: "Today",         step: 60,   tickEvery: 4, span: () => [midnight(), midnight(-1)] },
  { id: "yesterday", label: "Yesterday",     step: 60,   tickEvery: 4, span: () => [midnight(1), midnight()] },
  { id: "7d",        label: "Last 7 days",   step: 360,  tickEvery: 4, span: () => [midnight(6), midnight(-1)] },
  { id: "30d",       label: "Last 30 days",  step: 1440, tickEvery: 5, span: () => [midnight(29), midnight(-1)] },
];
const STEP_NAME = { 60: "HOUR", 360: "6 HOURS", 1440: "DAY" };

const clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const day = (t) => new Date(t * 1000).toLocaleDateString([], { day: "numeric", month: "short" });

const regionNames = new Intl.DisplayNames(["en"], { type: "region" });
function countryName(code) {
  if (code === "LAN") return "Local network";
  if (!code || code === "??") return "Unknown";
  try { return regionNames.of(code); } catch { return code; }
}

const TH = { padding: "8px 12px", fontSize: 11, letterSpacing: 1.2, color: T.textSecondary, fontWeight: 600, textAlign: "left", whiteSpace: "nowrap", borderBottom: `1px solid ${T.panelBorder}` };
const TD = { padding: "7px 12px", fontSize: 12, borderBottom: "1px solid rgba(255,255,255,0.03)" };
const NUM = { textAlign: "right", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap", color: T.text };
const CLIP = { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" };
const HEADING = { fontFamily: T.fontLabel, fontSize: 11, fontWeight: 700, color: T.textSecondary, letterSpacing: 1.5 };

/**
 * What used the network, when, and who it talked to.
 *   result      last answer from the backend, or null
 *   onRequest   ({ request, start, end, bucket_minutes, app }) => void
 */
export function HistoryTab({ result, onRequest, wsReady }) {
  const [rangeId, setRangeId] = useState("24h");
  const [app, setApp] = useState(null);
  const range = RANGES.find((r) => r.id === rangeId);
  const request = `${rangeId}|${app ?? ""}`;

  useEffect(() => {
    if (!wsReady) return;
    const ask = () => {
      const [start, end] = RANGES.find((r) => r.id === rangeId).span();
      onRequest({ request, start, end, bucket_minutes: range.step, app });
    };
    ask();
    const timer = setInterval(ask, REFRESH_MS);
    return () => clearInterval(timer);
    // onRequest only wraps the socket; asking again whenever it is re-created would flood the backend
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request, wsReady]);

  const loading = result?.request !== request;
  // Keep showing the previous answer, dimmed, while the next one loads. Its
  // columns must be labelled by the range they were made for.
  const shownRange = RANGES.find((r) => r.id === result?.request?.split("|")[0]) ?? range;
  const data = result && !result.error ? result : null;
  const total = data?.series.reduce((a, s) => ({ recv: a.recv + s.recv, sent: a.sent + s.sent }), { recv: 0, sent: 0 });
  const maxApp = data?.apps.length ? data.apps[0].recv + data.apps[0].sent : 1;
  const estimated = data?.apps.some((a) => a.estimated > 0 && (!app || a.name === app));
  const [spanStart] = shownRange.span();

  const timeLabel = (t) => (shownRange.step < 360 ? clock(t) : day(t));
  const rangeLabel = (t) => (shownRange.step === 1440 ? day(t) : `${day(t)}, ${clock(t)}–${clock(t + shownRange.step * 60)}`);

  return (
    <div>
      {/* Filters: one row, they apply to everything below */}
      <div style={{ display: "flex", gap: 8, marginBottom: 16, flexWrap: "wrap", alignItems: "center" }}>
        {RANGES.map((r) => (
          <button key={r.id} onClick={() => setRangeId(r.id)} aria-pressed={r.id === rangeId} style={{
            padding: "6px 14px", borderRadius: 6, border: "none", cursor: "pointer", fontFamily: "inherit", fontSize: 12, fontWeight: 600,
            background: r.id === rangeId ? withAlpha(T.accent, 0.15) : "rgba(255,255,255,0.04)",
            color: r.id === rangeId ? T.accent : T.textSecondary,
          }}>{r.label}</button>
        ))}
        {app && (
          <button onClick={() => setApp(null)} title="Show all apps" style={{
            marginLeft: 8, padding: "6px 14px", borderRadius: 6, cursor: "pointer", fontFamily: "inherit", fontSize: 12, fontWeight: 600,
            background: "transparent", border: `1px solid ${withAlpha(T.accent, 0.4)}`, color: T.text,
          }}>{app} ✕</button>
        )}
      </div>

      {result?.error && !loading && <div style={{ color: T.danger, fontSize: 12, marginBottom: 12 }}>{result.error}</div>}
      {!data ? (
        !result?.error && <div style={{ color: T.textMuted, fontSize: 12, padding: "20px 0" }}>{wsReady ? "Loading history…" : "Backend offline"}</div>
      ) : (
        <div style={{ opacity: loading ? 0.5 : 1, transition: "opacity 0.15s" }}>
          {/* ── Traffic over time ─────────────────────────────── */}
          <div style={{ ...PANEL, padding: 16, marginBottom: 16 }}>
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 12, marginBottom: 10 }}>
              <div style={HEADING}>TRAFFIC PER {STEP_NAME[shownRange.step]}</div>
              <div style={{ display: "flex", gap: 18, fontSize: 12, color: T.textSecondary }}>
                {[[BAR_DOWNLOAD, "Downloaded", total.recv], [BAR_UPLOAD, "Uploaded", total.sent]].map(([color, label, value]) => (
                  <span key={label} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <span style={{ width: 10, height: 10, borderRadius: 2, background: color }} />
                    {label} <span style={{ color: T.text, fontWeight: 700 }}>{formatBytes(value)}</span>
                  </span>
                ))}
              </div>
            </div>
            <HistoryChart series={data.series} tickEvery={shownRange.tickEvery} timeLabel={timeLabel} rangeLabel={rangeLabel} />
            {estimated && (
              <div style={{ fontSize: 11, color: T.warning, marginTop: 8 }}>
                ⚠ Includes estimates, recorded while FlowState was not running as administrator.
              </div>
            )}
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(420px, 100%), 1fr))", gap: 16, alignItems: "start" }}>
            {/* ── Apps ────────────────────────────────────────── */}
            <div style={{ ...PANEL, overflow: "clip" }}>
              <div style={{ ...HEADING, padding: "14px 12px 6px" }}>APPS <span style={{ color: T.textMuted, fontWeight: 400 }}>· click one to see only its traffic</span></div>
              {data.apps.length === 0 ? (
                <div style={{ color: T.textMuted, fontSize: 12, padding: 12 }}>No traffic recorded in this period.</div>
              ) : (
                <div style={{ maxHeight: 460, overflow: "auto" }}>
                  <table className="fs-table" style={{ width: "100%", borderCollapse: "collapse", tableLayout: "fixed" }}>
                    <thead><tr><th style={TH}>App</th><th style={{ ...TH, textAlign: "right", width: 105 }}>Downloaded</th><th style={{ ...TH, textAlign: "right", width: 95 }}>Uploaded</th></tr></thead>
                    <tbody>
                      {data.apps.map((a) => (
                        <tr key={a.name} style={{ background: a.name === app ? withAlpha(T.accent, 0.08) : "transparent" }}>
                          <td style={TD}>
                            <button onClick={() => setApp(a.name === app ? null : a.name)} title={a.name} style={{ ...CLIP, display: "block", width: "100%", padding: 0, border: "none", background: "none", textAlign: "left", color: T.text, fontFamily: "inherit", fontSize: 12, fontWeight: 600, cursor: "pointer" }}>{a.name}</button>
                            <div style={{ height: 3, marginTop: 4, borderRadius: 2, width: `${Math.max(1, ((a.recv + a.sent) / maxApp) * 100)}%`, background: T.textMuted }} />
                          </td>
                          <td style={{ ...TD, ...NUM }}>{formatBytes(a.recv)}</td>
                          <td style={{ ...TD, ...NUM }}>{formatBytes(a.sent)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* ── Destinations ────────────────────────────────── */}
            <div style={{ ...PANEL, overflow: "clip" }}>
              <div style={{ ...HEADING, padding: "14px 12px 6px" }}>CONTACTED {app ? <span style={{ color: T.textMuted, fontWeight: 400 }}>· by {app}</span> : null}</div>
              {(data.destinations_since === null || data.destinations_since > spanStart) && (
                <div style={{ fontSize: 11, color: T.textMuted, padding: "0 12px 8px" }}>
                  {data.destinations_since === null
                    ? "Addresses are recorded from now on; none yet."
                    : `Addresses have been recorded since ${day(data.destinations_since)}, ${clock(data.destinations_since)}.`}
                </div>
              )}
              {data.destinations.length > 0 && (
                <div style={{ maxHeight: 460, overflow: "auto" }}>
                  <table className="fs-table" style={{ width: "100%", borderCollapse: "collapse", tableLayout: "fixed" }}>
                    <thead><tr><th style={TH}>Address</th><th style={{ ...TH, width: 120 }}>Country</th><th style={{ ...TH, textAlign: "right", width: 90 }}>Traffic</th><th style={{ ...TH, textAlign: "right", width: 110 }}>Last used</th></tr></thead>
                    <tbody>
                      {data.destinations.map((d) => (
                        <tr key={d.ip}>
                          <td style={TD} title={`${d.host}\n${d.ip}\nUsed by: ${d.apps.join(", ")}`}>
                            <div style={{ ...CLIP, color: T.text }}>{d.host}</div>
                            <div style={{ ...CLIP, color: T.textMuted, fontSize: 11 }}>{!app ? d.apps.join(", ") : d.host === d.ip ? "no name" : d.ip}</div>
                          </td>
                          <td style={{ ...TD, ...CLIP, color: T.textSecondary }} title={countryName(d.country)}>{countryName(d.country)}</td>
                          <td style={{ ...TD, ...NUM }} title={`↓ ${formatBytes(d.recv)}  ↑ ${formatBytes(d.sent)}`}>{formatBytes(d.recv + d.sent)}</td>
                          <td style={{ ...TD, ...NUM, color: T.textSecondary }}>{day(d.last)} {clock(d.last).slice(0, 2)}h</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {data.more_destinations && <div style={{ fontSize: 11, color: T.textMuted, padding: 12 }}>Only the {data.destinations.length} addresses with the most traffic are listed.</div>}
                </div>
              )}
              <div style={{ fontSize: 11, color: T.textMuted, padding: "8px 12px 12px" }}>
                Countries:{" "}
                <span style={{ color: T.accent, cursor: "pointer" }} onClick={() => openLink("https://db-ip.com")}>IP Geolocation by DB-IP</span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
