"use client";

import { CapabilityList, PROACTIVE_CAPABILITIES } from "@/components/settings/capabilities";
import { useCallback, useEffect, useState } from "react";
import { Help, Tabs } from "@/components/settings/ui";
import { getAnswerStyle, getModels, getProactive, getProfile, saveProfile, setAnswerStyle, setProactiveJob, type AnswerStyle, type BriefSettings, type ProactiveJob, type ProactiveStatus } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { PROACTIVE_EVENT } from "@/lib/orb";
import { Card, Segmented, Toggle, inputCls, panelStack, useUrlTab } from "@/components/settings/ui";
import { BriefAndDatesSection } from "@/components/settings/brief-dates-section";
import { OrbCard } from "@/components/settings/orb-card";
import { ChatAudit } from "@/components/settings/chat-audit";

/** Whether a job sends anything outside this computer, in words. Shown under each job's name. */
const OUTSIDE: Record<ProactiveJob["outside"], string> = {
  no: "Stays on this computer",
  model: "Calls only your own model",
  optional: "Outside request only when literature is on",
  yes: "Sends search words outside",
};

/** How long and how structured the proactive agent's answers are (P1-7). Concise is the default. Folded, it shows the current choice. */
function AnswerStyleCard() {
  const { t } = useI18n();
  const [style, setStyle] = useState<AnswerStyle>("concise");
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    getAnswerStyle()
      .then((r) => setStyle(r.style))
      .catch(() => undefined);
  }, []);
  const pick = (v: AnswerStyle) => {
    setStyle(v);
    setAnswerStyle(v).catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };
  const current = style === "standard" ? t("Standard") : style === "detailed" ? t("Detailed") : t("Concise");
  return (
    <Card title={t("Answer length")} hint={t("How long and how structured the proactive agent's answers are. Concise is the default; ask in a message when you want more detail.")}>
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-medium">{current}</span>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className="rounded-lg border border-line px-3 py-1.5 text-sm text-soft hover:text-ink"
        >
          {open ? t("Collapse") : t("Change")}
        </button>
      </div>
      {err && <p className="text-sm text-warn">{err}</p>}
      {open && (
        <Segmented
          label={t("Answer length")}
          value={style}
          onChange={pick}
          options={[
            { id: "concise", label: t("Concise") },
            { id: "standard", label: t("Standard") },
            { id: "detailed", label: t("Detailed") },
          ]}
        />
      )}
    </Card>
  );
}

/**
 * The main agent's background work, in three tabs: the jobs (each with its own switch, and its details folded away), the brief and
 * the dates the jobs work from, and the activity. A job's switch is the only switch for that job; the floating ball's settings hold the
 * master switch, which stops every job.
 */
