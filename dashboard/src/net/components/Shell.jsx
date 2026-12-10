// FlowState-NET's own parts of the frame: status strip and core engine.
import { APP_VERSION } from "../../lib/version";
import { fmtLink, fmtMs, fmtPct, NONE, orNone } from "../../shell/format";
import { LineChart } from "../../shell/LineChart";
import { Reading } from "../../shell/Shell";
import { N } from "../../shell/theme";

export function NetStrip({ net }) {
  const { iface, ping, engine } = net;
  const lossColor = ping.loss > 0 ? N.amber : N.green;
  return (
    <>
      <div className="net-strip-info">
        <div>v{APP_VERSION} // SYSTEM: <Reading text={engine.online ? "ACTIVE" : "OFFLINE"} color={engine.online ? N.green : N.red} /></div>
        <div title={ping.target ? `Pinging ${ping.isGateway ? "your router, " : ""}${ping.target} once a second. Change it in Settings.` : undefined}>PING: <Reading text={ping.target && ping.ms === null ? "NO REPLY" : fmtMs(ping.ms)} color={ping.ms === null ? N.amber : N.green} /> // PACKET LOSS: <Reading text={fmtPct(ping.loss)} color={lossColor} /></div>
      </div>
      {net.demo && <div className="net-demo" title="Invented numbers, shown only by the dev server with VITE_NET_DEMO=1">DEMO DATA</div>}
      <div className="net-strip-info net-strip-right">
        <div>IFACE: <Reading text={orNone(iface.name)} color={N.text} />{iface.ip && ` [${iface.ip}]`}</div>
        <div>
          <Reading text={iface.connected === null ? NONE : iface.connected ? "CONNECTED" : "DISCONNECTED"} color={iface.connected ? N.green : N.red} />
          {" // "}<Reading text={fmtLink(iface.linkMbps)} color={N.green} />
        </div>
      </div>
    </>
  );
}

/** Is the backend answering, and how quickly? */
export function CoreEngine({ engine }) {
  return (
    <div className="net-cut net-engine">
      <div className="net-label" style={{ marginBottom: 6 }}>CORE ENGINE: <Reading text={engine.online ? "ONLINE" : "OFFLINE"} color={engine.online ? N.green : N.red} /></div>
      <LineChart points={engine.history} height={44} slots={30} floor={5} format={fmtMs} bare label="Core engine latency" />
      <div className="net-label" style={{ marginTop: 6 }}>LATENCY: <Reading text={fmtMs(engine.ms)} color={N.green} /></div>
    </div>
  );
}
