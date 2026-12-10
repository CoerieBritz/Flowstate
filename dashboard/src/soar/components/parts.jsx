// Small building blocks for the FlowState-SOAR pages.
import { INC_SEV } from "../../lib/colors";
import { N } from "../../shell/theme";

export function Tag({ color = N.textDim, children }) {
  return <span className="net-tag" style={{ "--tone": color }}>{children}</span>;
}

export function Severity({ level }) {
  return <Tag color={INC_SEV[level]?.color}>{level}</Tag>;
}

/**
 * A row that opens. head: what is always visible. aside: controls that must
 * not open it. color: the stripe on the left.
 */
export function Fold({ open, onToggle, color, dim, head, aside, children }) {
  return (
    <div className="net-fold" style={{ "--tone": color, opacity: dim ? 0.65 : 1 }}>
      <div className="net-fold-head">
        <button aria-expanded={open} onClick={onToggle}>
          <span className="net-fold-arrow" aria-hidden="true">▸</span>
          {head}
        </button>
        {aside}
      </div>
      {open && <div className="net-fold-body">{children}</div>}
    </div>
  );
}

/** A labelled part of an opened row. */
export function Part({ label, children }) {
  return <div><div className="net-label" style={{ marginBottom: 6 }}>{label}</div>{children}</div>;
}
