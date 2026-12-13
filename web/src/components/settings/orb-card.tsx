"use client";

import { useState, type ReactNode } from "react";
import { Card, Segmented } from "@/components/settings/ui";
import { BallModePicker } from "@/components/settings/ball-mode";
import { BrandMark } from "@/components/ui/brand-mark";
import { useI18n } from "@/lib/i18n";
import {
  ORB_BACKGROUNDS,
  ORB_GLYPHS,
  ORB_GLYPH_COLORS,
  ORB_CLASSIC,
  ORB_MOTIONS,
  ORB_PULSES,
  ORB_SHAPES,
  orbClip,
  orbCssVars,
  saveOrb,
  useOrb,
  type OrbBackground,
  type OrbGlyph,
  type OrbGlyphColor,
  type OrbMotion,
  type OrbPulse,
  type OrbShape,
} from "@/lib/orb";

const SHAPE_RADIUS: Record<OrbShape, string> = { circle: "rounded-full", rounded: "rounded-2xl", hexagon: "", diamond: "" };

/** A slider with its current value at the end. */
function Slider({
  label,
  value,
  min,
  max,
  step,
  format,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  format: (v: number) => string;
  onChange: (v: number) => void;
}) {
  return (
    <label className="flex w-full min-w-0 flex-1 items-center gap-3 text-xs text-soft">
      <span className="sr-only">{label}</span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="flex-1" />
      <span className="w-12 shrink-0 text-right tabular-nums text-ink">{format(value)}</span>
    </label>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <p className="w-16 shrink-0 text-xs text-soft">{label}</p>
      {children}
    </div>
  );
}

