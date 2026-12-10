import { useEffect, useState } from "react";
import { Action, Field } from "../../shell/Controls";
import { Dialog } from "../../shell/Dialog";
import { ConnectionsPanel } from "../components/panels";
import { DataTable, Panel, Notice } from "../../shell/ui";
import { deviceName, fmtCount, fmtDuration, fmtMs } from "../../shell/format";
import { N } from "../../shell/theme";

const REFRESH = 2000;       // ms between looks at the connection table

/** Asked before every scan. It shows what the backend worked out, not what was typed. */
function ConfirmScan({ plan, onScan, onClose }) {
  return (
    <Dialog title={plan.public ? "Scan outside your local network?" : "Start this scan?"} onClose={onClose}>
      <dl className="net-facts">
        <dt>Target</dt><dd>{plan.target}{plan.typed !== plan.target && ` (${plan.typed})`}</dd>
        <dt>Addresses</dt><dd>{fmtCount(plan.hosts)}</dd>
        <dt>Ports each</dt><dd>{fmtCount(plan.ports)}</dd>
        <dt>Takes up to</dt><dd>{fmtDuration(plan.seconds)}</dd>
      </dl>
      {plan.public
        ? <Notice tone="warning" title="This is not on your own network.">Only scan systems you own or have permission to test. Scanning others can be illegal, and their owner can see your address.</Notice>
        : <p>FlowState will open a connection to each port and close it again. Only scan devices that are yours or that you may test.</p>}
      <div className="net-form" style={{ justifyContent: "flex-end", marginTop: 16 }}>
        <Action quiet onClick={onClose}>Don't scan</Action>
        <Action onClick={onScan}>{plan.public ? "I have permission, scan" : "Scan"}</Action>
      </div>
    </Dialog>
  );
}

function progressText(scan) {
  const state = scan.running ? "SCANNING" : scan.error ? "FAILED" : scan.done === scan.total && scan.total ? "FINISHED" : "STOPPED";
  return <>{state} [{scan.target}] // {fmtCount(scan.done)} OF {scan.total === null ? "…" : fmtCount(scan.total)} CHECKED // <b style={{ color: N.green }}>{scan.open.length} OPEN</b></>;
}

export function PortScan({ net, settings }) {
  const { actions, scan, scanPlan } = net;
  const [target, setTarget] = useState(scan?.target ?? "");
  const [ports, setPorts] = useState("common");
  const allowPublic = settings?.net?.allow_public_targets;
  const pct = scan?.total ? Math.round((scan.done / scan.total) * 100) : 0;

  const load = actions?.loadConnections;
  useEffect(() => {
    if (!load) return;
    load();
    const timer = setInterval(load, REFRESH);
    return () => clearInterval(timer);
  }, [load]);

  const ask = (e) => {
    e.preventDefault();
    actions.planScan(target.trim(), ports.trim());
  };

  return (
    <>
      {allowPublic
        ? <Notice tone="warning" title="Scanning other networks is switched on.">Only scan systems you own or have permission to test. You can switch it off in Settings.</Notice>
        : <Notice title="Your own network only.">Other targets are switched off in Settings. Every scan asks for confirmation first.</Notice>}
      <Panel title="PORT SCANNER // TCP CONNECT">
        <form className="net-form" onSubmit={ask}>
          <Field label="Device, address or range" value={target} onChange={actions && setTarget} placeholder="192.168.1.10" maxLength={253} list="net-devices" />
          <datalist id="net-devices">{net.devices?.map((d) => <option key={d.mac} value={d.ip}>{deviceName(d)}</option>)}</datalist>
          <Field label="Ports" value={ports} onChange={actions && setPorts} placeholder="common" maxLength={500} title="common, or for example 22, 80, 8000-8100" />
          <Action type="submit" disabled={!actions || !target.trim() || !ports.trim() || scan?.running}>Scan…</Action>
          <Action quiet onClick={() => actions.cancel(scan)} disabled={!actions || !scan?.running}>Cancel scan</Action>
        </form>
        <div style={{ marginTop: 8, color: N.textFaint, fontSize: 12 }}>Ports: “common” covers what home and office devices usually use. Or type your own, like 22, 80, 1-1024.</div>
        {scanPlan?.error && <div role="alert" style={{ marginTop: 12, color: N.red }}>{scanPlan.error}</div>}
        {scan && (
          <div style={{ marginTop: 14 }}>
            <div style={{ marginBottom: 6 }}>{progressText(scan)}</div>
            <div className="net-bar" role="progressbar" aria-label="Scan progress" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><div style={{ width: `${pct}%` }} /></div>
            {scan.error && <div role="alert" style={{ marginTop: 10, color: N.red }}>{scan.error}</div>}
          </div>
        )}
      </Panel>
      <Panel title="OPEN PORTS" right={scan ? "a port not listed is closed, or stayed silent" : undefined}>
        <DataTable rows={scan?.open} rowKey={(p) => `${p.ip}:${p.port}`} empty={!scan ? "No scan run yet." : scan.running ? "None found so far." : "No open ports found."} columns={[
          { key: "ip", label: "ADDRESS" }, { key: "port", label: "PORT", num: true }, { key: "service", label: "USUALLY USED FOR" },
          { key: "ms", label: "ANSWERED IN", num: true, render: (p) => fmtMs(p.ms) },
        ]} />
      </Panel>
      <ConnectionsPanel connections={net.connections} measured={net.connections?.some((c) => c.tx !== null)} admin={net.admin} />
      {scanPlan && !scanPlan.error && scanPlan.target && (
        <ConfirmScan plan={scanPlan} onClose={actions.dropPlan} onScan={() => actions.startScan(scanPlan)} />
      )}
    </>
  );
}
