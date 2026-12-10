import { deviceName, fmtLink } from "../../shell/format";
import { N } from "../../shell/theme";
import { Icon } from "../../shell/Icon";

const W = 760, H = 440, CX = W / 2, CY = 205;
const MAX_SHOWN = 22;

const clip = (s, n = 18) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

/** Gateway in the middle, this PC on the left, everything else around it. */
function layout(devices) {
  const gateway = devices.find((d) => d.type === "gateway");
  const me = devices.find((d) => d.type === "this_pc");
  // Devices that are here come first, so a long history can't crowd them out
  const others = devices.filter((d) => d !== gateway && d !== me)
    .sort((a, b) => b.online - a.online).slice(0, MAX_SHOWN);
  const place = (d, angle, scale) => ({ d, x: CX + Math.cos(angle) * 285 * scale, y: CY + Math.sin(angle) * 152 * scale });
  const crowded = others.length > 9;
  return {
    gateway,
    nodes: [
      ...(me ? [place(me, Math.PI, 1)] : []),
      ...others.map((d, i) => place(d, Math.PI + ((i + 1) * 2 * Math.PI) / (others.length + 1), crowded && i % 2 ? 0.6 : 1)),
    ],
  };
}

function Node({ device, x, y, r, selected, onSelect }) {
  const unknown = !device.known;
  const color = unknown ? N.amber : device.type === "gateway" || device.type === "this_pc" ? N.cyan : N.textDim;
  const square = device.type === "this_pc";
  const shape = { fill: N.panel, stroke: color, strokeWidth: selected ? 4 : 2, style: { filter: `drop-shadow(0 0 ${selected ? 10 : 5}px ${color}88)` } };
  const choose = () => onSelect(device.mac);
  return (
    <g className="net-node" role="button" tabIndex={0} aria-pressed={selected} onClick={choose}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } }}
      aria-label={`${deviceName(device)}, ${device.ip}${unknown ? ", new or unknown device" : ""}`} opacity={device.online ? 1 : 0.5}>
      {square ? <rect x={x - r} y={y - r} width={2 * r} height={2 * r} rx={5} {...shape} /> : <circle cx={x} cy={y} r={r} {...shape} />}
      <g transform={`translate(${x - r * 0.62},${y - r * 0.62})`} style={{ color }}><Icon name={device.type} size={r * 1.24} /></g>
      {unknown && <path d={`M${x + r * 0.75},${y - r * 1.35}l9,16h-18zm0,6v5m0,2.4v.2`} fill={N.bg} stroke={N.amber} strokeWidth={1.8} strokeLinejoin="round" strokeLinecap="round" />}
      <text x={x} y={y + r + 17} textAnchor="middle" fontFamily={N.fontLabel} fontSize={15} fontWeight={700} fill={N.text}>{clip(deviceName(device))}</text>
      {/* The address, or if that is already the name: who made it */}
      {(deviceName(device) !== device.ip || device.vendor) && <text x={x} y={y + r + 32} textAnchor="middle" fontFamily={N.fontMono} fontSize={11.5} fill={N.textDim}>{deviceName(device) !== device.ip ? device.ip : clip(device.vendor, 20)}</text>}
    </g>
  );
}

/**
 * Devices found on this network. A line means only "on this network, reached
 * through the gateway". Windows can't tell which switch or access point a
 * device uses, so none are drawn. Only this PC's own link speed is known.
 */
export function TopologyMap({ devices, linkMbps, selected, onSelect }) {
  const { gateway, nodes } = layout(devices);
  const hidden = devices.length - nodes.length - (gateway ? 1 : 0);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", display: "block" }} role="group" aria-label="Devices on this network">
      {[60, 110, 165, 225, 290].map((r) => <ellipse key={r} cx={CX} cy={CY} rx={r * 1.15} ry={r * 0.72} fill="none" stroke={N.grid} />)}
      <path d={`M${CX},6V${H - 6}M20,${CY}H${W - 20}`} stroke={N.grid} />
      <path d={`M14,44V14H44M${W - 44},14H${W - 14}V44M14,${H - 44}V${H - 14}H44M${W - 44},${H - 14}H${W - 14}V${H - 44}`} fill="none" stroke={N.textFaint} strokeWidth={2} />
      {nodes.map(({ d, x, y }) => {
        const mine = d.type === "this_pc";
        const line = { x1: x, y1: y, x2: CX, y2: CY };
        return (
          <g key={d.mac}>
            <line {...line} stroke={d.known ? (mine ? N.cyan : N.line) : N.amber} strokeWidth={mine ? 2.5 : 1.5} strokeDasharray={d.online ? undefined : "4 5"} />
            {mine && <line {...line} className="net-flow" stroke={N.text} strokeWidth={3} strokeLinecap="round" />}
            {mine && linkMbps > 0 && (
              <g>
                <rect x={(x + CX) / 2 - 44} y={CY - 25} width={78} height={19} fill={N.panelHead} stroke={N.cyan} rx={2} />
                <text x={(x + CX) / 2 - 5} y={CY - 11} textAnchor="middle" fontFamily={N.fontMono} fontSize={12} fill={N.cyan}>{fmtLink(linkMbps)}</text>
              </g>
            )}
          </g>
        );
      })}
      {gateway && <Node device={gateway} x={CX} y={CY} r={34} selected={selected === gateway.mac} onSelect={onSelect} />}
      {nodes.map(({ d, x, y }) => <Node key={d.mac} device={d} x={x} y={y} r={d.type === "this_pc" ? 29 : 23} selected={selected === d.mac} onSelect={onSelect} />)}
      {hidden > 0 && <text x={W - 24} y={H - 24} textAnchor="end" fontFamily={N.fontMono} fontSize={12} fill={N.textDim}>+{hidden} more in the list below</text>}
    </svg>
  );
}