/** The floating ball's look. Folded, it shows the ball as it is; opened, the choices are listed compactly. */
export function OrbCard() {
  const { t } = useI18n();
  const style = useOrb();
  const [open, setOpen] = useState(false);
  const set = (patch: Partial<typeof style>) => saveOrb({ ...style, ...patch });
  const glyphHex = ORB_GLYPH_COLORS.find((g) => g.id === style.glyphColor)?.hex ?? ORB_GLYPH_COLORS[0].hex;
  // The preview animates only for "always": 运行时 moves only while a task runs, and no task runs on this page, so it stays still here.
  const moving = style.motion === "always";
  return (
    <Card title={t("Floating ball")} hint={t("Appearance of the floating ball")}>
      <div className="rounded-xl border border-line p-4">
        <BallModePicker />
      </div>

      <div className="flex items-center gap-4">
        <div className="relative grid size-20 shrink-0 place-items-center">
          {moving &&
            (style.pulse === "ping" ? (
              <span className="agent-ping pointer-events-none absolute inset-1 rounded-full" style={{ ...orbCssVars(style), boxShadow: "0 0 0 var(--orb-ping-w) color-mix(in srgb, var(--orb-ring) 20%, transparent)" }} />
            ) : (
              <span className="agent-ring pointer-events-none absolute inset-1 rounded-full border-[3px]" style={{ ...orbCssVars(style), borderColor: "var(--orb-ring)", borderWidth: "var(--orb-ring-w)" }} />
            ))}
          <div
            className={`agent-orb relative grid size-14 place-items-center text-on-accent ${SHAPE_RADIUS[style.shape]}`}
            style={{ ...orbCssVars(style), color: glyphHex, clipPath: orbClip(style.shape) }}
            aria-hidden="true"
          >
            <BrandMark glyph={style.glyph} size={style.glyph === "star" ? 35 : 34} />
          </div>
        </div>
        <p className="min-w-0 flex-1 text-xs leading-relaxed text-soft">{t("Saved on this computer. Each browser keeps its own choice.")}</p>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className="shrink-0 rounded-lg border border-line px-3 py-1.5 text-sm text-soft hover:text-ink"
        >
          {open ? t("Collapse") : t("Customise")}
        </button>
      </div>

      {open && (
        <div className="space-y-3 border-t border-line pt-4">
          <Row label={t("Glyph")}>
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={t("Glyph")}>
              {ORB_GLYPHS.map((g) => {
                const on = style.glyph === g.id;
                return (
                  <button
                    key={g.id}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    aria-label={t(g.label)}
                    title={t(g.label)}
                    onClick={() => set({ glyph: g.id as OrbGlyph })}
                    className={`grid size-10 place-items-center rounded-lg border-2 text-ink ${on ? "border-ink bg-black/5" : "border-transparent hover:bg-black/5"}`}
                  >
                    <BrandMark glyph={g.id} size={24} />
                  </button>
                );
              })}
            </div>
          </Row>

          <Row label={t("Shape")}>
            <Segmented<OrbShape>
              label={t("Shape")}
              value={style.shape}
              onChange={(shape) => set({ shape })}
              options={ORB_SHAPES.map((s) => ({ id: s.id, label: t(s.label) }))}
            />
          </Row>

          <Row label={t("Background")}>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t("Background")}>
              {ORB_BACKGROUNDS.map((c) => {
                const on = style.background === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    aria-label={t(c.label)}
                    title={t(c.label)}
                    onClick={() => set({ background: c.id as OrbBackground })}
                    className={`size-7 rounded-full border-2 ${on ? "border-ink" : "border-transparent"}`}
                    style={{ background: `radial-gradient(120% 120% at 28% 18%, ${c.a} 0%, ${c.b} 50%, ${c.c} 100%)` }}
                  />
                );
              })}
            </div>
          </Row>

          <Row label={t("Glyph colour")}>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t("Glyph colour")}>
              {ORB_GLYPH_COLORS.map((c) => {
                const on = style.glyphColor === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    aria-label={t(c.label)}
                    title={t(c.label)}
                    onClick={() => set({ glyphColor: c.id as OrbGlyphColor })}
                    className={`size-7 rounded-full border-2 ${on ? "border-ink" : "border-transparent"}`}
                    style={{ background: c.hex, boxShadow: "inset 0 0 0 1px rgb(30 28 23 / 0.15)" }}
                  />
                );
              })}
            </div>
          </Row>

          <Row label={t("Ring")}>
            <Segmented<OrbPulse>
              label={t("Ring")}
              value={style.pulse}
              onChange={(pulse) => set({ pulse })}
              options={ORB_PULSES.map((p) => ({ id: p.id, label: t(p.label) }))}
            />
          </Row>

          <Row label={t("Motion")}>
            <Segmented<OrbMotion>
              label={t("Motion")}
              value={style.motion}
              onChange={(motion) => set({ motion })}
              options={ORB_MOTIONS.map((m) => ({ id: m.id, label: t(m.label) }))}
            />
          </Row>
          <Row label={t("Speed")}>
            <Slider
              label={t("Speed")}
              value={style.speed}
              min={0.5}
              max={2}
              step={0.1}
              format={(v) => `${v.toFixed(1)}×`}
              onChange={(speed) => set({ speed })}
            />
          </Row>

          <Row label={t("Thickness")}>
            {style.pulse === "ping" ? (
              <Slider
                label={t("Thickness")}
                value={style.pingWidth}
                min={1}
                max={6}
                step={1}
                format={(v) => `${v}px`}
                onChange={(pingWidth) => set({ pingWidth })}
              />
            ) : (
              <Slider
                label={t("Thickness")}
                value={style.ringWidth}
                min={1}
                max={6}
                step={1}
                format={(v) => `${v}px`}
                onChange={(ringWidth) => set({ ringWidth })}
              />
            )}
          </Row>

          <button
            type="button"
            onClick={() => saveOrb({ ...ORB_CLASSIC })}
            className="rounded-lg border border-line px-3 py-1.5 text-sm text-soft hover:text-ink"
          >
            {t("Restore the 15 Nov look")}
          </button>
        </div>
      )}
    </Card>
  );
}
