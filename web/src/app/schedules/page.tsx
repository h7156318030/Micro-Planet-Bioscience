"use client";

import { useCallback, useEffect, useState } from "react";
import { createSchedule, deleteSchedule, listProjects, listSchedules, moveScheduleToOwnProject, runScheduleNow, updateSchedule, upcomingScheduleRuns, schedulerStatus, type Project, type SchedulerStatus, type Schedule, type ScheduleInput, type ScheduleKind, type ScheduleProjectMode } from "@/lib/api";
import { canMoveRuns, projectChoice, resultsPlace } from "@/lib/schedule-project";
import { useI18n } from "@/lib/i18n";
import { statusText } from "@/lib/server-text";
import { collapseRepeats, groupByDay, healthOf, nextUp, PRESETS, untilText, type Health, type Preset, type RunEntry } from "@/lib/schedule-view";
import { cardBox, inputCls } from "@/components/settings/ui";

const MAX_ACTIVE = 10;
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const EMPTY: ScheduleInput = { name: "", prompt: "", project_mode: "own", project_id: null, kind: "daily", time: "08:00", minutes: 60, weekdays: [0], day: 1, date: "", until: "", enabled: true };
const DOT: Record<Health, string> = { paused: "bg-line", failed: "bg-warn", running: "bg-amber-500", ok: "bg-accent", new: "bg-soft" };
const HEALTH_TEXT: Record<Health, string> = { paused: "Paused", failed: "Last run failed", running: "Running", ok: "Working", new: "Not run yet" };

/** The form's fields in the shape the server expects; only the fields of the chosen kind are sent. */
function toInput(form: ScheduleInput): ScheduleInput {
  const base = { name: form.name, prompt: form.prompt, ...projectChoice(form), enabled: form.enabled, until: form.until || null };
  switch (form.kind) {
    case "every":
      return { ...base, kind: "every", minutes: Number(form.minutes), time: null, weekdays: null, day: null, date: null };
    case "daily":
      return { ...base, kind: "daily", time: form.time, minutes: null, weekdays: null, day: null, date: null };
    case "weekly":
      return { ...base, kind: "weekly", weekdays: form.weekdays ?? [], time: form.time, minutes: null, day: null, date: null };
    case "monthly":
      return { ...base, kind: "monthly", day: Number(form.day), time: form.time, minutes: null, weekdays: null, date: null };
    default:
      return { ...base, kind: "once", date: form.date, time: form.time, minutes: null, weekdays: null, day: null };
  }
}

function describe(s: Schedule, t: (text: string) => string): string {
  const sc = s.schedule;
  let text: string;
  if (sc.kind === "every") text = `${t("Every")} ${sc.minutes} ${t("minutes")}`;
  else if (sc.kind === "daily") text = `${t("Every day at")} ${sc.time}`;
  else if (sc.kind === "weekly") text = `${t("Every week on")} ${(sc.weekdays ?? []).map((d) => t(WEEKDAYS[d])).join(", ")} ${t("at")} ${sc.time}`;
  else if (sc.kind === "monthly") text = `${t("Every month on day")} ${sc.day} ${t("at")} ${sc.time}`;
  else text = `${t("Once on")} ${sc.date} ${t("at")} ${sc.time}`;
  return sc.until ? `${text} · ${t("until")} ${sc.until}` : text;
}

/** A switch: on means the schedule runs. */
function Switch({ on, onChange, label }: { on: boolean; onChange: () => void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} title={label} onClick={onChange} className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${on ? "bg-accent" : "bg-line"}`}>
      <span className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-all ${on ? "left-[1.1rem]" : "left-0.5"}`} />
    </button>
  );
}

