import { invoke, isTauri } from "@tauri-apps/api/core";

export const WS_URL = "ws://localhost:8765";

// Dev server only. Read the token nowhere else: without the DEV guard it would
// be copied into release builds (vite.config.js checks for that).
const DEV_TOKEN = import.meta.env.DEV ? import.meta.env.VITE_WS_TOKEN || "" : "";

/**
 * What to tell the user while there is no data, or null when connected.
 * status: connecting | connected | disconnected | auth_failed
 */
export function connectionProblem(status) {
  if (status === "connected") return null;
  if (status === "connecting") return { title: "Connecting to the backend…", hint: "" };
  if (status === "disconnected")
    return { title: "Backend not running", hint: "Trying again every 3 seconds." };
  // auth_failed
  if (isTauri())
    return { title: "Connected to a different FlowState backend", hint: "Close every other copy of FlowState, then start it again." };
  if (!DEV_TOKEN)
    return { title: "Not logged in: no token", hint: "Start the backend once, copy the dashboard folder again, then restart npm run dev." };
  return { title: "Not logged in: the backend rejected the token", hint: "Close the installed FlowState, or copy the dashboard folder again and restart npm run dev." };
}

/** Why the installed app's own backend stopped, or null. */
export async function backendExit() {
  return isTauri() ? invoke("backend_exit") : null;
}

export async function getWsToken() {
  // Obtain auth token. Inside Tauri it always comes from the Rust side.
  let token = "";
  if (isTauri()) {
    try {
      token = await invoke("get_ws_token");
    } catch (err) {
      console.error("get_ws_token failed:", err);
    }
  } else {
    token = DEV_TOKEN;
  }
  return token;
}
