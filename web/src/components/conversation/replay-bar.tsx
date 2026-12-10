"use client";

import { useI18n } from "@/lib/i18n";

const SPEEDS = [0.5, 1, 1.5, 2, 3, 4, 8, 16];

/** The English name of the kind of step (the bar translates it). "Event" for a step without a name of its own. */
export function replayKind(type: string): string {
  const names: Record<string, string> = {
    llm: "Model call",
    reasoning: "Thinking",
    code: "Code",
    observation: "Output",
    tool: "Tool",
    plan: "Plan",
    answer: "Answer",
  };
  return names[type] ?? "Event";
}

/** The bar that plays a finished conversation back: play or pause, step, a slider for any point, the speed, and leaving the replay. */
export function ReplayBar({
  shown,
  total,
  kind,
  playing,
  speed,
  onToggle,
  onStep,
  onSeek,
  onSpeed,
  onExit,
  saveUrl,
}: {
  shown: number;
  total: number;
  /** What the last shown step is, e.g. "Code" (empty before the first step). */
  kind: string;
  playing: boolean;
  speed: number;
  onToggle: () => void;
  onStep: (delta: number) => void;
  onSeek: (n: number) => void;
  onSpeed: (s: number) => void;
  onExit: () => void;
  /** Where the replay is downloaded as one file that plays by itself (to send to someone). */
  saveUrl?: string;
}) {
  const { t } = useI18n();
  const btn = "grid h-8 w-8 place-items-center rounded-md border border-line text-sm hover:border-accent disabled:opacity-40";
  return (
    <div role="region" aria-label={t("Replay")} className="border-t border-line bg-panel px-5 py-3">
      <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-3">
        <button type="button" className={btn} onClick={() => onStep(-1)} disabled={shown <= 0} aria-label={t("Previous step")}>
          ‹
        </button>
        <button type="button" className={btn} onClick={onToggle} disabled={total === 0} aria-label={playing ? t("Pause") : t("Play")}>
          {playing ? "❚❚" : "▶"}
        </button>
        <button type="button" className={btn} onClick={() => onStep(1)} disabled={shown >= total} aria-label={t("Next step")}>
          ›
        </button>
        <input
          type="range"
          min={0}
          max={total}
          value={shown}
          onChange={(e) => onSeek(Number(e.target.value))}
          aria-label={t("Replay progress")}
          className="min-w-[10rem] flex-1 accent-[var(--accent)]"
        />
        <span className="shrink-0 text-xs tabular-nums text-soft">
          {shown}/{total}
          {kind ? ` · ${t(kind)}` : ""}
        </span>
        <select
          value={speed}
          onChange={(e) => onSpeed(Number(e.target.value))}
          aria-label={t("Speed")}
          className="h-8 rounded-md border border-line bg-card px-2 text-xs"
        >
          {SPEEDS.map((s) => (
            <option key={s} value={s}>
              {s}x
            </option>
          ))}
        </select>
        {saveUrl && (
          <a
            href={saveUrl}
            download
            title={t("One small file that plays this replay in any browser, with no program and no network. Send it to anyone.")}
            className="grid h-8 place-items-center rounded-md border border-line px-2.5 text-xs hover:border-accent"
          >
            {t("Save as a file")}
          </a>
        )}
        <button type="button" onClick={onExit} className="h-8 rounded-md px-2 text-xs text-soft hover:text-ink">
          {t("Exit replay")}
        </button>
      </div>
    </div>
  );
}
