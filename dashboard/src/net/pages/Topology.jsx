import { useEffect, useState } from "react";
import { Action, Field } from "../../shell/Controls";
import { Distribution, Throughput } from "../components/panels";
import { TopologyMap } from "../components/TopologyMap";
import { Empty, Panel, Notice } from "../../shell/ui";
import { deviceName, fmtWhen, NONE, orNone } from "../../shell/format";
import { N } from "../../shell/theme";

const CHECK_EVERY = 60_000;     // ms between quiet checks while this page is open

const vendorText = (d) => (d.privateMac ? "hidden (private address)" : orNone(d.vendor));

function DeviceCard({ device: d, selected, onSelect }) {
  return (
    <button className={`net-cut net-card${d.known ? "" : " unknown"}${selected ? " selected" : ""}`} aria-pressed={selected} onClick={() => onSelect(d.mac)}>
      <b style={{ color: d.known ? N.text : N.amber }}>{deviceName(d)}</b>
      {!d.known && <span style={{ color: N.amber, fontSize: 11 }}> ⚠ NEW / UNKNOWN</span>}
      <dl>
        <dt>IP</dt><dd>{d.ip}</dd>
        <dt>MAC</dt><dd>{d.mac}</dd>
        <dt>Vendor</dt><dd title={vendorText(d)}>{vendorText(d)}</dd>
        <dt>First seen</dt><dd>{fmtWhen(d.firstSeen)}</dd>
        <dt>Last seen</dt><dd style={{ color: d.online ? N.green : undefined }}>{d.online ? "here now" : fmtWhen(d.lastSeen)}</dd>
      </dl>
    </button>
  );
}

/** Name a device, mark it as known, or forget it. */
function DeviceEditor({ device: d, actions, onClose }) {
  const [name, setName] = useState(d.name ?? "");
  const own = d.type === "gateway" || d.type === "this_pc";
  const save = (e) => {
    e.preventDefault();
    // Naming a device means you recognise it
    actions.updateDevices([d.mac], { name, ...(name.trim() ? { known: true } : {}) });
  };
  return (
    <Panel title={`DEVICE // ${deviceName(d)}`} right={<button className="net-link" onClick={onClose}>close ✕</button>}>
      <form className="net-form" onSubmit={save}>
        <Field label="Your name for it" value={name} onChange={actions && setName} placeholder={d.host ?? "e.g. Living room TV"} maxLength={60} />
        <Action type="submit" disabled={!actions || name.trim() === (d.name ?? "")}>Save name</Action>
        {!own && <Action quiet onClick={() => actions.updateDevices([d.mac], { known: !d.known })} disabled={!actions}>{d.known ? "Mark as unknown" : "I know this device"}</Action>}
        {!own && !d.online && <Action quiet onClick={() => { actions.forgetDevice(d.mac); onClose(); }} disabled={!actions}>Forget</Action>}
      </form>
      <div style={{ marginTop: 10, color: N.textDim, fontSize: 12 }}>
        {d.ip} // {d.mac} // {vendorText(d)}{d.host && ` // ${d.host}`}
        {d.privateMac && <div style={{ color: N.textFaint }}>This device made up its own hardware address, as phones do for privacy. It can come back as a new device.</div>}
      </div>
    </Panel>
  );
}

export function Topology({ net }) {
  const { actions, devices, search } = net;
  const [selected, setSelected] = useState(null);
  const toggle = (mac) => setSelected((s) => (s === mac ? null : mac));
  const chosen = devices?.find((d) => d.mac === selected);
  const unknown = devices?.filter((d) => !d.known) ?? [];
  const online = devices?.filter((d) => d.online).length;
  const busy = search?.running;

  const discover = actions?.discover;
  useEffect(() => {
    if (!discover) return;
    discover(false);
    const timer = setInterval(() => discover(false), CHECK_EVERY);
    return () => clearInterval(timer);
  }, [discover]);

  const progress = !busy ? null
    : search.total ? `${search.sweep ? "SEARCHING" : "CHECKING"} ${search.asked} / ${search.total} // ${search.found} FOUND` : "CHECKING…";

  return (
    <>
      {search?.error && <Notice tone="error" title="Couldn't check the network.">{search.error}</Notice>}
      {unknown.length > 0 && (
        <Notice tone="warning" title={`${unknown.length} new or unknown device${unknown.length > 1 ? "s" : ""} on this network.`}>
          Click one to name it.{" "}
          {actions && <button className="net-link" onClick={() => actions.updateDevices(unknown.map((d) => d.mac), { known: true })}>I know {unknown.length > 1 ? "all of these" : "it"}</button>}
        </Notice>
      )}
      <div className="net-row">
        <Panel title="NETWORK TOPOLOGY MAP // LOCAL NETWORK" right={progress ?? (devices ? `${online} DEVICE${online === 1 ? "" : "S"} ACTIVE` : undefined)}>
          {devices?.length ? <TopologyMap devices={devices} linkMbps={net.iface.linkMbps} selected={selected} onSelect={toggle} /> : <Empty>{busy ? "Looking for devices…" : "No devices found yet."}</Empty>}
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap", marginTop: 8 }}>
            {busy && search.sweep
              ? <Action quiet onClick={() => actions.cancel(search)}>Stop searching</Action>
              : <Action onClick={() => discover(true)} disabled={!discover}>Search whole network</Action>}
            <span style={{ color: N.textFaint, fontSize: 12 }}>Asks every address on your own network if it's in use. Takes about 15 seconds.</span>
          </div>
        </Panel>
        <Panel title="BANDWIDTH THROUGHPUT // REAL-TIME" right={net.traffic.adapter ?? undefined}>
          <Throughput traffic={net.traffic} height={84} />
          <div style={{ borderTop: `1px solid ${N.line}`, margin: "14px 0 10px" }} />
          <div className="net-label" style={{ marginBottom: 8 }}>TRAFFIC DISTRIBUTION</div>
          <Distribution traffic={net.traffic} />
        </Panel>
      </div>
      {chosen && <DeviceEditor key={chosen.mac} device={chosen} actions={actions} onClose={() => setSelected(null)} />}
      <Panel title="DEVICES ON THIS NETWORK" right={devices ? `${online} here now // ${devices.length - online} seen before` : NONE}>
        {devices?.length
          ? <div className="net-cards">{devices.map((d) => <DeviceCard key={d.mac} device={d} selected={selected === d.mac} onSelect={toggle} />)}</div>
          : <Empty>{busy ? "Looking for devices…" : "Nothing to show yet."}</Empty>}
      </Panel>
    </>
  );
}
