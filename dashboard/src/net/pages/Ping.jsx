import { useState } from "react";
import { TargetForm } from "../../shell/Controls";
import { LineChart } from "../../shell/LineChart";
import { Panel, Notice, Tile } from "../../shell/ui";
import { fmtMs, fmtPct } from "../../shell/format";
import { N } from "../../shell/theme";

export function Ping({ net }) {
  const { actions, pingRun: run } = net;
  const [typed, setTyped] = useState(null);       // null: not edited yet
  const target = typed ?? run?.target ?? net.ping.target ?? "";
  const address = run?.ip && run.ip !== run.target ? `${run.target} [${run.ip}]` : run?.target;

  return (
    <>
      <Panel title="PING / ICMP" right={run && !run.error ? `${address} // ${run.sent} SENT // ${run.running ? "RUNNING" : "STOPPED"}` : undefined}>
        <TargetForm target={target} onTarget={setTyped} running={run?.running} startText="Start" stopText="Stop"
          onStart={actions && actions.startPing} onStop={actions && (() => actions.cancel(run))} />
      </Panel>
      {run?.error && <Notice tone="error" title="Ping failed.">{run.error}</Notice>}
      <div className="net-tiles">
        <Tile label="LATENCY NOW" value={run?.sent && run.ms === null ? "no reply" : fmtMs(run?.ms)} color={run?.sent && run.ms === null ? N.amber : N.cyan} />
        <Tile label="AVERAGE" value={fmtMs(run?.avg)} />
        <Tile label="JITTER" value={fmtMs(run?.jitter)} note="average change between replies" />
        <Tile label="PACKET LOSS" value={fmtPct(run?.loss)} color={run?.loss > 0 ? N.amber : N.green} />
      </div>
      <Panel title="LATENCY OVER TIME" right="one ping a second // amber mark = no reply">
        <LineChart points={run?.history ?? []} slots={120} height={200} floor={10} format={fmtMs} label="Latency" />
      </Panel>
      <Panel title="JITTER OVER TIME" right="change from the reply before">
        <LineChart points={run?.changes ?? []} slots={120} height={120} floor={5} format={fmtMs} label="Jitter" />
      </Panel>
    </>
  );
}
