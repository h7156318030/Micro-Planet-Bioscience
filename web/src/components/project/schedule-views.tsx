"use client";

import { useState } from "react";
import { sendAssistantMessage, type PlanSchedule, type PlanSuggestion } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

import { cardBox } from "@/components/settings/ui";
const DAY = 86400000;
const toMs = (iso: string) => new Date(`${iso}T00:00:00`).getTime();
const pad = (n: number) => String(n).padStart(2, "0");
const fmt = (ms: number) => {
  const d = new Date(ms);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

const RISK: Record<PlanSchedule["risk"], { label: string; cls: string }> = {
  no_items: { label: "Nothing to schedule yet", cls: "bg-paper-2 text-soft" },
  on_track: { label: "On track", cls: "bg-emerald-50 text-emerald-700" },
  at_risk: { label: "At risk", cls: "bg-amber-50 text-amber-700" },
  late: { label: "Forecast late", cls: "bg-red-50 text-red-700" },
};

const ASK_PROACTIVE =
  "请分析本项目的排期与进度：预计完成时间、逾期、受阻和停滞的事项，关键路径，并给出具体的调整方案。" +
  "需要改动计划时，先告诉我你要改什么，我确认后再动手。";

/** The schedule check: the risk, the forecast finish against the planned one, the critical path, what needs attention, and a way to ask
 * the proactive agent for a plan. Nothing here changes the plan by itself. */
export function ScheduleInsights({ projectId, schedule }: { projectId: string; schedule: PlanSchedule }) {
  const { t } = useI18n();
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const risk = RISK[schedule.risk];

  const ask = async () => {
    setBusy(true);
    setNote(null);
    try {
      await sendAssistantMessage(projectId, ASK_PROACTIVE, null);
      setNote(t("Sent to the proactive agent. Its answer is in the chat window."));
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const line = (s: PlanSuggestion): string => {
    switch (s.kind) {
      case "overdue":
        return t("{count} overdue: {titles}", { count: s.titles.length, titles: s.titles.join("、") });
      case "slip":
        return t("On the current progress the project finishes on {forecast}, {days} days after the planned {planned}.", {
          forecast: s.forecast,
          days: s.days,
          planned: s.planned,
        });
      case "behind":
        return t("{title} is at {progress}%, where the dates say it should be {expected}%.", { title: s.title, progress: s.progress, expected: s.expected });
      case "blocked":
        return t("Blocked: {titles}", { titles: s.titles.join("、") });
      case "stale":
        return t("Not updated for two weeks or more: {titles}", { titles: s.titles.join("、") });
      case "due_soon":
        return t("Due within seven days: {titles}", { titles: s.titles.join("、") });
    }
  };

  return (
    <div className={`space-y-3 ${cardBox}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-serif text-lg font-semibold">{t("Schedule check")}</p>
        <span className={`rounded-full px-2.5 py-0.5 text-xs ${risk.cls}`}>{t(risk.label)}</span>
      </div>
      <div className="grid gap-3 text-sm sm:grid-cols-4">
        <Stat label={t("Forecast finish")} value={schedule.forecast_end || "—"} />
        <Stat label={t("Planned finish")} value={schedule.planned_end || "—"} />
        <Stat
          label={t("Difference")}
          value={
            schedule.slip_days > 0
              ? t("{n} days late", { n: schedule.slip_days })
              : schedule.slip_days < 0
                ? t("{n} days early", { n: -schedule.slip_days })
                : t("On the day")
          }
        />
        <Stat label={t("Done in the last two weeks")} value={t("{n} a week", { n: schedule.velocity_per_week })} />
      </div>
      {schedule.critical_path.length > 0 && (
        <p className="text-xs text-soft">
          {t("Critical path")}: {schedule.critical_path.join(" → ")}
        </p>
      )}
      {schedule.suggestions.length > 0 ? (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {schedule.suggestions.map((s, i) => (
            <li key={`${s.kind}-${i}`}>{line(s)}</li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-soft">{t("Nothing needs attention right now.")}</p>
      )}
      <div className="flex flex-wrap items-center gap-3 border-t border-line pt-3">
        <button
          type="button"
          onClick={() => void ask()}
          disabled={busy}
          className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40"
        >
          {t("Ask the proactive agent for a plan")}
        </button>
        {note && <span className="text-xs text-soft">{note}</span>}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-paper-2 px-3 py-2">
      <div className="text-xs text-soft">{label}</div>
      <div className="mt-0.5 font-serif text-base font-semibold">{value}</div>
    </div>
  );
}

const LABEL_W = 200; // px: the item names column
const TIMELINE_W = 900; // px: the timeline is scaled to about this width, and scrolls sideways when the days are many

/** The Gantt chart: one bar per milestone and task from its start to its due date, filled to its progress; a dashed extension where the
 * forecast runs past the due date; a red line for today. Bars are coloured by what they are: done, blocked, late, overdue, or on the way. */
export function ScheduleGantt({ schedule, startDate, endDate }: { schedule: PlanSchedule; startDate: string; endDate: string }) {
  const { t } = useI18n();
  const rows = schedule.items;
  if (rows.length === 0) return <p className="text-sm text-soft">{t("Add milestones and tasks with dates to see them on the chart.")}</p>;
  const todayMs = toMs(schedule.today);
  const lo = Math.min(...rows.map((r) => toMs(r.start)), startDate ? toMs(startDate) : Infinity, todayMs) - 2 * DAY;
  const hi =
    Math.max(
      ...rows.map((r) => Math.max(toMs(r.end), toMs(r.forecast_end))),
      endDate ? toMs(endDate) : -Infinity,
      todayMs + 7 * DAY,
    ) + 2 * DAY;
  const days = Math.max(1, Math.round((hi - lo) / DAY));
  const px = Math.max(8, Math.min(30, Math.floor(TIMELINE_W / days)));
  const width = days * px;
  const x = (ms: number) => ((ms - lo) / DAY) * px;
  const weeks: number[] = [];
  for (let ms = lo; ms <= hi; ms += 7 * DAY) weeks.push(ms);
  const barColour = (r: PlanSchedule["items"][number]) =>
    r.done ? "bg-emerald-500" : r.blocked ? "bg-slate-400" : r.overdue ? "bg-red-500" : r.late ? "bg-amber-500" : "bg-accent";

  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <div className="relative" style={{ width: LABEL_W + width, minWidth: LABEL_W + 360 }}>
          <div className="flex border-b border-line text-micro text-soft" style={{ height: 22 }}>
            <div style={{ width: LABEL_W }} className="px-2 pt-1">
              {t("Item")}
            </div>
            <div className="relative" style={{ width }}>
              {weeks.map((ms) => (
                <span key={ms} className="absolute top-1" style={{ left: x(ms) }}>
                  {fmt(ms).slice(5)}
                </span>
              ))}
            </div>
          </div>
          {rows.map((r) => {
            const s = x(toMs(r.start));
            const e = x(toMs(r.end));
            const f = x(toMs(r.forecast_end));
            return (
              <div key={r.id} className="flex border-b border-line" style={{ height: 30 }}>
                <div style={{ width: LABEL_W }} className="flex items-center gap-1 truncate px-2 text-sm">
                  <span className="truncate">{r.title}</span>
                  {r.after_id && <span className="shrink-0 text-micro text-soft">{t("after another")}</span>}
                </div>
                <div className="relative" style={{ width }}>
                  <div
                    className={`absolute top-1.5 h-4 overflow-hidden rounded ${barColour(r)} bg-opacity-70`}
                    style={{ left: s, width: Math.max(6, e - s) }}
                    title={`${r.title}: ${r.start} → ${r.end} · ${r.progress}%`}
                  >
                    <div className="h-full bg-black/25" style={{ width: `${r.progress}%` }} />
                  </div>
                  {r.forecast_end > r.end && (
                    <div
                      className="absolute top-1.5 h-4 rounded-r border border-dashed border-amber-600"
                      style={{ left: e, width: Math.max(4, f - e) }}
                      title={t("Forecast finish: {date}", { date: r.forecast_end })}
                    />
                  )}
                </div>
              </div>
            );
          })}
          <div className="pointer-events-none absolute bottom-0 top-0 w-px bg-red-500/70" style={{ left: LABEL_W + x(todayMs) }} />
        </div>
      </div>
      <div className="flex flex-wrap gap-3 text-micro text-soft">
        <span>
          <span className="mr-1 inline-block size-2 rounded-full bg-accent" />
          {t("On the way")}
        </span>
        <span>
          <span className="mr-1 inline-block size-2 rounded-full bg-emerald-500" />
          {t("Done")}
        </span>
        <span>
          <span className="mr-1 inline-block size-2 rounded-full bg-amber-500" />
          {t("Forecast late")}
        </span>
        <span>
          <span className="mr-1 inline-block size-2 rounded-full bg-red-500" />
          {t("Overdue")}
        </span>
        <span>
          <span className="mr-1 inline-block size-2 rounded-full bg-slate-400" />
          {t("Blocked")}
        </span>
        <span>
          <span className="mr-1 inline-block size-2 border border-dashed border-amber-600" />
          {t("Forecast finish")}
        </span>
        <span>
          <span className="mr-1 inline-block h-2 w-px bg-red-500" />
          {t("Today")}
        </span>
      </div>
    </div>
  );
}
