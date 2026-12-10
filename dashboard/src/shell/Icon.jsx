// Line icons, 24×24, drawn in the current text colour.
const PATHS = {
  topology: "M4 9h5v6H4zM16 3h5v5h-5zM16 16h5v5h-5zM9 12h4M13 5.5v13M13 5.5h3M13 18.5h3",
  ping:     "M3.5 14a8.5 8.5 0 1 1 17 0M12 14l4-5M6 18h12M12 5.5V7M5.5 14H7M17 14h1.5",
  route:    "M6 6.5a2 2 0 1 1-.01 0M18 17.5a2 2 0 1 1-.01 0M8 8.5h7a3 3 0 0 1 0 6H9a2.5 2.5 0 0 0 0 5h7",
  scan:     "M3 5h18v14H3zM7 9l3 3-3 3M12.5 15H17",
  traffic:  "M4 20v-5M9 20v-9M14 20v-6M19 20V9M4 10l5-5 5 4 6-6M20 7V3h-4",
  capture:  "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M8.5 9h7v6h-7z",
  settings: "M12 9a3 3 0 1 0 .01 0M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.2 2.2M16.2 16.2l2.2 2.2M5.6 18.4l2.2-2.2M16.2 7.8l2.2-2.2",
  alerts:    "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4M12 3v2",
  rules:     "M5 5h5v5H5zM14 5h5v5h-5zM9.5 15h5v5h-5zM7.5 10v2.5h9V10M12 12.5V15",
  playbooks: "M5 4h11l3 3v13H5zM9 10h6M9 13.5h6M9 17h3",
  actions:   "M13 3L5 13.5h6L10 21l9-11h-6.5z",
  intel:     "M12 3l8 3v6c0 4.5-3.2 7.7-8 9-4.8-1.3-8-4.5-8-9V6zM9 12l2.2 2.2L15.5 10",
  gateway:  "M4 13h16v6H4zM7.5 16h.01M11 16h.01M12 13V9M8.5 8.5a5 5 0 0 1 7 0M6 6a8.5 8.5 0 0 1 12 0",
  this_pc:  "M3 5h18v11H3zM9 20h6M12 16v4",
  pc:       "M3 5h18v11H3zM9 20h6M12 16v4",
  phone:    "M7 3h10v18H7zM11 18h2",
  printer:  "M7 8V3h10v5M4 8h16v8H4zM7 13h10v8H7z",
  tv:       "M3 6h18v12H3zM8 21h8",
  router:   "M4 13h16v6H4zM7.5 16h.01M11 16h.01M8 13V6M16 13V6",
  storage:  "M4 4h16v5H4zM4 9.5h16v5H4zM4 15h16v5H4zM7 6.5h.01M7 12h.01M7 17.5h.01",
  unknown:  "M9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.2-1.5 2.4M12 17.5h.01",
  logo:     "M12 10a2.5 2.5 0 1 0 .01 0M5 4.5a1.8 1.8 0 1 0 .01 0M19 4.5a1.8 1.8 0 1 0 .01 0M4.5 16.5a1.8 1.8 0 1 0 .01 0M19.5 16.5a1.8 1.8 0 1 0 .01 0M12 18.6a1.6 1.6 0 1 0 .01 0M6.4 7.2l3.8 3.8M17.6 7.2l-3.8 3.8M6 17.4l4.2-3.2M18 17.4l-4.2-3.2M12 15v3.6",
};

export function Icon({ name, size = 24, ...rest }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.6}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ flex: "none" }} {...rest}>
      <path d={PATHS[name] ?? PATHS.unknown} />
    </svg>
  );
}
