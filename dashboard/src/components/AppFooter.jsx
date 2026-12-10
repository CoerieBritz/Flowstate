import { T, withAlpha } from "../lib/theme";
import { APP_VERSION } from "../lib/version";
import { WS_URL } from "../lib/ws";

export function AppFooter({ wsStatus }) {
  return (
    <div style={{ padding: "8px 24px", borderTop: `1px solid ${withAlpha(T.accent, 0.06)}`, display: "flex", justifyContent: "space-between", fontSize: 11, color: T.textMuted, background: T.chrome }}>
      <span>FLOWSTATE v{APP_VERSION} · Local Network Monitor</span>
      <span>Backend: {WS_URL} · Status: {wsStatus.replace("_", " ").toUpperCase()}</span>
    </div>
  );
}
