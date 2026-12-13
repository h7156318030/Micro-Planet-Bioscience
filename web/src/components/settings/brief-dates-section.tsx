"use client";

import { useEffect, useState } from "react";
import { acceptDate, getBrief, getProfile, rejectDate, saveProfile, scanDatesNow, type BriefTuning, type UserProfile } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, inputCls, btnSmall } from "@/components/settings/ui";

/**
 * Brief and dates, under the proactive agent: the dates to keep in view (you add them, or accept the ones found in your conversations) and
 * the morning brief. The jobs that read your conversations and write the brief are switched on or off under Jobs; these are their settings.
 * It has its own Save, separate from About you.
 */
export function BriefAndDatesSection() {
  const { t } = useI18n();
  const [draft, setDraft] = useState<UserProfile | null>(null);
  const [tuning, setTuning] = useState<BriefTuning | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = async () => {
    try {
      const [p, b] = await Promise.all([getProfile(), getBrief()]);
      setDraft(p);
      setTuning(b.tuning);
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (!draft) return <p className={`text-sm ${msg && !msg.ok ? "text-warn" : "text-soft"}`}>{msg ? msg.text : t("Loading…")}</p>;

  const setBrief = (patch: Partial<UserProfile["brief"]>) => setDraft({ ...draft, brief: { ...draft.brief, ...patch } });
  const setDeadlines = (deadlines: UserProfile["deadlines"]) => setDraft({ ...draft, deadlines });

  /** Keeps the form as it is (unsaved edits too): only the suggestions and the dates change here. */
  const takeDates = (p: UserProfile) => setDraft((d) => (d ? { ...d, deadlines: p.deadlines, proposed: p.proposed, rejected: p.rejected } : d));

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const saved = await saveProfile({
        deadlines: draft.deadlines.map((d) => ({ date: d.date, what: d.what })),
        brief: draft.brief,
      });
      setDraft((d) => (d ? { ...d, deadlines: saved.deadlines, brief: saved.brief } : saved));
      setMsg({ ok: true, text: t("Saved.") });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  const lookForDates = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await scanDatesNow();
      setMsg({ ok: true, text: t("Read {n} messages; suggested {m} dates.", { n: r.read, m: r.suggested }) });
      takeDates(await getProfile());
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  const decide = async (id: string, yes: boolean) => {
    try {
      takeDates(yes ? await acceptDate(id) : await rejectDate(id));
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };

  return (
    <div className="space-y-4">
      {msg && <p className={`text-sm ${msg.ok ? "text-accent" : "text-warn"}`}>{msg.text}</p>}

      <Card title={t("Dates to keep in view")}>
        {draft.deadlines.length === 0 && <p className="text-sm text-soft">{t("No dates yet.")}</p>}
        {draft.deadlines.map((d, i) => (
          <div key={`${d.id}-${i}`} className="flex flex-wrap items-center gap-2">
            <input
              type="date"
              aria-label={t("Date")}
              className={`${inputCls} w-auto`}
              value={d.date}
              onChange={(e) => setDeadlines(draft.deadlines.map((x, j) => (j === i ? { ...x, date: e.target.value } : x)))}
            />
            <input
              className={`${inputCls} min-w-[12rem] flex-1`}
              value={d.what}
              aria-label={t("What")}
              placeholder={t("e.g. grant draft")}
              onChange={(e) => setDeadlines(draft.deadlines.map((x, j) => (j === i ? { ...x, what: e.target.value } : x)))}
            />
            <button type="button" className="text-xs text-soft hover:text-warn" onClick={() => setDeadlines(draft.deadlines.filter((_, j) => j !== i))}>
              {t("Remove")}
            </button>
          </div>
        ))}
        <button type="button" className={btnSmall} onClick={() => setDeadlines([...draft.deadlines, { id: `new-${Date.now()}`, date: "", what: "" }])}>
          {t("Add a date")}
        </button>
      </Card>

      <Card title={t("Dates from your conversations")} hint={t("Once a day the app reads your own messages from the last 30 days and suggests any dates it finds. Nothing is added until you press Add. Only your messages are sent, and only to the helper model you chose.")}>
        <div>
          <button type="button" onClick={lookForDates} disabled={busy} className="text-xs text-soft hover:text-ink disabled:opacity-50">
            {t("Look now")}
          </button>
        </div>
        {draft.proposed.length === 0 && <p className="text-xs text-soft">{t("No suggestions waiting.")}</p>}
        {draft.proposed.map((p) => (
          <div key={p.id} className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-mono text-xs">{p.date}</span>
            <span className="min-w-[10rem] flex-1">{p.what}</span>
            <button type="button" onClick={() => decide(p.id, true)} className="rounded-md border border-line px-2.5 py-0.5 text-xs hover:border-accent">
              {t("Add")}
            </button>
            <button type="button" onClick={() => decide(p.id, false)} className="text-xs text-soft hover:text-warn">
              {t("Not a date")}
            </button>
          </div>
        ))}
      </Card>

      <Card title={t("Morning brief")} hint={t("One item in the inbox, with the reason for each thing in it. Nothing else interrupts you. Whether it is written at all is the switch “Morning brief” under Jobs; these are its time and its limits.")}>
        <div className="grid gap-3 sm:grid-cols-4">
          <label className="space-y-1">
            <span className="text-xs text-soft">{t("Brief at")}</span>
            <input type="time" className={inputCls} value={draft.brief.time} onChange={(e) => setBrief({ time: e.target.value })} />
          </label>
          <label className="space-y-1">
            <span className="text-xs text-soft">{t("Quiet from")}</span>
            <input type="time" className={inputCls} value={draft.brief.quiet_start} onChange={(e) => setBrief({ quiet_start: e.target.value })} />
          </label>
          <label className="space-y-1">
            <span className="text-xs text-soft">{t("Quiet until")}</span>
            <input type="time" className={inputCls} value={draft.brief.quiet_end} onChange={(e) => setBrief({ quiet_end: e.target.value })} />
          </label>
          <label className="space-y-1">
            <span className="text-xs text-soft">{t("Items at most")}</span>
            <select className={inputCls} value={draft.brief.cap} onChange={(e) => setBrief({ cap: Number(e.target.value) })}>
              {Array.from({ length: 10 }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        </div>
        {tuning && (
          <p className="text-xs text-soft">
            {t("The brief holds up to {n} items right now.", { n: tuning.cap })}
            {tuning.suppressed.length > 0 && ` ${t("Not shown for now (judged not useful): {kinds}.", { kinds: tuning.suppressed.join(", ") })}`}
          </p>
        )}
      </Card>

      <div className="flex justify-end">
        <button type="button" onClick={save} disabled={busy} className="rounded-md bg-accent px-4 py-1.5 text-sm text-white disabled:opacity-50 dark:text-black">
          {busy ? t("Saving…") : t("Save")}
        </button>
      </div>
    </div>
  );
}
