"use client";

import { useEffect, useState } from "react";

/** The floating ball's look: its shape, its background, its glyph and that glyph's colour, and its motion.
 *  Kept in this browser (each computer, and each browser on it, keeps its own choice). */
export type OrbShape = "circle" | "rounded" | "hexagon" | "diamond";
export type OrbBackground =
  | "sea" | "navy" | "teal" | "violet" | "amber" | "graphite" | "rose" | "forest"
  | "neon-green" | "neon-pink" | "neon-orange" | "neon-cyan" | "classic" | "white";
export type OrbGlyph = "atom" | "planet" | "dna" | "virus" | "star";
export type OrbGlyphColor =
  | "white" | "ink" | "sea" | "gold" | "neon-yellow" | "neon-pink" | "neon-green" | "neon-cyan" | "neon-orange";
/** The motion of the breathing ring and the ripples together: only while a task runs, always, or never. */
export type OrbMotion = "working" | "always" | "still";
/** The ring that shows while the ball moves: a breathing ring outside the glyph, or an expanding ring (the 15 Nov look). */
export type OrbPulse = "breathe" | "ping";

export type OrbStyle = {
  shape: OrbShape;
  background: OrbBackground;
  glyph: OrbGlyph;
  glyphColor: OrbGlyphColor;
  motion: OrbMotion;
  pulse: OrbPulse;
  /** How fast the ring moves: 1 is the usual speed, 2 twice as fast, 0.5 half. */
  speed: number;
  /** The breathing ring's thickness, in px. */
  ringWidth: number;
  /** The expanding ring's thickness, in px. */
  pingWidth: number;
};

export const ORB_DEFAULT: OrbStyle = {
  shape: "circle",
  background: "sea",
  glyph: "atom",
  glyphColor: "white",
  motion: "working",
  pulse: "ping",
  speed: 1,
  ringWidth: 3,
  pingWidth: 1,
};

export const ORB_SHAPES: { id: OrbShape; label: string }[] = [
  { id: "circle", label: "Circle" },
  { id: "rounded", label: "Rounded square" },
  { id: "hexagon", label: "Hexagon" },
  { id: "diamond", label: "Diamond" },
];

export const ORB_GLYPHS: { id: OrbGlyph; label: string }[] = [
  { id: "atom", label: "Atom" },
  { id: "planet", label: "Planet" },
  { id: "dna", label: "DNA" },
  { id: "virus", label: "Virus" },
  { id: "star", label: "Star" },
];

/** Background colours: a (light), b (middle), c (dark) for the gradient; ring for the breathing ring and ripples. */
export const ORB_BACKGROUNDS: { id: OrbBackground; label: string; a: string; b: string; c: string; ring: string }[] = [
  { id: "sea", label: "Sea blue", a: "#5cc3e0", b: "#2a9bc2", c: "#1d7898", ring: "#3ba4c8" },
  { id: "navy", label: "Deep blue", a: "#4a5a70", b: "#2e3a4d", c: "#1b2431", ring: "#4a5a70" },
  { id: "teal", label: "Teal", a: "#6fd3b8", b: "#2b8a72", c: "#1d6453", ring: "#3fae93" },
  { id: "violet", label: "Violet", a: "#b8a2f0", b: "#7b5fd0", c: "#523a9a", ring: "#9a80e0" },
  { id: "amber", label: "Amber", a: "#f7c978", b: "#e08f2e", c: "#a85f15", ring: "#eba24a" },
  { id: "graphite", label: "Graphite", a: "#8a8f98", b: "#4f545c", c: "#2c3036", ring: "#7b818b" },
  { id: "rose", label: "Rose", a: "#f7b6c2", b: "#e0708a", c: "#a8405a", ring: "#e9839a" },
  { id: "forest", label: "Forest", a: "#8fd19e", b: "#3f9d5c", c: "#22703a", ring: "#5bb874" },
  { id: "neon-green", label: "Neon green", a: "#e4ff7a", b: "#9dff2e", c: "#4fd400", ring: "#b6ff3c" },
  { id: "neon-pink", label: "Neon pink", a: "#ffb3e3", b: "#ff3fa4", c: "#d10f72", ring: "#ff5cb8" },
  { id: "neon-orange", label: "Neon orange", a: "#ffe0a3", b: "#ff8a1f", c: "#e0530a", ring: "#ff9a2e" },
  { id: "neon-cyan", label: "Neon cyan", a: "#b8fbff", b: "#22e6f5", c: "#0aa9c4", ring: "#3ff0ff" },
  { id: "classic", label: "Classic green", a: "#2b6b5a", b: "#2b6b5a", c: "#2b6b5a", ring: "#2b6b5a" },
  { id: "white", label: "White", a: "#ffffff", b: "#f7f6f2", c: "#e4e2da", ring: "#9aa0a6" },
];

/** Glyph colours: the colour the glyph is drawn in on the background. Neon ones glow on dark and light backgrounds alike. */
export const ORB_GLYPH_COLORS: { id: OrbGlyphColor; label: string; hex: string }[] = [
  { id: "white", label: "White", hex: "#ffffff" },
  { id: "ink", label: "Ink", hex: "#1b2431" },
  { id: "sea", label: "Sea blue", hex: "#5cc3e0" },
  { id: "gold", label: "Gold", hex: "#ffd45c" },
  { id: "neon-yellow", label: "Neon yellow", hex: "#e6ff3c" },
  { id: "neon-pink", label: "Neon pink", hex: "#ff5fbf" },
  { id: "neon-green", label: "Neon green", hex: "#7dff3a" },
  { id: "neon-cyan", label: "Neon cyan", hex: "#5ef6ff" },
  { id: "neon-orange", label: "Neon orange", hex: "#ff9a2e" },
];

