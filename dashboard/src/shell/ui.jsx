// Small shared building blocks for the pages of FlowState-NET and FlowState-SOAR.
import { NONE } from "./format";
import { N } from "./theme";

/** Panel with a title bar and one angled corner. */
export function Panel({ title, right, children, bodyStyle, ...rest }) {
  return (
    <section className="net-cut net-panel" {...rest}>
      <header><h2>{title}</h2>{right !== undefined && <span>{right}</span>}</header>
      <div className="net-panel-body" style={bodyStyle}>{children}</div>
    </section>
  );
}

/** One headline number. */
export function Tile({ label, value, color = N.text, note }) {
  return (
    <div className="net-cut" style={{ padding: "10px 14px" }}>
      <div className="net-label">{label}</div>
      <div className={value === NONE ? "net-value net-none" : "net-value"} style={value === NONE ? undefined : { color }}>{value}</div>
      {note && <div style={{ fontSize: 11, color: N.textFaint }}>{note}</div>}
    </div>
  );
}

const TONES = { info: N.cyan, warning: N.amber, error: N.red };

/** Message bar. tone: info | warning | error */
export function Notice({ tone = "info", title, children }) {
  return (
    <div className="net-notice" style={{ "--tone": TONES[tone] }} role={tone === "error" ? "alert" : "note"}>
      <div><b>{title}</b>{children && <> <span>{children}</span></>}</div>
    </div>
  );
}

/** For anything Windows only reveals to an administrator. */
export function AdminNotice({ what }) {
  return <Notice tone="warning" title="Needs administrator rights.">{what} Run FlowState as administrator to see this.</Notice>;
}

export function Empty({ children }) {
  return <div style={{ padding: "18px 4px", color: N.textFaint }}>{children}</div>;
}

/**
 * columns: [{ key, label, num?, render?(row), color?(row) }]
 * maxHeight: "none" lets the page scroll instead of the table
 */
export function DataTable({ columns, rows, rowKey, empty = "Nothing to show.", maxHeight }) {
  if (!rows?.length) return <Empty>{empty}</Empty>;
  return (
    <div className="net-table-wrap" style={{ maxHeight }}>
      <table className="net-table">
        <thead><tr>{columns.map((c) => <th key={c.key} className={c.num ? "num" : undefined}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={rowKey ? rowKey(row) : i}>
              {columns.map((c) => (
                <td key={c.key} className={c.num ? "num" : undefined} style={c.color ? { color: c.color(row) } : undefined}>
                  {(c.render ? c.render(row) : row[c.key]) ?? NONE}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Horizontal bars. rows: [{ label, value (null = not measurable), text }] */
export function BarList({ rows }) {
  const max = Math.max(...rows.map((r) => r.value ?? 0), 1);
  return (
    <div style={{ display: "grid", gridTemplateColumns: "auto 1fr auto", gap: "8px 10px", alignItems: "center", fontSize: 12 }}>
      {rows.map((r) => (
        <div key={r.label} style={{ display: "contents" }}>
          <span className="net-label">{r.label}</span>
          <div className="net-bar"><div style={{ width: `${((r.value ?? 0) / max) * 100}%` }} /></div>
          <span className={r.value === null ? "net-none" : undefined} style={{ textAlign: "right" }}>{r.value === null ? NONE : r.text}</span>
        </div>
      ))}
    </div>
  );
}
