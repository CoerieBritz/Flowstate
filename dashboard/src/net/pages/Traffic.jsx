import { Distribution, LossAndJitter, Throughput } from "../components/panels";
import { Panel } from "../../shell/ui";

export function Traffic({ net }) {
  return (
    <div className="net-row">
      <Panel title="BANDWIDTH THROUGHPUT // REAL-TIME" right={net.traffic.adapter ? `${net.traffic.adapter} // last minute` : undefined}><Throughput traffic={net.traffic} height={190} /></Panel>
      <div style={{ display: "grid", gap: 16, alignContent: "start" }}>
        <Panel title="PACKET LOSS & JITTER" right={net.ping.target ? `to ${net.ping.target}` : undefined}><LossAndJitter ping={net.ping} /></Panel>
        <Panel title="TRAFFIC DISTRIBUTION"><Distribution traffic={net.traffic} /></Panel>
      </div>
    </div>
  );
}
