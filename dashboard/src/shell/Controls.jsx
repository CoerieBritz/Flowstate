/** Text box. Without onChange it is disabled: that part isn't built yet. */
export function Field({ label, value, onChange, ...rest }) {
  return (
    <label>
      <span className="net-label">{label}</span>
      <input value={value} onChange={(e) => onChange?.(e.target.value)} disabled={!onChange} spellCheck={false} autoComplete="off" {...rest} />
    </label>
  );
}

/**
 * Button. Without onClick or type="submit" it is disabled.
 * quiet: less prominent. small: for rows and cards. tone: a colour of its own.
 */
export function Action({ children, quiet, small, tone, onClick, type = "button", disabled, ...rest }) {
  const built = Boolean(onClick) || type === "submit";
  const look = ["net-btn", quiet && "quiet", small && "small", tone && "tone"].filter(Boolean).join(" ");
  return (
    <button type={type} className={look} style={tone && { "--tone": tone }} onClick={onClick}
      disabled={disabled || !built} title={built ? undefined : "Comes in a later phase"} {...rest}>{children}</button>
  );
}

/** Target box with Start and Stop, shared by Ping and Traceroute. */
export function TargetForm({ target, onTarget, onStart, onStop, running, startText, stopText }) {
  const submit = (e) => {
    e.preventDefault();
    if (onStart && target.trim()) onStart(target.trim());
  };
  return (
    <form className="net-form" onSubmit={submit}>
      <Field label="Target (address or host name)" value={target} onChange={onTarget} placeholder="192.168.1.1" maxLength={253} />
      <Action type="submit" disabled={!onStart || !target.trim()}>{running ? "Restart" : startText}</Action>
      <Action quiet onClick={onStop ?? (() => {})} disabled={!onStop || !running}>{stopText}</Action>
    </form>
  );
}
