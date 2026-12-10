import { useState } from "react";
import { Action, Field } from "../../shell/Controls";
import { DataTable, Panel, Tile } from "../../shell/ui";
import { N } from "../../shell/theme";
import { Tag } from "../components/parts";

const ACTION_LABELS = {
  block_ip:         "Block IP",
  unblock_ip:       "Unblock IP",
  block_app:        "Block App",
  unblock_app:      "Unblock App",
  kill_process:     "Kill Process",
  add_blocklist:    "Add to Blocklist",
  remove_blocklist: "Remove from Blocklist",
  capture_snapshot: "Capture Snapshot",
  undo_action:      "Undo",
};
const FILTERS = ["all", "block_ip", "unblock_ip", "block_app", "unblock_app", "kill_process", "capture_snapshot", "add_blocklist", "remove_blocklist"];

function Clipped({ text }) {
  return <span title={text} style={{ display: "inline-block", maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis", verticalAlign: "bottom" }}>{text}</span>;
}

function ActionLog({ soar }) {
  const { auditLog, undoStack, triggerAction } = soar;
  const [filter, setFilter] = useState("all");
  const rows = filter === "all" ? auditLog : auditLog.filter((e) => e.action === filter);

  const undo = (entry) => {
    const undoEntry = entry.undo_id && undoStack.find((u) => u.id === entry.undo_id);
    if (!undoEntry) return <span style={{ color: N.textFaint }}>{entry.reversible ? "—" : "irreversible"}</span>;
    return (
      <Action small tone={N.amber} onClick={() => triggerAction(
        "undo_action", { undo_id: undoEntry.id },
        `Undo: ${undoEntry.description}`,
        `This will execute the reverse operation: ${undoEntry.description}`,
        "",
        false,
      )}>Undo</Action>
    );
  };
  const columns = [
    { key: "timestamp", label: "TIME", color: () => N.textDim },
    { key: "action", label: "ACTION", render: (e) => ACTION_LABELS[e.action] || e.action },
    { key: "target", label: "TARGET", color: () => N.cyan, render: (e) => <Clipped text={e.target} /> },
    { key: "result", label: "RESULT", render: (e) => (e.result === "success" ? <Tag color={N.green}>SUCCESS</Tag> : <Tag color={N.red}>FAILED</Tag>) },
    { key: "details", label: "DETAILS", color: () => N.textDim, render: (e) => <Clipped text={e.details} /> },
    { key: "undo", label: "UNDO", render: undo },
  ];
  return (
    <Panel title="ACTION LOG" right="newest first">
      <div className="net-buttons" style={{ marginBottom: 12 }}>
        {FILTERS.map((f) => <Action key={f} small quiet aria-pressed={filter === f} onClick={() => setFilter(f)}>{f === "all" ? "All" : ACTION_LABELS[f]}</Action>)}
      </div>
      <DataTable columns={columns} rows={rows} empty={auditLog.length === 0 ? "No actions taken yet." : "No actions match the filter."} />
    </Panel>
  );
}

function Blocklist({ soar }) {
  const { blocklist, triggerAction } = soar;
  const [newIp, setNewIp] = useState("");
  const ip = newIp.trim();
  const add = (e) => {
    e.preventDefault();
    if (!ip) return;
    triggerAction("add_blocklist", { ip },
      `Add ${ip} to Blocklist`,
      `Append ${ip} to data/blocklist.txt for persistent tracking.`,
      `echo ${ip} >> data/blocklist.txt`, false);
    setNewIp("");
  };
  const columns = [
    { key: "ip", label: "ADDRESS" },
    { key: "do", label: "", num: true, render: (r) => (
      <span className="net-buttons" style={{ justifyContent: "flex-end" }}>
        <Action small tone={N.red} onClick={() => triggerAction(
          "block_ip", { ip: r.ip },
          `Block IP ${r.ip}`,
          `Add Windows Firewall rules to block all traffic to/from ${r.ip}.`,
          `netsh advfirewall firewall add rule name="FlowState Block OUT ${r.ip}" dir=out action=block remoteip=${r.ip}`,
          false,
        )}>Block now</Action>
        <Action small quiet onClick={() => triggerAction(
          "remove_blocklist", { ip: r.ip },
          `Remove ${r.ip} from Blocklist`,
          `Remove ${r.ip} from data/blocklist.txt. This does not remove any existing firewall rules.`,
          `remove ${r.ip} from data/blocklist.txt`,
          false,
        )}>Remove</Action>
      </span>
    ) },
  ];
  return (
    <Panel title="BLOCKLIST" right={`data/blocklist.txt — ${blocklist.length} entries`}>
      <DataTable columns={columns} rows={blocklist.map((address) => ({ ip: address }))} rowKey={(r) => r.ip} empty="No IPs in blocklist." />
      <form className="net-form" style={{ marginTop: 12 }} onSubmit={add}>
        <Field label="IP address" value={newIp} onChange={setNewIp} placeholder="1.2.3.4" maxLength={45} />
        <Action type="submit" disabled={!ip}>Add to blocklist</Action>
      </form>
    </Panel>
  );
}

function BlockedIps({ soar }) {
  const columns = [
    { key: "ip", label: "ADDRESS", color: () => N.red },
    { key: "do", label: "", num: true, render: ({ ip }) => (
      <Action small tone={N.green} onClick={() => soar.triggerAction(
        "unblock_ip", { ip },
        `Unblock IP ${ip}`,
        `Remove Windows Firewall rules for ${ip}. Traffic to/from this IP will be permitted again.`,
        `netsh advfirewall firewall delete rule name="FlowState Block OUT ${ip}"`,
        false,
      )}>Unblock</Action>
    ) },
  ];
  return (
    <Panel title="ACTIVE IP BLOCKS" right="Windows Firewall rules">
      <DataTable columns={columns} rows={soar.blockedIps.map((ip) => ({ ip }))} rowKey={(r) => r.ip} empty="No IPs are blocked." />
    </Panel>
  );
}

export function ResponseActions({ soar }) {
  const { auditLog, undoStack } = soar;
  return (
    <>
      <div className="net-tiles">
        <Tile label="TOTAL ACTIONS" value={auditLog.length} color={N.cyan} />
        <Tile label="SUCCESSES" value={auditLog.filter((e) => e.result === "success").length} color={N.green} />
        <Tile label="FAILURES" value={auditLog.filter((e) => e.result === "failure").length} color={N.red} />
        <Tile label="UNDO AVAILABLE" value={undoStack.length} color={N.amber} />
      </div>
      <div className="net-columns" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))" }}>
        <BlockedIps soar={soar} />
        <Blocklist soar={soar} />
      </div>
      <ActionLog soar={soar} />
    </>
  );
}
