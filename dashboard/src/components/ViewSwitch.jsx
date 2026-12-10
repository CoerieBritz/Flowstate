/** Top-level switch between FlowState, FlowState-NET and FlowState-SOAR. Styled in shell/shell.css. */
export function ViewSwitch({ view, onChange }) {
  return (
    <div className="view-switch" role="group" aria-label="View">
      {[["flowstate", "FLOWSTATE"], ["net", "NET"], ["soar", "SOAR"]].map(([id, label]) => (
        <button key={id} aria-pressed={view === id} onClick={() => onChange(id)}>{label}</button>
      ))}
    </div>
  );
}
