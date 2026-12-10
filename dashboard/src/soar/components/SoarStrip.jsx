import { APP_VERSION } from "../../lib/version";
import { fmtWhen, NONE } from "../../shell/format";
import { Reading } from "../../shell/Shell";
import { N } from "../../shell/theme";

/** The feed that was updated longest ago, as "2026-12-10 12:50", or undefined. */
const oldestUpdate = (stats) => stats?.feeds?.map((f) => f.last_updated).filter(Boolean).sort()[0];

export function SoarStrip({ soar, online }) {
  const { soarStats, incidents, playbooks, settings } = soar;
  const updated = oldestUpdate(soarStats);
  const open = incidents.filter((i) => i.status === "OPEN").length;
  const enabled = playbooks.filter((p) => p.enabled).length;
  // Only whether there is a key. The backend never sends the key itself, only a masked one.
  const hasKey = Boolean(settings.threat_intel?.virustotal_api_key);
  const known = (text) => (online ? text : NONE);
  return (
    <>
      <div className="net-strip-info">
        <div>v{APP_VERSION} // SYSTEM: <Reading text={online ? "ACTIVE" : "OFFLINE"} color={online ? N.green : N.red} /></div>
        <div title="Open incidents. See Correlation Rules.">ACTIVE ALERTS: <Reading text={known(String(open))} color={open ? N.red : N.green} /></div>
      </div>
      <div className="net-strip-info net-strip-right">
        <div title={updated && `Oldest feed: ${updated}`}>FEEDS UPDATED: <Reading text={known(updated ? fmtWhen(new Date(updated.replace(" ", "T")).getTime() / 1000) : NONE)} color={N.green} /></div>
        <div>
          PLAYBOOKS: <Reading text={known(`${enabled} OF ${playbooks.length} ON`)} color={enabled ? N.green : N.amber} />
          {" // "}VIRUSTOTAL: <Reading text={known(hasKey ? "KEY SET" : "NOT SET")} color={hasKey ? N.green : N.amber} />
        </div>
      </div>
    </>
  );
}