/** The next two weeks as an agenda: each day with what runs on it (a job that repeats within the day is shown once, with its count). */
function Agenda({ runs, now, when }: { runs: RunEntry[]; now: number; when: (epoch: number) => string }) {
  const { t, lang } = useI18n();
  const [all, setAll] = useState(false);
  if (!now) return null;
  const days = groupByDay(runs, now);
  const shown = all ? days : days.slice(0, 5);
  const time = (epoch: number) => new Date(epoch * 1000).toLocaleTimeString(lang === "zh" ? "zh-CN" : "en-US", { hour: "2-digit", minute: "2-digit", hour12: false });
  const label = (offset: number, day: string) =>
    offset === 0 ? t("Today") : offset === 1 ? t("Tomorrow") : new Date(`${day}T12:00:00`).toLocaleDateString(lang === "zh" ? "zh-CN" : "en-US", { weekday: "short", month: "short", day: "numeric" });
  return (
    <section aria-label={t("Next 14 days")} className={`mt-5 ${cardBox}`}>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-serif text-lg font-semibold">{t("Next 14 days")}</h2>
        <span className="text-xs text-soft">{t("{n} runs", { n: runs.length })}</span>
      </div>
      <ol className="mt-3 space-y-2.5">
        {shown.map((g) => (
          <li key={g.day} className="grid grid-cols-[5.5rem_1fr] gap-3 text-sm">
            <span className={`pt-0.5 text-xs ${g.offset === 0 ? "font-semibold text-accent" : "text-soft"}`}>{label(g.offset, g.day)}</span>
            <ul className="space-y-1">
              {collapseRepeats(g.items).map((e) => (
                <li key={e.job_id} className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-mono text-xs tabular-nums text-soft" title={when(e.first)}>
                    {time(e.first)}
                  </span>
                  <span className="min-w-0 truncate">{e.name}</span>
                  {e.count > 1 && <span className="text-xs text-soft">× {e.count}</span>}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      {days.length > 5 && (
        <button type="button" onClick={() => setAll((v) => !v)} className="mt-3 text-xs text-accent hover:underline">
          {all ? t("Show fewer days") : t("Show all {n} days", { n: days.length })}
        </button>
      )}
    </section>
  );
}

export default function SchedulesPage() {
  const { t, lang } = useI18n();
  const [tab, setTab] = useState<"schedules" | "activity">("schedules");
  const [jobs, setJobs] = useState<Schedule[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [form, setForm] = useState<ScheduleInput>(EMPTY);
  const [creating, setCreating] = useState(false);
  // the schedule being changed (the form below is the same one as for a new schedule)
  const [editing, setEditing] = useState<string | null>(null);
  const [agenda, setAgenda] = useState<RunEntry[]>([]);
  const [scheduler, setScheduler] = useState<SchedulerStatus | null | "offline">(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(0);

  const refresh = useCallback(async () => {
    try {
      setJobs(await listSchedules());
      upcomingScheduleRuns(14).then((r) => setAgenda(r.runs)).catch(() => {});
      listProjects().then(setProjects).catch(() => {});
      schedulerStatus().then(setScheduler).catch(() => setScheduler("offline"));
      setLoaded(true);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(refresh, 0);
    const timer = setInterval(refresh, 30000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [refresh]);

  // The clock is read after mount and kept up to date, so "in 5 min" stays right.
  useEffect(() => {
    const tick = () => setNow(Date.now() / 1000);
    const first = setTimeout(tick, 0);
    const timer = setInterval(tick, 30000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, []);

  const active = jobs.filter((j) => j.enabled).length;
  const upNext = nextUp(jobs);

  const applyPreset = (p: Preset) =>
    setForm((f) => ({ ...f, kind: p.kind as ScheduleKind, time: p.time ?? f.time, weekdays: p.weekdays ?? f.weekdays, minutes: p.minutes ?? f.minutes, day: p.day ?? f.day }));

  const edit = (job: Schedule) => {
    const sc = job.schedule;
    setForm({
      name: job.name,
      prompt: job.prompt,
      project_id: job.project_id,
      project_mode: job.project_mode ?? "own",
      kind: sc.kind as ScheduleKind,
      minutes: sc.minutes ?? 60,
      time: sc.time ?? "08:00",
      weekdays: sc.weekdays ?? [0],
      day: sc.day ?? 1,
      date: sc.date ?? "",
      until: sc.until ?? "",
      enabled: job.enabled,
    });
    setEditing(job.id);
    setCreating(true);
    setMessage("");
    window.scrollTo?.({ top: 0 });
  };

  const save = async () => {
    setBusy(true);
    setMessage("");
    try {
      if (editing) await updateSchedule(editing, toInput(form));
      else await createSchedule(toInput(form));
      setForm(EMPTY);
      setEditing(null);
      setCreating(false);
      await refresh();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const testRun = async (job: Schedule) => {
    if (!window.confirm(t("A test run really runs the question now. The schedule's own times do not change. Run it now?"))) return;
    setMessage("");
    try {
      const res = await runScheduleNow(job.id);
      setMessage(`${t("Started")} ${job.name}. ${t("The result will appear in the history on the left.")} (${res.conversation_id})`);
      await refresh();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  const toggle = async (job: Schedule) => {
    try {
      const sc = job.schedule;
      const input: ScheduleInput = {
        name: job.name,
        prompt: job.prompt,
        ...projectChoice(job),
        kind: sc.kind as ScheduleKind,
        minutes: sc.minutes ?? null,
        time: sc.time ?? null,
        weekdays: sc.weekdays ?? null,
        day: sc.day ?? null,
        date: sc.date ?? null,
        until: sc.until ?? null,
        enabled: !job.enabled,
      };
      await updateSchedule(job.id, input);
      await refresh();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  const moveRuns = async (job: Schedule) => {
    if (!window.confirm(t("Give “{name}” a project of its own and move its earlier runs there? Sessions you filed in other projects stay where they are. Nothing is deleted.", { name: job.name }))) return;
    setMessage("");
    try {
      const out = await moveScheduleToOwnProject(job.id);
      setMessage(t("“{name}” now has a project of its own; {n} earlier sessions were moved there.", { name: job.name, n: out.moved }));
      await refresh();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  const remove = async (job: Schedule) => {
    if (!window.confirm(t("Delete this schedule? Past results stay in the history."))) return;
    try {
      await deleteSchedule(job.id);
      await refresh();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  const when = (epoch: number) => new Date(epoch * 1000).toLocaleString(lang === "zh" ? "zh-CN" : "en-US");
  const runLabel: Record<string, string> = { started: "Started", test: "Test run", failed: "Failed", missed: "Missed (not started)" };
  const field = "mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 outline-none focus:border-accent";

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-6 py-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="font-serif text-3xl font-semibold">{t("Schedules")}</h1>
            <p className="mt-1 text-sm text-soft">{t("Run a saved question on a schedule. Each run works in auto mode (no questions asked) and its result is saved in the history.")}</p>
            <p className="mt-1 text-xs text-soft">{t("A schedule runs only while this app is open and the computer is awake. A run that was due while it was closed starts when it opens again, and says how late it was.")}</p>
          </div>
          {tab === "schedules" && (
            <button
              type="button"
              onClick={() => {
                setEditing(null);
                setForm(EMPTY);
                setCreating((v) => !v);
              }}
              aria-expanded={creating}
              className="rounded-lg bg-accent px-3.5 py-2 text-sm text-white dark:text-black"
            >
              ＋ {t("New schedule")}
            </button>
          )}
        </div>

        {scheduler === "offline" && <p className="mt-4 rounded-lg border border-warn/50 bg-card p-3 text-sm text-warn">{t("The app's server cannot be reached, so nothing is being scheduled right now.")}</p>}
        {scheduler && scheduler !== "offline" && (!scheduler.running || scheduler.error || scheduler.overdue.length > 0 || scheduler.waiting) && (
          <div className="mt-4 rounded-lg border border-warn/50 bg-card p-3 text-sm text-warn" role="status">
            {!scheduler.running && <p>{t("The scheduler is not checking right now. Restart the app if this stays.")}</p>}
            {scheduler.error && <p>{t("The last check failed: {error}", { error: scheduler.error })}</p>}
            {scheduler.waiting && <p>{t("A run is waiting: {reason}", { reason: scheduler.waiting })}</p>}
            {scheduler.overdue.map((o) => (
              <p key={o.id}>{t("“{name}” was due at {time} and has not started.", { name: o.name, time: new Date(o.due * 1000).toLocaleString() })}</p>
            ))}
          </div>
        )}
        <div role="tablist" aria-label={t("Schedules")} className="mt-5 flex gap-1 border-b border-line">
          {([["schedules", "Schedules"]] as const).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
              className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === id ? "border-accent font-medium text-ink" : "border-transparent text-soft hover:text-ink"}`}
            >
              {t(label)}
              {id === "schedules" && <span className="ml-1.5 text-xs text-soft">{jobs.length}</span>}
            </button>
          ))}
        </div>

        {tab === "schedules" && (
          <>
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              <div className={cardBox}>
                <p className="text-xs text-soft">{t("Switched on")}</p>
                <p className="mt-1 font-serif text-2xl font-semibold">
                  {active} <span className="text-sm font-normal text-soft">/ {MAX_ACTIVE}</span>
                </p>
              </div>
              <div className={`${cardBox} sm:col-span-2`}>
                <p className="text-xs text-soft">{t("Next run")}</p>
                {upNext && upNext.next_run ? (
                  <p className="mt-1 truncate text-sm">
                    <span className="font-medium">{upNext.name}</span> · {now ? untilText(upNext.next_run, now, t) : ""} <span className="text-xs text-soft">({when(upNext.next_run)})</span>
                  </p>
                ) : (
                  <p className="mt-1 text-sm text-soft">{t("Nothing is due. Switch a schedule on, or create one.")}</p>
                )}
              </div>
            </div>
            <p className="mt-3 text-xs text-soft">
              {t("A schedule runs only while Micro-Planet Bioscience is open on this computer. If the agent is busy, the run is retried a minute later. A run more than a week late is not started.")}
            </p>

            {agenda.length > 0 && <Agenda runs={agenda} now={now} when={when} />}

            {message && (
              <p role="status" className="mt-4 rounded-lg border border-line bg-card p-3 text-sm">
                {message}
              </p>
            )}

            {creating && (
              <section className={`mt-5 ${cardBox}`}>
                {editing && <p className="mb-3 text-sm font-medium">{t("Change this schedule")}</p>}
                <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={t("Quick choices")}>
                  <span className="mr-1 text-xs text-soft">{t("Quick choices")}</span>
                  {PRESETS.map((p) => (
                    <button key={p.id} type="button" onClick={() => applyPreset(p)} className="rounded-full border border-line px-2.5 py-0.5 text-xs text-soft hover:border-accent hover:text-ink">
                      {t(p.label)}
                    </button>
                  ))}
                </div>
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <label className="text-sm">
                    {t("Name")}
                    <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} maxLength={80} className={field} />
                  </label>
                  <label className="text-sm">
                    {t("How often")}
                    <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as ScheduleKind })} className={field}>
                      <option value="daily">{t("Every day at a set time")}</option>
                      <option value="weekly">{t("Every week on chosen days")}</option>
                      <option value="monthly">{t("Every month on a set day")}</option>
                      <option value="every">{t("Every N minutes")}</option>
                      <option value="once">{t("Once, on a date")}</option>
                    </select>
                  </label>
                  {form.kind === "every" && (
                    <label className="text-sm">
                      {t("Minutes between runs (5 to 44640)")}
                      <input type="number" min={5} max={44640} value={form.minutes ?? 60} onChange={(e) => setForm({ ...form, minutes: Number(e.target.value) })} className={field} />
                    </label>
                  )}
                  {form.kind !== "every" && (
                    <label className="text-sm">
                      {t("Time (this computer's clock)")}
                      <input type="time" value={form.time ?? ""} onChange={(e) => setForm({ ...form, time: e.target.value })} className={field} />
                    </label>
                  )}
                  {form.kind === "weekly" && (
                    <fieldset className="text-sm sm:col-span-2">
                      <legend>{t("Days of the week")}</legend>
                      <div className="mt-1 flex flex-wrap gap-2">
                        {WEEKDAYS.map((name, i) => {
                          const on = (form.weekdays ?? []).includes(i);
                          return (
                            <label key={name} className={`flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1 ${on ? "border-accent bg-accent-soft text-accent" : "border-line"}`}>
                              <input
                                type="checkbox"
                                className="sr-only"
                                checked={on}
                                onChange={() => setForm({ ...form, weekdays: on ? (form.weekdays ?? []).filter((d) => d !== i) : [...(form.weekdays ?? []), i] })}
                              />
                              {t(name)}
                            </label>
                          );
                        })}
                      </div>
                    </fieldset>
                  )}
                  {form.kind === "monthly" && (
                    <label className="text-sm">
                      {t("Day of the month (1 to 28)")}
                      <input type="number" min={1} max={28} value={form.day ?? 1} onChange={(e) => setForm({ ...form, day: Number(e.target.value) })} className={field} />
                    </label>
                  )}
                  {form.kind === "once" && (
                    <label className="text-sm">
                      {t("Date")}
                      <input type="date" value={form.date ?? ""} onChange={(e) => setForm({ ...form, date: e.target.value })} className={field} />
                    </label>
                  )}
                  {form.kind !== "every" && form.kind !== "once" && (
                    <label className="text-sm">
                      {t("Until (optional)")}
                      <input type="date" value={form.until ?? ""} onChange={(e) => setForm({ ...form, until: e.target.value })} className={field} />
                    </label>
                  )}
                  <label className="text-sm">
                    {t("Where the results are kept")}
                    <select value={form.project_mode ?? "own"} onChange={(e) => setForm({ ...form, project_mode: e.target.value as ScheduleProjectMode })} className={field}>
                      <option value="own">{t("A project of its own (recommended)")}</option>
                      <option value="existing">{t("A project I choose")}</option>
                      <option value="shared">{t("The shared Scheduled project")}</option>
                    </select>
                  </label>
                  {form.project_mode === "existing" ? (
                    <label className="text-sm">
                      {t("Project")}
                      <select value={projects.some((p) => p.id === form.project_id && !p.default) ? (form.project_id ?? "") : ""} onChange={(e) => setForm({ ...form, project_id: e.target.value || null })} className={field}>
                        <option value="">{t("Choose project")}</option>
                        {projects.filter((p) => !p.default && !p.archived).map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : (
                    <p className="self-end pb-2 text-xs text-soft">
                      {form.project_mode === "shared" ? t("Tasks kept in the same project share its memory, background and files.") : t("Its memory, background and files stay apart from every other task.")}
                    </p>
                  )}
                  <label className="text-sm sm:col-span-2">
                    {t("Question to run")}
                    <textarea value={form.prompt} onChange={(e) => setForm({ ...form, prompt: e.target.value })} rows={3} maxLength={20000} className={`${inputCls} mt-1 !px-3 !py-2`} />
                  </label>
                </div>
                <div className="mt-3 flex justify-end gap-2">
                  <button type="button" onClick={() => { setCreating(false); setEditing(null); setForm(EMPTY); }} className="rounded-lg border border-line px-4 py-2 text-sm hover:border-accent">
                    {t("Cancel")}
                  </button>
                  <button type="button" disabled={busy || !form.prompt.trim() || (form.project_mode === "existing" && !projects.some((p) => p.id === form.project_id && !p.default))} onClick={save} className="rounded-lg bg-accent px-4 py-2 text-sm text-white disabled:opacity-50 dark:text-black">
                    {t("Save schedule")}
                  </button>
                </div>
              </section>
            )}

            {loaded && jobs.length === 0 ? (
              <div className="mt-6 rounded-xl border border-dashed border-line p-10 text-center">
                <p className="text-sm text-soft">{t("No schedules yet. A schedule asks the agent the same question at a set time, for example a weekly literature digest.")}</p>
                {!creating && (
                  <button type="button" onClick={() => setCreating(true)} className="mt-3 rounded-lg bg-accent px-3.5 py-2 text-sm text-white dark:text-black">
                    ＋ {t("New schedule")}
                  </button>
                )}
              </div>
            ) : (
              <ul className="mt-5 grid gap-3">
                {jobs.map((job) => {
                  const health = healthOf(job);
                  return (
                    <li key={job.id} className={`${cardBox} ${job.enabled ? "" : "opacity-75"}`}>
                      <div className="flex items-start gap-3">
                        <span className={`mt-1.5 size-2.5 shrink-0 rounded-full ${DOT[health]}`} title={t(HEALTH_TEXT[health])} />
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-baseline gap-x-3">
                            <p className="font-serif text-base font-semibold">{job.name}</p>
                            <span className="text-xs text-soft">{describe(job, t)}</span>
                          </div>
                          <p className="mt-1 line-clamp-2 text-sm text-soft">{job.prompt}</p>
                          <p className="mt-1.5 flex flex-wrap items-center gap-x-2 text-xs text-soft">
                            <span>{t("Results in")}:</span>
                            {job.project_name ? (
                              <a href={`/project?id=${encodeURIComponent((job.project_mode === "shared" ? "scheduled" : job.project_mode === "own" ? job.own_project : job.project_id) ?? "")}`} className="text-accent hover:underline">
                                {job.project_name}
                              </a>
                            ) : null}
                            <span>{resultsPlace(job, t)}</span>
                          </p>
                          <p className="mt-1.5 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-soft">
                            <span>
                              {t("Next run")}: {job.enabled && job.next_run ? `${now ? untilText(job.next_run, now, t) : ""} (${when(job.next_run)})` : job.enabled ? t("none") : t("paused")}
                            </span>
                            {job.last_status && (
                              <span className={health === "failed" ? "text-warn" : ""}>
                                {t("Last run")}: {statusText(job.last_status)}
                                {job.last_run ? ` · ${when(job.last_run)}` : ""}
                              </span>
                            )}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-3">
                          <Switch on={job.enabled} onChange={() => toggle(job)} label={job.enabled ? t("Pause") : t("Resume")} />
                        </div>
                      </div>
                      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-2 text-xs">
                        <button type="button" onClick={() => testRun(job)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent">
                          {t("Run now")}
                        </button>
                        <button type="button" onClick={() => edit(job)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent">
                          {t("Edit")}
                        </button>
                        {canMoveRuns(job) && (
                          <button type="button" onClick={() => moveRuns(job)} className="rounded-md border border-line px-2.5 py-1 hover:border-accent">
                            {t("Move to its own project")}
                          </button>
                        )}
                        <details className="text-soft">
                          <summary className="cursor-pointer select-none rounded-md px-2 py-1 hover:text-accent">
                            {t("History")} ({(job.history ?? []).length})
                          </summary>
                          {(job.history ?? []).length === 0 ? (
                            <p className="mt-1">{t("No runs yet.")}</p>
                          ) : (
                            <ul className="mt-1 grid gap-1">
                              {[...(job.history ?? [])].reverse().map((run, i) => (
                                <li key={`${run.time}-${i}`} className="flex flex-wrap gap-2">
                                  <span>{when(run.time)}</span>
                                  <span>{t(runLabel[run.status] ?? run.status)}</span>
                                  {run.conversation_id && (
                                    <a href={`/?open=${encodeURIComponent(run.conversation_id)}`} className="font-mono text-accent hover:underline">
                                      {run.conversation_id.slice(0, 8)}
                                    </a>
                                  )}
                                  {run.detail && <span className="text-warn">{run.detail}</span>}
                                  {run.late_seconds ? <span className="text-soft">{t("started {n} min after its time", { n: Math.round(run.late_seconds / 60) })}</span> : null}
                                </li>
                              ))}
                            </ul>
                          )}
                        </details>
                        <button type="button" onClick={() => remove(job)} className="ml-auto rounded-md px-2.5 py-1 text-soft hover:text-warn">
                          {t("Delete")}
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        )}
      </div>
    </div>
  );
}
