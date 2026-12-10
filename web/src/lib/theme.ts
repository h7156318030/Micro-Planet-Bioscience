import type { Prefs } from "@/lib/api";

const KEY = "uiPrefs";
/** The background picture the user chose, kept in this browser (a data address; it is a per-screen choice, not a setting of the work). */
export const BACKGROUND_KEY = "uiBackground";
/** Fired on the window when the background changes, so the page can show it at once. */
export const BACKGROUND_EVENT = "biomni-background";
/** The system's dark setting, as a media query string. */
export const DARK_QUERY = "(prefers-color-scheme: dark)";
/** The colour palettes, in the order the settings page shows them. */
export const PALETTES = ["default", "white", "sage", "sea", "rose", "sand", "slate", "teal", "plum", "indigo"] as const;

export type Look = Pick<Prefs, "style" | "appearance"> & { palette?: Prefs["palette"] };

/** Light or dark for an appearance setting: "auto" follows the system. */
export function resolveScheme(appearance: Look["appearance"]): "light" | "dark" {
  if (appearance === "dark") return "dark";
  if (appearance === "light") return "light";
  return typeof window !== "undefined" && window.matchMedia && window.matchMedia(DARK_QUERY).matches ? "dark" : "light";
}

/** Put the chosen look on <html>. The stylesheet has one dark palette, switched on by data-scheme (see globals.css). */
export function applyLook(look: Look): void {
  const root = document.documentElement;
  root.dataset.style = look.style;
  root.dataset.appearance = look.appearance;
  root.dataset.scheme = resolveScheme(look.appearance);
  root.dataset.palette = look.palette ?? "default";
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...look, palette: root.dataset.palette }));
  } catch {}
}

/** The look used last time, so the page does not flash before the server answers. */
export function cachedLook(): Look | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (v && (v.style === "classic" || v.style === "modern") && ["auto", "light", "dark"].includes(v.appearance)) {
      return { style: v.style, appearance: v.appearance, palette: (PALETTES as readonly string[]).includes(v.palette) ? v.palette : "default" };
    }
  } catch {}
  return null;
}

/** The background picture saved in this browser, or null. */
export function cachedBackground(): string | null {
  try {
    return localStorage.getItem(BACKGROUND_KEY);
  } catch {
    return null;
  }
}

/**
 * The same decision as resolveScheme, as a script for the first paint (layout.tsx runs it before the page loads). It reads the
 * cached look, the palette, the background flag and the system setting. Kept as one string so that it has no imports and cannot drift from the functions above.
 */
export const BOOT_SCRIPT =
  "(function(){try{var r=document.documentElement;var v=JSON.parse(localStorage.getItem('" + KEY + "')||'null');" +
  "var a=v&&['auto','light','dark'].indexOf(v.appearance)>=0?v.appearance:'auto';" +
  "var s=v&&(v.style==='classic'||v.style==='modern')?v.style:'classic';" +
  "var p=v&&" + JSON.stringify(PALETTES.filter((x) => x !== "default")) + ".indexOf(v.palette)>=0?v.palette:'default';" +
  "r.dataset.style=s;r.dataset.appearance=a;r.dataset.palette=p;" +
  "if(localStorage.getItem('" + BACKGROUND_KEY + "'))r.dataset.bg='image';" +
  "var dark=a==='dark'||(a==='auto'&&window.matchMedia&&window.matchMedia('" + DARK_QUERY + "').matches);" +
  "r.dataset.scheme=dark?'dark':'light';}catch(e){}})();";
