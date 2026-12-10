import { useId, useRef, useState } from "react";
import { useContainerWidth } from "../hooks/useContainerWidth";
import { withAlpha } from "../lib/theme";
import { N } from "./theme";

function niceMax(v) {
  const pow = 10 ** Math.floor(Math.log10(v));
  return [1, 1.5, 2, 3, 5, 7.5, 10].map((m) => m * pow).find((m) => m >= v);
}

/**
 * One measurement over time.
 *   points   [{ t (epoch s), v }], v === null means "no answer": the line
 *            breaks there and an amber mark is drawn
 *   format   v → text, used for the scale and the tooltip
 *   slots    how many samples fill the width; newer ones enter from the right
 *   bare     no scale labels, for small panels
 */
export function LineChart({ points, color = N.cyan, height = 120, format = String, slots = 60, floor = 1, bare = false, gapText = "no reply", label }) {
  const ref = useRef(null);
  const width = useContainerWidth(ref, 300);
  const fill = useId();
  const [hover, setHover] = useState(null);

  const shown = points.slice(-slots);
  const left = bare ? 0 : 74;
  const w = Math.max(10, width - left - 1);
  const top = niceMax(Math.max(floor, ...shown.map((p) => p.v ?? 0)));
  const x = (i) => left + ((slots - shown.length + i) / (slots - 1)) * w;
  const y = (v) => height - 1 - (v / top) * (height - 8);

  // Unbroken runs of values
  const runs = [];
  shown.forEach((p, i) => {
    if (p.v === null) return;
    if (i === 0 || shown[i - 1].v === null) runs.push([]);
    runs[runs.length - 1].push([x(i), y(p.v)]);
  });
  const path = (run) => "M" + run.map((q) => q.map((n) => n.toFixed(1)).join(",")).join("L");

  const pick = (e) => {
    const px = e.clientX - ref.current.getBoundingClientRect().left;
    const i = Math.round(((px - left) / w) * (slots - 1)) - (slots - shown.length);
    setHover(i >= 0 && i < shown.length ? i : null);
  };
  const at = hover !== null && hover < shown.length ? shown[hover] : null;
  const latest = shown.at(-1);

  return (
    <div ref={ref} style={{ position: "relative" }} onPointerMove={pick} onPointerLeave={() => setHover(null)}>
      <svg width={width} height={height} role="img" style={{ display: "block", background: N.inset }}
        aria-label={`${label ?? "Chart"}: ${latest ? (latest.v === null ? gapText : format(latest.v)) : "no data yet"}`}>
        <defs>
          <linearGradient id={fill} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={color} stopOpacity="0.38" /><stop offset="1" stopColor={color} stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0, 0.25, 0.5, 0.75, 1].map((f) => <line key={f} x1={left} x2={left + w} y1={y(top * f)} y2={y(top * f)} stroke={N.grid} />)}
        {Array.from({ length: 13 }, (_, i) => <line key={i} x1={left + (w / 12) * i} x2={left + (w / 12) * i} y1={0} y2={height} stroke={N.grid} />)}
        {!bare && shown.length > 0 && [0, 0.5, 1].map((f) => (
          <text key={f} x={left - 6} y={Math.min(height - 3, Math.max(10, y(top * f) + 4))} textAnchor="end" fontSize={11} fontFamily={N.fontMono} fill={N.textFaint}>{format(top * f).replace(".0 ", " ")}</text>
        ))}
        {runs.map((run, i) => run.length === 1
          ? <circle key={i} cx={run[0][0]} cy={run[0][1]} r={2} fill={color} />
          : (
            <g key={i}>
              <path d={`${path(run)}L${run.at(-1)[0].toFixed(1)},${height}L${run[0][0].toFixed(1)},${height}Z`} fill={`url(#${fill})`} />
              <path d={path(run)} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" style={{ filter: `drop-shadow(0 0 4px ${withAlpha(color, 0.6)})` }} />
            </g>
          ))}
        {shown.map((p, i) => p.v === null && <rect key={p.t} x={x(i) - 1.5} y={height - 9} width={3} height={9} fill={N.amber} />)}
        {at && <line x1={x(hover)} x2={x(hover)} y1={0} y2={height} stroke={N.textDim} />}
        {at && at.v !== null && <circle cx={x(hover)} cy={y(at.v)} r={4} fill={color} stroke={N.inset} strokeWidth={2} />}
      </svg>
      {shown.length === 0 && <div style={{ position: "absolute", inset: 0, paddingLeft: left, display: "grid", placeItems: "center", color: N.textFaint, fontSize: 12 }}>no data yet</div>}
      {at && (
        <div style={{
          position: "absolute", top: 4, pointerEvents: "none", zIndex: 3, padding: "4px 8px", whiteSpace: "nowrap", fontSize: 12,
          background: N.panelHead, border: `1px solid ${N.line}`, ...(x(hover) > width / 2 ? { right: width - x(hover) + 8 } : { left: x(hover) + 8 }),
        }}>
          <b>{at.v === null ? gapText : format(at.v)}</b>{" "}
          <span style={{ color: N.textDim }}>{new Date(at.t * 1000).toLocaleTimeString()}</span>
        </div>
      )}
    </div>
  );
}
