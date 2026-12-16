// Colour themes: the interface (CSS variables) and the lens. Two ids, "light" (default) and "dark"; analyst/themes.py
// holds the same ids for the exported reports. The filing page itself stays white in both; only the interface goes dark.
// The choice is remembered in this browser.

import { COLORS } from "./lens.js";

export const THEMES = {
  light: {
    name: { en: "Light", it: "Chiaro", es: "Claro", fr: "Clair", de: "Hell", pt: "Claro", ru: "Светлая", zh: "浅色", ja: "ライト" },
    dark: false,
    css: { "--ground": "#ffffff", "--pane": "#f5f7fa", "--ink": "#0a0b0d", "--mute": "#5b616e", "--line": "#e4e7ec",
      "--blue": "#0052ff", "--on-blue": "#ffffff", "--up": "#067a48", "--down": "#cf202f",
      "--shadow": "0 1px 2px rgba(10, 11, 13, .06), 0 8px 28px rgba(10, 11, 13, .12)", "--scrim": "rgba(10, 11, 13, .28)" },
  },
  dark: {
    name: { en: "Dark", it: "Scuro", es: "Oscuro", fr: "Sombre", de: "Dunkel", pt: "Escuro", ru: "Тёмная", zh: "深色", ja: "ダーク" },
    dark: true,
    css: { "--ground": "#0a0b0d", "--pane": "#16181d", "--ink": "#f2f4f7", "--mute": "#9097a3", "--line": "#262a31",
      "--blue": "#4c82ff", "--on-blue": "#0a0b0d", "--up": "#3dd68c", "--down": "#ff6b76",
      "--shadow": "0 1px 2px rgba(0, 0, 0, .4), 0 10px 30px rgba(0, 0, 0, .5)", "--scrim": "rgba(0, 0, 0, .5)" },
  },
};

// the figures read, tinted on the white page in both themes (Blue at 14 %; the figure being read, a little stronger)
export const PAGE = { rgb: "0, 82, 255", read: 0.14, live: 0.32 };
COLORS.mark = `rgba(${PAGE.rgb}, ${PAGE.live})`;     // the stroke under the figure in the lens

const DEFAULT = "light";
let current = DEFAULT;

export function themeId() { return current; }

export function applyTheme(id) {
  current = THEMES[id] ? id : DEFAULT;
  const th = THEMES[current], root = document.documentElement;
  for (const [k, v] of Object.entries(th.css)) root.style.setProperty(k, v);
  root.dataset.theme = current;
  root.style.colorScheme = th.dark ? "dark" : "light";
  COLORS.rim = th.css["--blue"];
  try { localStorage.setItem("filing-theme", current); } catch { /* private window: not remembered */ }
}

// the theme chosen last time; an id no longer known becomes the default (applyTheme)
export function savedTheme() {
  try { return localStorage.getItem("filing-theme") || DEFAULT; } catch { return DEFAULT; }
}
