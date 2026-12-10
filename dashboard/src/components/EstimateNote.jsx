import { T } from "../lib/theme";

/** Shown while per-app traffic is only an estimate (backend lacks admin rights). */
export function EstimateNote({ measured }) {
  if (measured !== false) return null;
  return (
    <div style={{ fontSize: 11, color: T.warning, marginBottom: 12, lineHeight: 1.6 }}>
      ⚠ Per-app numbers are estimates. Run FlowState as administrator to measure real traffic.
    </div>
  );
}