export function ProactiveSection() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["jobs", "brief", "activity"] as const, "jobs");
  const [status, setStatus] = useState<ProactiveStatus | null>(null);
  const [brief, setBrief] = useState<BriefSettings | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  // the 主动模型 role: which model the background work runs on (set in Models → Helper models)
  const [workModel, setWorkModel] = useState<string | null>(null);
  useEffect(() => {
    getModels()
      .then((m) => {
        const id = m.roles.proactive_model_id;
        setWorkModel(id ? (m.models.find((x) => x.id === id)?.label ?? id) : null);
      })
      .catch(() => setWorkModel(null));
  }, []);

  const load = useCallback(async () => {
    try {
      setStatus(await getProactive());
      setMsg(null);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    load();
    getProfile()
      .then((p) => setBrief(p.brief))
      .catch(() => setBrief(null));
  }, [load]);

  // the master switch sits in the floating ball's settings; when it changes there, this list reloads
  useEffect(() => {
    const onChange = () => void load();
    window.addEventListener(PROACTIVE_EVENT, onChange);
    return () => window.removeEventListener(PROACTIVE_EVENT, onChange);
  }, [load]);

  const change = async (job: ProactiveJob, body: { on?: boolean; cap?: number }) => {
    setMsg(null);
    try {
      setStatus(await setProactiveJob(job.id, body));
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };

  /** The literature search that the prepare job may do (its words go to Europe PMC): a setting of the brief, shown with that job. */
  const setLiterature = async (on: boolean) => {
    if (!brief) return;
    setMsg(null);
    try {
      const p = await getProfile();
      const saved = await saveProfile({ deadlines: p.deadlines.map((d) => ({ date: d.date, what: d.what })), brief: { ...p.brief, prepare_literature: on } });
      setBrief(saved.brief);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const jobs = status?.jobs ?? [];
  const onCount = jobs.filter((j) => j.on).length;

  return (
    <div className="space-y-4">
      <Help title={t("What the proactive agent does")}>
        <CapabilityList groups={PROACTIVE_CAPABILITIES} />
      </Help>
      <Tabs
        label={t("Proactive agent")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "jobs", label: t("Jobs") },
          { id: "brief", label: t("Brief and dates") },
          { id: "activity", label: t("Activity") },
        ]}
      />

      {tab === "jobs" && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-card px-4 py-3 text-sm">
            <span className="text-soft">{t("OS-level system privilege, emergency pause, and audit log are managed centrally in Permissions.")}</span>
            <a href="/settings?section=permissions&tab=defaults" className="shrink-0 font-medium text-accent hover:underline">
              {t("Manage in Permissions →")}
            </a>
          </div>
          <OrbCard />
          <AnswerStyleCard />
          <Card
            hint={t("Each job is switched on or off separately. Where a job writes to the inbox, its daily cap limits how many items it adds in a day.")}
          >
            {msg && <p className="text-sm text-warn">{msg}</p>}
            <p className="text-sm text-soft">
              {t("The model-based jobs run on: {model}. Change it in Settings → Models → Helper models.", {
                model: workModel ?? t("the helper model, or the main model when none is set"),
              })}
            </p>
            <p className="text-sm text-soft">
              {status?.master ? t("{on} of {n} jobs on", { on: onCount, n: jobs.length }) : t("All jobs stop while the switch is off.")}
            </p>
            {jobs.map((j) => (
              <JobRow key={j.id} job={j} brief={brief} onChange={change} onLiterature={setLiterature} />
            ))}
          </Card>

          <p className="text-xs text-soft">
            {t("Not built yet: watching folders, calendars and mail as they change. Each would be a separate, read-only source you switch on. The jobs also do not run while the app is closed.")}
          </p>
        </>
      )}

      {tab === "brief" && <BriefAndDatesSection />}

      {tab === "activity" && (
        <>
          <Card hint={t("What the jobs did, newest first. A row appears when a job finds or writes something.")}>
            {status && status.log.length === 0 && <p className="text-sm text-soft">{t("Nothing has run yet.")}</p>}
            {status && status.log.length > 0 && (
              <ul className="divide-y divide-line text-sm">
                {status.log.map((r, i) => (
                  <li key={`${r.started}-${i}`} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                    <span className="min-w-0 flex-1">
                      <span className="font-medium">{t(r.title)}</span>
                      {r.subject && <span className="text-soft"> · {r.subject}</span>}
                    </span>
                    <span className="text-xs text-soft">
                      {new Date(r.started * 1000).toLocaleString()} · {t(r.result)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <ChatAudit />
        </>
      )}
    </div>
  );
}

/** One job: its name and switch always show; what it does, what it reads and writes, its cap and its options fold behind 详情. */
function JobRow({
  job: j,
  brief,
  onChange,
  onLiterature,
}: {
  job: ProactiveJob;
  brief: BriefSettings | null;
  onChange: (job: ProactiveJob, body: { on?: boolean; cap?: number }) => void;
  onLiterature: (on: boolean) => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <div className={panelStack}>
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="text-sm font-medium">{t(j.title)}</div>
          <div className={`text-xs ${j.outside === "yes" ? "text-warn" : "text-soft"}`}>{t(OUTSIDE[j.outside])}</div>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="text-xs text-soft hover:text-ink">
            {open ? t("Collapse") : t("Details")}
          </button>
          <Toggle checked={j.on} onChange={(on) => onChange(j, { on })} label={j.on ? t("On") : t("Off")} />
        </div>
      </div>
      {open && (
        <div className="space-y-3 border-t border-line pt-3">
          <p className="text-xs text-soft">{t(j.what)}</p>
          <p className="text-xs text-soft">
            {t("Reads: {reads}", { reads: t(j.reads) })} · {t("Writes: {writes}", { writes: t(j.writes) })}
          </p>
          {j.default_cap !== null && j.cap !== null && (
            <div className="flex flex-wrap items-center gap-3 text-xs text-soft">
              <label className="flex items-center gap-2">
                {t("Daily cap")}
                <CapInput key={`${j.id}-${j.cap}`} value={j.cap} disabled={!j.on} onSave={(n) => onChange(j, { cap: n })} />
              </label>
              <span>{t("Today: {today} of {cap}", { today: j.today ?? 0, cap: j.cap })}</span>
            </div>
          )}
          {j.id === "prepare" && brief && (
            <Toggle
              checked={brief.prepare_literature}
              onChange={onLiterature}
              label={t("Search new papers for my top topics")}
              hint={t("Off by default. When on, the topic words (only those) are sent to Europe PMC, and nothing else.")}
            />
          )}
        </div>
      )}
    </div>
  );
}

/** The daily cap of one job. It saves when you leave the box; a value that is not 0 to 100 is put back as it was. */
function CapInput({ value, disabled, onSave }: { value: number; disabled: boolean; onSave: (n: number) => void }) {
  const [draft, setDraft] = useState(String(value));
  return (
    <input
      type="number"
      min={0}
      max={100}
      value={draft}
      disabled={disabled}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => {
        const n = Math.round(Number(draft));
        if (draft.trim() !== "" && Number.isFinite(n) && n >= 0 && n <= 100 && n !== value) onSave(n);
        else setDraft(String(value));
      }}
      className={`${inputCls} w-20`}
    />
  );
}
