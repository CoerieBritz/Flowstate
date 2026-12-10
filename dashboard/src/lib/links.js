import { invoke, isTauri } from "@tauri-apps/api/core";

/**
 * Open a web page in the user's own browser. The installed app only opens the
 * addresses listed under LINKS in src-tauri/src/main.rs.
 */
export function openLink(url) {
  if (isTauri()) invoke("open_link", { url }).catch((err) => console.error("open_link failed:", err));
  else window.open(url, "_blank", "noopener");
}
