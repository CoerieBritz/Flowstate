// Design tokens of FlowState-NET and FlowState-SOAR, built on the FlowState ones.
// shell.css uses them as CSS variables (see SHELL_VARS), so this is the only
// place one of their colours is defined.
import { T, withAlpha } from "../lib/theme";

export const N = {
  bg:         "#0a1018",
  panel:      "#101a26",
  panelHead:  "#172331",
  inset:      "#0b131d",
  line:       "#2b3c4f",          // panel and table borders
  grid:       "#1b2937",          // chart grid

  text:       T.text,
  textDim:    "#9fb1c4",
  textFaint:  "#6f8398",

  cyan:       "#4fd8eb",          // download, selection, links
  magenta:    "#f062a6",          // upload
  amber:      "#f5a742",          // warnings
  green:      "#5fd38d",          // healthy
  red:        "#f2686b",          // failed

  fontLabel:  T.fontLabel,
  fontMono:   T.fontMono,
};

export const glow = (color, size = 10) => `0 0 ${size}px ${withAlpha(color, 0.45)}`;

export const SHELL_VARS = {
  ...Object.fromEntries(Object.entries(N).map(([name, value]) => [`--net-${name}`, value])),
  "--net-cyanWash": withAlpha(N.cyan, 0.12),
  "--net-cyanGlow": withAlpha(N.cyan, 0.35),
};
