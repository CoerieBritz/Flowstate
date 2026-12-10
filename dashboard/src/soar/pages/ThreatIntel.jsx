import { Action } from "../../shell/Controls";
import { fmtCount, NONE } from "../../shell/format";
import { DataTable, Notice, Panel, Tile } from "../../shell/ui";
import { N } from "../../shell/theme";
import { Tag } from "../components/parts";

const COLUMNS = [
  { key: "name", label: "FEED" },
  { key: "record_count", label: "INDICATORS", num: true, render: (f) => fmtCount(f.record_count ?? 0), color: (f) => (f.record_count > 0 ? N.cyan : N.amber) },
  { key: "category", label: "TYPE", render: (f) => <Tag>{f.category || "blocklist"}</Tag> },
  { key: "last_updated", label: "LAST UPDATED", render: (f) => f.last_updated || NONE, color: () => N.textDim },
];

export function ThreatIntel({ soar, wsReady }) {
  const { soarStats, feedsUpdating, refreshFeeds } = soar;
  const feeds = soarStats?.feeds || [];
  return (
    <>
      <div className="net-tiles">
        <Tile label="TOTAL INDICATORS" value={fmtCount(soarStats?.total_indicators)} color={N.cyan} />
        <Tile label="EXACT IPs" value={fmtCount(soarStats?.exact_ips)} />
        <Tile label="CIDR RANGES" value={fmtCount(soarStats?.cidr_ranges)} />
        <Tile label="FEEDS LOADED" value={soarStats ? feeds.length : NONE} color={N.green} />
      </div>
      <Panel title="THREAT FEEDS" right={soarStats?.loaded_at && `loaded ${soarStats.loaded_at}`}>
        {soarStats
          ? <DataTable columns={COLUMNS} rows={feeds} rowKey={(f) => f.name} empty="No feeds downloaded yet." />
          : <Notice tone="warning" title="No feed information yet.">It appears once the backend is connected.</Notice>}
        <div className="net-buttons" style={{ marginTop: 12 }}>
          <Action disabled={!wsReady || feedsUpdating} onClick={refreshFeeds}>{feedsUpdating ? "Downloading feeds…" : "Update feeds now"}</Action>
        </div>
      </Panel>
    </>
  );
}
