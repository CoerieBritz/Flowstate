import { useEffect, useState } from "react";
import { T, withAlpha } from "../lib/theme";
import { backendExit, connectionProblem } from "../lib/ws";

// ════════════════════════════════════════════════════════════════════
// STATUS BANNER
// ════════════════════════════════════════════════════════════════════
export function StatusBanner({ status }) {
  const [stopped, setStopped] = useState(null);      // the backend's own explanation

  useEffect(() => {
    if (status === "connected") return;
    let current = true;
    const ask = () => backendExit().then((reason) => { if (current) setStopped(reason); }, () => {});
    ask();
    // It can stop later, while the page is still waiting for an answer
    const timer = setInterval(ask, 2000);
    return () => { current = false; clearInterval(timer); };
  }, [status]);

  let problem = connectionProblem(status);
  if (!problem) return null;
  if (stopped) problem = { title: "FlowState's backend has stopped.", hint: `${stopped} Then restart FlowState. Details are in flowstate.log.` };
  const waiting = status === "connecting" && !stopped;
  const color = waiting ? T.warning : T.danger;
  return (
    <div role={waiting ? "status" : "alert"} style={{
      padding: "8px 24px", fontSize: 12, color,
      background: withAlpha(color, waiting ? 0.08 : 0.14),
      borderBottom: `1px solid ${withAlpha(color, waiting ? 0.2 : 0.4)}`,
      display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap",
    }}>
      <span>{waiting ? "⏳" : "⚠️"}</span>
      <span style={{ fontWeight: 700 }}>{problem.title}</span>
      {problem.hint && <span style={{ color: T.text }}>{problem.hint}</span>}
    </div>
  );
}
