import { severityColor } from "../../lib/colors";
import { DataTable, Panel } from "../../shell/ui";
import { N } from "../../shell/theme";
import { Tag } from "../components/parts";

const COLUMNS = [
  { key: "time", label: "TIME", color: () => N.textDim },
  { key: "severity", label: "SEVERITY", render: (a) => <Tag color={severityColor[a.severity] || severityColor.info}>{(a.severity || "info").toUpperCase()}</Tag> },
  { key: "type", label: "TYPE", render: (a) => a.type.toUpperCase(), color: () => N.textDim },
  { key: "message", label: "MESSAGE", render: (a) => <span style={{ whiteSpace: "normal" }}>{a.message}</span> },
];

export function Alerts({ soar }) {
  return (
    <Panel title="ALERTS" right="newest first">
      <DataTable columns={COLUMNS} rows={[...soar.alerts].reverse()} empty="No alerts yet." maxHeight="none" />
    </Panel>
  );
}
