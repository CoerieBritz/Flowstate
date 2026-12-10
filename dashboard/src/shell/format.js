// Formatting for FlowState-NET and FlowState-SOAR. Every function turns "not measured" into "—".
export const NONE = "—";
const missing = (v) => v === null || v === undefined || Number.isNaN(v);

function scaled(v, base, units, digits) {
  let i = 0;
  while (v >= base && i < units.length - 1) { v /= base; i++; }
  return `${v.toFixed(i === 0 ? 0 : digits)} ${units[i]}`;
}

/** Bytes per second → network speed in bits: "842.6 Mbps" */
export const fmtSpeed = (bytesPerSec) =>
  missing(bytesPerSec) ? NONE : scaled(bytesPerSec * 8, 1000, ["bps", "Kbps", "Mbps", "Gbps"], 1);

/** Adapter link speed, given in Mbps: "432 Mbps", "1 Gbps" */
export const fmtLink = (mbps) =>
  missing(mbps) || mbps <= 0 ? NONE : mbps >= 1000 ? `${Number((mbps / 1000).toFixed(1))} Gbps` : `${mbps} Mbps`;

export const fmtBytes = (b) => (missing(b) ? NONE : scaled(b, 1024, ["B", "KB", "MB", "GB", "TB"], 1));
export const fmtMs = (ms) => (missing(ms) ? NONE : `${ms < 10 ? ms.toFixed(1) : Math.round(ms)} ms`);
export const fmtPct = (p) => (missing(p) ? NONE : `${p.toFixed(p > 0 && p < 10 ? 1 : 0)}%`);
export const fmtCount = (n) => (missing(n) ? NONE : n.toLocaleString("en"));
export const fmtDuration = (s) => (s < 90 ? `${s} seconds` : `${Math.round(s / 60)} minutes`);
export const orNone = (v) => (missing(v) || v === "" ? NONE : v);

/** What to call a device: your name for it, its network name, or its address. */
export const deviceName = (d) => d.name || d.host || d.ip;

export function fmtWhen(ts) {
  if (missing(ts)) return NONE;
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
}
