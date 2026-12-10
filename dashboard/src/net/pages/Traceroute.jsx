import { useState } from "react";
import { TargetForm } from "../../shell/Controls";
import { DataTable, Panel, Notice } from "../../shell/ui";
import { fmtMs } from "../../shell/format";
import { N } from "../../shell/theme";

function outcome(trace) {
  const hops = `${trace.hops.length} HOP${trace.hops.length === 1 ? "" : "S"}`;
  return `${hops} // ${trace.running ? "RUNNING" : trace.reached ? "TARGET REACHED" : "STOPPED"}`;
}

export function Traceroute({ net }) {
  const { actions, trace } = net;
  const [typed, setTyped] = useState(null);
  const target = typed ?? trace?.target ?? "";
  const max = Math.max(...(trace?.hops.map((h) => h.ms ?? 0) ?? []), 1);
  const gaveUp = trace && !trace.running && !trace.error && !trace.reached && trace.hops.length > 0;

  return (
    <>
      <Panel title="TRACEROUTE">
        <TargetForm target={target} onTarget={setTyped} running={trace?.running} startText="Trace" stopText="Cancel"
          onStart={actions && actions.startTrace} onStop={actions && (() => actions.cancel(trace))} />
      </Panel>
      {trace?.error && <Notice tone="error" title="Trace failed.">{trace.error}</Notice>}
      {gaveUp && <Notice tone="warning" title="The target wasn't reached.">The trace was cancelled, or nothing further along the path answers pings.</Notice>}
      <Panel title={trace?.ip ? `PATH TO ${trace.target}${trace.ip === trace.target ? "" : ` [${trace.ip}]`}` : "PATH"} right={trace && !trace.error ? outcome(trace) : undefined}>
        <DataTable rows={trace?.hops} rowKey={(h) => h.ttl} empty={trace?.running ? "Waiting for the first hop…" : "No trace run yet."} columns={[
          { key: "ttl", label: "HOP", num: true },
          { key: "ip", label: "ADDRESS", render: (h) => h.ip ?? "no reply", color: (h) => (h.ip ? N.text : N.textFaint) },
          { key: "host", label: "NAME" },
          { key: "ms", label: "FASTEST OF 3", num: true, render: (h) => fmtMs(h.ms) },
          { key: "bar", label: "", render: (h) => <div className="net-bar" style={{ width: 220 }}><div style={{ width: `${((h.ms ?? 0) / max) * 100}%` }} /></div> },
        ]} />
      </Panel>
    </>
  );
}
