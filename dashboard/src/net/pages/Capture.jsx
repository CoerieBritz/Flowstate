import { openLink } from "../../lib/links";
import { useState } from "react";
import { Action, Field } from "../../shell/Controls";
import { DataTable, Panel, Notice } from "../../shell/ui";
import { fmtBytes, fmtCount, orNone } from "../../shell/format";
import { N } from "../../shell/theme";

const EXAMPLES = ["port 53", "icmp", "tcp port 443", "not port 8765"];

function NpcapRequired() {
  return (
    <Panel title="PACKET CAPTURE // NPCAP REQUIRED">
      <div style={{ maxWidth: 640, lineHeight: 1.65 }}>
        <p style={{ marginTop: 0 }}><b style={{ color: N.amber }}>Npcap isn't installed on this PC.</b> Windows can't capture packets without it. Everything else in FlowState works as usual.</p>
        <p style={{ color: N.textDim }}>FlowState never installs it for you. If you want to capture packets, get it from its makers and run the installer yourself. This page will notice it by itself.</p>
        <Action onClick={() => openLink("https://npcap.com/")}>Open npcap.com ↗</Action>
      </div>
    </Panel>
  );
}

function statusText(c) {
  const state = c.running ? (c.listening ? "CAPTURING" : "STARTING") : "STOPPED";
  return `${state} // ${fmtCount(c.count)} PACKETS // ${fmtBytes(c.bytes)}`;
}

export function Capture({ net }) {
  const { actions, capture, npcap } = net;
  const [filter, setFilter] = useState(capture?.filter ?? "");
  if (npcap === false) return <NpcapRequired />;

  const usable = actions && npcap;
  const start = (e) => {
    e.preventDefault();
    if (usable) actions.startCapture(filter.trim());
  };
  return (
    <>
      <Notice title="Read-only.">Shows this PC's own traffic, including its contents. It stays in memory until you export it.</Notice>
      <Panel title="PACKET CAPTURE" right={capture ? statusText(capture) : undefined}>
        <form className="net-form" onSubmit={start}>
          <Field label="Filter (empty = everything)" value={filter} onChange={usable && !capture?.running ? setFilter : undefined} placeholder="port 53" maxLength={500} />
          <Action type="submit" disabled={!usable || capture?.running}>Start</Action>
          <Action quiet onClick={() => actions.cancel(capture)} disabled={!usable || !capture?.running}>Stop</Action>
          <Action quiet onClick={() => actions.exportCapture(capture)} disabled={!usable || !capture?.count || capture.saving}>Export .pcap</Action>
        </form>
        <div style={{ marginTop: 8, color: N.textFaint, fontSize: 12 }}>
          Examples:{" "}
          {EXAMPLES.map((x, i) => <span key={x}>{i > 0 && ", "}<button type="button" className="net-link" disabled={!usable || capture?.running} onClick={() => setFilter(x)}>{x}</button></span>)}
        </div>
        {capture?.error && <div role="alert" style={{ marginTop: 12, color: N.red }}>{capture.error}</div>}
        {capture?.full && <div style={{ marginTop: 12, color: N.amber }}>Stopped: the capture reached its size limit.</div>}
        {capture?.saved && <div style={{ marginTop: 12, overflowWrap: "anywhere" }}>Saved {fmtCount(capture.saved.packets)} packets to <b>{capture.saved.path}</b>. The file holds the full contents, so be careful who you share it with.</div>}
        {capture?.saveError && <div role="alert" style={{ marginTop: 12, color: N.red }}>{capture.saveError}</div>}
      </Panel>
      <Panel title="PACKETS" right={capture?.rows.length ? `newest first // last ${fmtCount(capture.rows.length)} of ${fmtCount(capture.count)}` : undefined}>
        <DataTable rows={capture?.rows} rowKey={(p) => p.no} empty={!capture ? "Nothing captured yet." : capture.running ? "Waiting for packets…" : "No packets matched."} columns={[
          { key: "no", label: "NO.", num: true }, { key: "time", label: "SECONDS", num: true, render: (p) => p.time.toFixed(4) },
          { key: "source", label: "SOURCE", render: (p) => orNone(p.source) }, { key: "destination", label: "DESTINATION", render: (p) => orNone(p.destination) },
          { key: "protocol", label: "PROTOCOL", color: () => N.cyan }, { key: "length", label: "BYTES", num: true }, { key: "info", label: "INFO" },
        ]} />
      </Panel>
    </>
  );
}
