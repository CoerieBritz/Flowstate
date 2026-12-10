// The frame shared by FlowState-NET and FlowState-SOAR: status strip on top,
// numbered menu on the left, page on the right.
import { StatusBanner } from "../components/StatusBanner";
import { ViewSwitch } from "../components/ViewSwitch";
import { NONE } from "./format";
import { Icon } from "./Icon";
import { N, SHELL_VARS } from "./theme";

/** A value in the status strip. */
export function Reading({ text, color }) {
  return <b className={text === NONE ? "net-none" : undefined} style={text === NONE ? undefined : { color }}>{text}</b>;
}

/** nav: [{ id, label, badge? }] */
function SideNav({ name, nav, page, onPage }) {
  return (
    <nav className="net-nav" aria-label={name}>
      {nav.map((item, i) => (
        <div key={item.id} className={page === item.id ? "net-nav-glow" : undefined}>
          <button className="net-cut net-nav-item" title={item.label} aria-label={item.badge ? `${item.label}, ${item.badge}` : item.label} aria-current={page === item.id ? "page" : undefined} onClick={() => onPage(item.id)}>
            <Icon name={item.id} size={25} />
            <span><small>{String(i + 1).padStart(2, "0")} //</small><span>{item.label}</span></span>
            {item.badge > 0 && <i className="net-badge">{item.badge}</i>}
          </button>
        </div>
      ))}
    </nav>
  );
}

/**
 * view:   which module this is, for the switch
 * strip:  what the status strip shows between the logo and the switch
 * status: connection status for the banner; leave out to hide the banner
 * side:   optional extra below the menu
 */
export function Module({ name, view, onView, strip, status, nav, page, onPage, side, children }) {
  return (
    <div className="net" style={SHELL_VARS}>
      <div className="net-strip">
        <div className="net-brand"><Icon name="logo" size={30} style={{ color: N.cyan }} /><b>FLOWSTATE</b></div>
        {strip}
        <ViewSwitch view={view} onChange={onView} />
      </div>
      <div style={{ gridColumn: "1 / -1" }}>{status && <StatusBanner status={status} />}</div>
      <aside className="net-side">
        <SideNav name={name} nav={nav} page={page} onPage={onPage} />
        {side}
      </aside>
      <main className="net-page">{children}</main>
    </div>
  );
}