export const ORB_MOTIONS: { id: OrbMotion; label: string }[] = [
  { id: "working", label: "While working" },
  { id: "always", label: "Always" },
  { id: "still", label: "Still" },
];

export const ORB_PULSES: { id: OrbPulse; label: string }[] = [
  { id: "breathe", label: "Breathing ring" },
  { id: "ping", label: "Expanding ring" },
];

/** The floating ball as it looked on 15 November: a green star in a plain green circle, with the expanding ring while a task runs. */
export const ORB_CLASSIC: OrbStyle = {
  shape: "circle",
  background: "classic",
  glyph: "star",
  glyphColor: "white",
  motion: "working",
  pulse: "ping",
  speed: 1,
  ringWidth: 3,
  pingWidth: 1,
};

const KEY = "biomni.orb";
const EVENT = "biomni-orb-change";
/** Sent when the master switch of the proactive agent changes, so the ball and the settings follow it. Its detail is the new state. */
export const PROACTIVE_EVENT = "biomni-proactive-change";

/** Settings saved by earlier versions: the old single motion choices, and the two that were separate before this one (ring and ripples). */
const OLD_MOTION: Record<string, OrbMotion> = { auto: "working", breathe: "always", ripple: "always", still: "still" };

/** A number kept within its limits; anything else is the fallback. */
function num(value: unknown, min: number, max: number, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.min(max, Math.max(min, value)) : fallback;
}

function pick<T extends string>(value: unknown, list: readonly { id: T }[], fallback: T): T {
  return list.some((x) => x.id === value) ? (value as T) : fallback;
}

function motionOf(v: Record<string, unknown>): OrbMotion {
  if (ORB_MOTIONS.some((m) => m.id === v.motion)) return v.motion as OrbMotion;
  if (typeof v.motion === "string" && OLD_MOTION[v.motion]) return OLD_MOTION[v.motion];
  if (v.ring === undefined && v.ripple === undefined) return ORB_DEFAULT.motion;
  if (v.ripple === "always" || (v.ring === "breathe" && v.ripple === "off")) return "always";
  if (v.ripple === "working" || v.ring === "breathe") return "working";
  return "still";
}

/** Reads a saved choice, moving old fields to the new ones, and keeps only values the app knows. */
function valid(v: Record<string, unknown>): OrbStyle {
  return {
    shape: pick(v.shape, ORB_SHAPES, ORB_DEFAULT.shape),
    background: pick(v.background ?? v.color, ORB_BACKGROUNDS, ORB_DEFAULT.background),
    glyph: pick(v.glyph, ORB_GLYPHS, ORB_DEFAULT.glyph),
    glyphColor: pick(v.glyphColor, ORB_GLYPH_COLORS, ORB_DEFAULT.glyphColor),
    motion: motionOf(v),
    pulse: pick(v.pulse, ORB_PULSES, ORB_DEFAULT.pulse),
    speed: num(v.speed, 0.5, 2, ORB_DEFAULT.speed),
    ringWidth: num(v.ringWidth, 1, 6, ORB_DEFAULT.ringWidth),
    pingWidth: num(v.pingWidth, 1, 6, ORB_DEFAULT.pingWidth),
  };
}

export function readOrb(): OrbStyle {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(KEY) || "{}");
    return valid(raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {});
  } catch {
    return ORB_DEFAULT;  // storage can be blocked or hold something unreadable: the default look
  }
}

export function saveOrb(next: OrbStyle): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    // not saved (storage blocked): the choice still applies until the page is closed
  }
  window.dispatchEvent(new Event(EVENT));
}

/** The current look; it follows a change made anywhere on the page (the settings card, another window of the app). */
export function useOrb(): OrbStyle {
  const [style, setStyle] = useState<OrbStyle>(ORB_DEFAULT);
  useEffect(() => {
    const sync = () => setStyle(readOrb());
    sync();
    window.addEventListener(EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);
  return style;
}

/** The ball's inline style: its colours and its glyph colour as variables. */
export function orbCssVars(style: OrbStyle): Record<string, string> {
  const bg = ORB_BACKGROUNDS.find((b) => b.id === style.background) ?? ORB_BACKGROUNDS[0];
  const glyph = ORB_GLYPH_COLORS.find((g) => g.id === style.glyphColor) ?? ORB_GLYPH_COLORS[0];
  return {
    "--orb-a": bg.a,
    "--orb-b": bg.b,
    "--orb-c": bg.c,
    "--orb-ring": bg.ring,
    "--orb-glyph": glyph.hex,
    "--orb-speed": String(style.speed),
    "--orb-ring-w": `${style.ringWidth}px`,
    "--orb-ping-w": `${style.pingWidth}px`,
  };
}

/** The shape as a clip (the rounded square uses the CSS radius instead). */
export function orbClip(shape: OrbShape): string | undefined {
  if (shape === "hexagon") return "polygon(25% 6%, 75% 6%, 100% 50%, 75% 94%, 25% 94%, 0 50%)";
  if (shape === "diamond") return "polygon(50% 0, 100% 50%, 50% 100%, 0 50%)";
  return undefined;
}
