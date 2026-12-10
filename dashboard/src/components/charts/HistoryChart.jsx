import { useRef, useState } from "react";
import { useContainerWidth } from "../../hooks/useContainerWidth";
import { formatBytes } from "../../lib/format";
import { T } from "../../lib/theme";

// Deeper steps of the app's download/upload hues: solid bars need less light
// than thin lines. Checked for colour-blind separation on the panel colour.
export const BAR_DOWNLOAD = "#0891b2";
export const BAR_UPLOAD = "#8b5cf6";

const H = 220, TOP = 12, BOTTOM = 24, LEFT = 64, RIGHT = 8;
const PLOT_H = H - TOP - BOTTOM;
const GAP = 2;          // between stacked parts and between columns
const MAX_BAR = 24;

/** Round axis values in the unit that fits: 0, 50 MB, 100 MB, … */
function axisTicks(max) {
  let unit = 1;
  while (max / unit >= 1024) unit *= 1024;
  const rough = max / unit / 4;
  const pow = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * pow).find((s) => s >= rough) * unit;
  const ticks = [];
  for (let v = 0; v < max + step; v += step) ticks.push(v);
  return ticks;
}

function tickLabel(v) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${Number(v.toFixed(1))} ${units[i]}`;
}

/** Column with a rounded top and a square base. */
function columnPath(x, y, w, h, rounded) {
  const r = rounded ? Math.min(4, w / 2, h) : 0;
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

/**
 * Stacked columns of downloaded + uploaded bytes over time.
 *   series      [{ t (epoch s), recv, sent }]
 *   tickEvery   label every n-th column
 *   timeLabel   (t) => short axis label
 *   rangeLabel  (t) => full label of that column's period
 */
export function HistoryChart({ series, tickEvery, timeLabel, rangeLabel }) {
  const ref = useRef(null);
  const width = useContainerWidth(ref, 760);
  const [active, setActive] = useState(null);

  const max = Math.max(...series.map((s) => s.recv + s.sent), 1024);
  const ticks = axisTicks(max);
  const top = ticks[ticks.length - 1];
  const slot = (width - LEFT - RIGHT) / series.length;
  const barW = Math.max(1, Math.min(MAX_BAR, slot - GAP));
  const px = (v) => (v / top) * PLOT_H;
  const base = TOP + PLOT_H;
  const shown = active !== null ? series[active] : null;
  const tipLeft = active !== null ? LEFT + slot * (active + 0.5) : 0;

  return (
    <div ref={ref} style={{ position: "relative" }} onPointerLeave={() => setActive(null)}>
      <svg width={width} height={H} role="group" aria-label="Traffic over time" style={{ display: "block" }}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={LEFT} x2={width - RIGHT} y1={base - px(v)} y2={base - px(v)} stroke={T.panelBorder} strokeWidth={1} />
            <text x={LEFT - 8} y={base - px(v) + 4} textAnchor="end" fontSize={11} fontFamily={T.fontMono} fill={T.textMuted}>{tickLabel(v)}</text>
          </g>
        ))}
        {series.map((s, i) => {
          const x = LEFT + slot * i + (slot - barW) / 2;
          const down = px(s.recv), up = px(s.sent);
          const gap = down > 0 && up > GAP ? GAP : 0;
          return (
            <g key={s.t}>
              {down > 0 && <path d={columnPath(x, base - down, barW, down, up <= GAP)} fill={BAR_DOWNLOAD} />}
              {up > gap && <path d={columnPath(x, base - down - up, barW, up - gap, true)} fill={BAR_UPLOAD} />}
              {i % tickEvery === 0 && (
                <text x={LEFT + slot * (i + 0.5)} y={H - 6} textAnchor="middle" fontSize={11} fontFamily={T.fontMono} fill={T.textMuted}>{timeLabel(s.t)}</text>
              )}
              {/* The whole slot reacts, not just the painted bar */}
              <rect x={LEFT + slot * i} y={TOP} width={slot} height={PLOT_H} tabIndex={0} role="img"
                aria-label={`${rangeLabel(s.t)}: ${formatBytes(s.recv)} downloaded, ${formatBytes(s.sent)} uploaded`}
                fill={active === i ? "rgba(148,163,184,0.12)" : "transparent"} style={{ outline: "none" }}
                onPointerEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)} />
            </g>
          );
        })}
      </svg>
      {shown && (
        <div style={{
          position: "absolute", top: 0, pointerEvents: "none", zIndex: 5, whiteSpace: "nowrap",
          ...(tipLeft > width / 2 ? { right: width - tipLeft + slot / 2 + 8 } : { left: tipLeft + slot / 2 + 8 }),
          background: T.inset, border: `1px solid ${T.panelBorder}`, borderRadius: 8, padding: "8px 12px",
          fontSize: 12, boxShadow: "0 4px 20px rgba(0,0,0,0.6)",
        }}>
          <div style={{ fontSize: 11, color: T.textSecondary, marginBottom: 4 }}>{rangeLabel(shown.t)}</div>
          {[[BAR_DOWNLOAD, shown.recv, "downloaded"], [BAR_UPLOAD, shown.sent, "uploaded"]].map(([color, value, label]) => (
            <div key={label} style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span style={{ width: 12, height: 2, background: color }} />
              <span style={{ color: T.text, fontWeight: 700 }}>{formatBytes(value)}</span>
              <span style={{ color: T.textSecondary }}>{label}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
