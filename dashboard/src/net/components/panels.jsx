// Panels that appear on more than one page.
import { useState } from "react";
import { fmtBytes, fmtCount, fmtMs, fmtPct, fmtSpeed, NONE, orNone } from "../../shell/format";
import { N } from "../../shell/theme";
import { LineChart } from "../../shell/LineChart";
import { Field } from "../../shell/Controls";
import { AdminNotice, BarList, DataTable, Empty, Panel } from "../../shell/ui";

function Rate({ label, value, color }) {
  const text = fmtSpeed(value);
  return (
    <div style={{ marginBottom: 6 }}>
      <span className="net-label" style={{ fontSize: 15, color }}>{label}: </span>
      <span className={text === NONE ? "net-big net-none" : "net-big"} style={text === NONE ? undefined : { color }}>{text}</span>
    </div>
  );
}

export function Throughput({ traffic, height = 100 }) {
  return (
    <>
      <Rate label="DOWNLOAD" value={traffic.down} color={N.cyan} />
      <LineChart points={traffic.downHistory} color={N.cyan} height={height} format={fmtSpeed} floor={12500} label="Download" />
      <div style={{ height: 14 }} />
      <Rate label="UPLOAD" value={traffic.up} color={N.magenta} />
      <LineChart points={traffic.upHistory} color={N.magenta} height={height} format={fmtSpeed} floor={12500} label="Upload" />
    </>
  );
}

export function LossAndJitter({ ping, height = 80 }) {
  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
        <span className="net-label">JITTER</span><b>{fmtMs(ping.jitter)}</b>
      </div>
      <LineChart points={ping.jitterHistory} height={height} floor={5} format={fmtMs} label="Jitter" />
      <div style={{ display: "flex", justifyContent: "space-between", marginTop: 8 }}>
        <span className="net-label">PACKET LOSS</span>
        <b style={{ color: ping.loss > 0 ? N.amber : undefined }}>{fmtPct(ping.loss)}</b>
      </div>
    </>
  );
}

/** Share of each protocol over the last minute. */
export function Distribution({ traffic }) {
  const { protocols, unit } = traffic;
  if (!protocols) return <Empty>Not measured yet.</Empty>;
  const total = Object.values(protocols).reduce((sum, v) => sum + (v ?? 0), 0);
  const format = unit === "bytes" ? fmtBytes : fmtCount;
  const rows = ["TCP", "UDP", "ICMP", "DNS"].map((label) => {
    const value = protocols[label];
    return { label, value, text: `${format(value)} (${fmtPct(total ? (100 * value) / total : 0)})` };
  });
  return (
    <>
      <BarList rows={rows} />
      <div style={{ marginTop: 8, fontSize: 11, color: N.textFaint, lineHeight: 1.5 }}>
        {unit === "bytes"
          ? "Bytes in the last minute. DNS is plain DNS (port 53), not counted under UDP; encrypted DNS looks like any other traffic. Windows doesn't report ICMP bytes."
          : "Packets in the last minute, including those between programs on this PC. Bytes, and DNS on its own, need administrator rights."}
      </div>
    </>
  );
}

const STATE_COLOR = { ESTABLISHED: N.cyan, LISTEN: N.amber };

const SHOW = { all: "All", ESTABLISHED: "Connected", LISTEN: "Listening" };

/**
 * measured  whether TX/RX are being measured (they are never estimated)
 * admin     whether the backend has administrator rights; null = unknown
 */
export function ConnectionsPanel({ connections, measured, admin }) {
  const [show, setShow] = useState("all");
  const [search, setSearch] = useState("");
  const text = search.trim().toLowerCase();
  const rows = connections?.filter((c) => (show === "all" || c.state === show)
    && (!text || [c.local, c.remote, c.port, c.service, c.process].some((v) => String(v ?? "").toLowerCase().includes(text))));
  return (
    <Panel title="ACTIVE CONNECTIONS // THIS PC" right={connections ? `${fmtCount(rows.length)} of ${fmtCount(connections.length)} shown` : undefined}>
      <div className="net-form" style={{ marginBottom: 12 }}>
        {Object.entries(SHOW).map(([id, label]) => (
          <button key={id} className={show === id ? "net-btn" : "net-btn quiet"} aria-pressed={show === id} onClick={() => setShow(id)}>{label}</button>
        ))}
        <Field label="Find" value={search} onChange={setSearch} placeholder="app, address or port" />
      </div>
      <DataTable rows={rows} empty={connections ? "Nothing matches." : "Not loaded yet."} rowKey={(c) => `${c.protocol}${c.local}${c.remote}${c.pid}`} columns={[
        { key: "protocol", label: "TYPE" },
        { key: "local", label: "LOCAL ADDRESS" },
        { key: "remote", label: "FOREIGN ADDRESS" },
        { key: "port", label: "PORT", num: true },
        { key: "service", label: "SERVICE" },
        { key: "state", label: "STATE", color: (c) => STATE_COLOR[c.state] ?? N.textDim },
        { key: "txrx", label: "TX / RX", num: true, render: (c) => (c.tx === null ? NONE : `${fmtBytes(c.tx)} / ${fmtBytes(c.rx)}`) },
        { key: "process", label: "PROCESS", render: (c) => orNone(c.process) },
      ]} />
      <div style={{ marginTop: 10 }}>
        {admin === false && !measured
          ? <AdminNotice what="TX / RX per connection, and the process behind every connection." />
          : measured && <span style={{ color: N.textFaint, fontSize: 12 }}>TX / RX counts from when FlowState first saw the connection.</span>}
      </div>
    </Panel>
  );
}
