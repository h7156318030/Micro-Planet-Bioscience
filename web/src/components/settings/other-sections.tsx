"use client";

import { useCallback, useEffect, useState } from "react";
import { CapabilityList, TOOL_CAPABILITIES } from "@/components/settings/capabilities";
import {
  clearAllData,
  downloadExport,
  getConnections,
  getDataInfo,
  getHealth,
  getMetrics,
  getModels,
  getSettings,
  getUsage,
  putSettings,
  setModelRoles,
  type Connections,
  type DataInfo,
  type Health,
  type Metrics,
  type ModelRoles,
  type SettingsValues,
  type SettingsView,
  type Usage,
} from "@/lib/api";
import { formatSize } from "@/components/results/results-panel";
import { useI18n } from "@/lib/i18n";
import { Card, Help, Toggle, alertError, btnDanger, btnPrimary, btnSecondary, inputCls, panel } from "@/components/settings/ui";
import { DeviceCard } from "@/components/settings/device-card";

type ReloadField = "use_tool_retriever" | "commercial_mode";

/** A setting the agent reads when it starts. Changing it rebuilds the agent, so it is saved explicitly, not on each change. */
function ReloadSetting({
  field,
  title,
  hint,
  label,
  toggleHint,
  showStatus = false,
}: {
  field: ReloadField;
  title: string;
  hint: string;
  label: string;
  toggleHint: string;
  showStatus?: boolean;
}) {
  const { t } = useI18n();
  const [saved, setSaved] = useState<boolean | null>(null);
  const [value, setValue] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let alive = true;
    getSettings()
      .then((v) => {
        if (!alive) return;
        const current = v.values[field];
        setSaved(current);
        setValue(current);
      })
      .catch((e) => alive && setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));
    const poll = () =>
      getHealth()
        .then((h) => alive && setHealth(h))
        .catch(() => {});
    poll();
    const i = setInterval(poll, 3000);
    return () => {
      alive = false;
      clearInterval(i);
    };
  }, [field]);

  const changed = saved !== null && value !== saved;
  const status = !health
    ? t("Connecting…")
    : health.agent_error
      ? t("Failed to load: {error}", { error: health.agent_error })
      : health.agent_ready
        ? t("Agent ready")
        : t("Agent loading…");

  const save = async () => {
    setSaving(true);
    setMsg(null);
    try {
      const patch = { [field]: value } as Partial<SettingsValues>;
      const v = await putSettings(patch);
      setSaved(v.values[field]);
      setMsg({ ok: true, text: t("Saved. The agent is reloading; do not start a task until it finishes.") });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card title={title} hint={showStatus ? `${hint} ${t("Current status: {status}", { status })}` : hint}>
      <Toggle checked={value} onChange={setValue} label={label} hint={toggleHint} />
      {msg && (
        <p role="status" className={`rounded-lg border p-3 text-sm ${msg.ok ? "border-accent/50 text-accent" : "border-warn/50 text-warn"}`}>
          {msg.text}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={save} disabled={saving || !changed || !!health?.busy} className={btnPrimary}>
          {saving ? t("Saving…") : t("Save and reload agent")}
        </button>
        {health?.busy && <p className="text-xs text-warn">{t("A task is running. You can save when it finishes.")}</p>}
      </div>
    </Card>
  );
}

/** The switches for what the agent may reach beyond the project's own files. Each one is saved at once and applies to the next task. */
const AGENT_FLAGS = [
  // browser and computer control are set once, in the "Browser and computer" card above (they were listed twice)
  { field: "library_access", label: "Library access", hint: "The agent may search and read your file libraries and paper library when a task needs them." },
  { field: "memory_auto", label: "Suggest memories after tasks", hint: "After a task, the agent may suggest lasting facts for the memory. You approve each one before it is used." },
  { field: "result_check", label: "Review each answer", hint: "Each answer is checked against the task before it is shown; a weak answer is revised once." },
] as const;

type AgentFlagField = (typeof AGENT_FLAGS)[number]["field"];

function AgentFlags() {
  const { t } = useI18n();
  const [values, setValues] = useState<Partial<Record<AgentFlagField, boolean>> | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    getModels()
      .then((v) => {
        const picked: Partial<Record<AgentFlagField, boolean>> = {};
        for (const f of AGENT_FLAGS) picked[f.field] = Boolean(v.roles[f.field]);  // the switches live with the model roles, as the device and memory panels read them
        setValues(picked);
      })
      .catch((e) => setMsg(e instanceof Error ? e.message : String(e)));
  }, []);
  const set = async (field: AgentFlagField, on: boolean) => {
    setMsg(null);
    try {
      await setModelRoles({ [field]: on } as Partial<ModelRoles>);
      setValues((prev) => ({ ...(prev ?? {}), [field]: on }));
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };
  if (!values) return <p className="text-sm text-soft">{msg ?? t("Loading…")}</p>;
  return (
    <div className="space-y-2">
      {AGENT_FLAGS.map((f) => (
        <Toggle key={f.field} checked={values[f.field] ?? false} onChange={(on) => void set(f.field, on)} label={t(f.label)} hint={t(f.hint)} />
      ))}
      {msg && <p className="text-xs text-warn">{msg}</p>}
    </div>
  );
}

/** The main agent's capabilities, its switches, the tool retrieval setting and the device it can use. */
export function AgentSection() {
  const { t } = useI18n();
  return (
    <div className="space-y-6">
      <Help title={t("What the agent can do")}>
        <p className="mb-3">{t("The same capabilities serve a task and the proactive agent's chat. Each project's own files, skills and notes are added to every task.")}</p>
        <CapabilityList groups={TOOL_CAPABILITIES} />
      </Help>
      <Card title={t("Switches")} hint={t("What the agent may reach beyond the project's own files. Each switch applies to the next task.")}>
        <AgentFlags />
      </Card>
      <ReloadSetting
        field="use_tool_retriever"
        title={t("Tools")}
        hint={t("Which tools the agent considers for each task.")}
        label={t("Choose relevant tools before acting")}
        toggleHint={t("When on, each task makes one extra model call, but the prompt is shorter and more accurate. When off, the descriptions of all tools go into the prompt, which costs more context.")}
        showStatus
      />
      <DeviceCard />
    </div>
  );
}

/** Which datasets the agent may use. It is about data, so it sits with Data and privacy. */
export function DatasetLicenceCard() {
  const { t } = useI18n();
  return (
    <ReloadSetting
      field="commercial_mode"
      title={t("Dataset licence")}
      hint={t("Which datasets the agent may use.")}
      label={t("Commercial mode")}
      toggleHint={t("When on, datasets marked for non-commercial use upstream are excluded. Turn this on before any commercial use, and check each data source's licence yourself.")}
    />
  );
}

export function UsageSection() {
  const { t } = useI18n();
  const [u, setU] = useState<Usage | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    getUsage()
      .then((v) => alive && setU(v))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, []);
  if (!u) return <p className={`text-sm ${error ? "text-warn" : "text-soft"}`}>{error ?? t("Loading…")}</p>;
  const max = Math.max(1, ...u.series.map((d) => d.tasks));
  const today = u.series[u.series.length - 1]?.tasks ?? 0;
  const stat = (label: string, value: string) => (
    <div className={panel}>
      <div className="text-xs text-soft">{label}</div>
      <div className="mt-0.5 font-serif text-2xl font-semibold">{value}</div>
    </div>
  );
  return (
    <Card
      hint={t("Tasks and code runs recorded on this computer. ChatGPT quota is counted by OpenAI and is not visible here; for OpenRouter spending, check its website.")}
    >
      <div className="grid gap-3 sm:grid-cols-4">
        {stat(t("Tasks today"), String(today))}
        {stat(t("Total tasks"), String(u.tasks_total))}
        {stat(t("Code runs"), t("{n} segments", { n: u.code_runs }))}
        {stat(t("Total code time"), t("{n} s", { n: u.code_seconds }))}
      </div>
      <div>
        <p className="mb-1 text-xs text-soft">{t("Tasks per day, last 14 days")}</p>
        <div className="flex h-28 items-end gap-1" role="img" aria-label={t("Tasks per day, last 14 days")}>
          {u.series.map((d) => (
            <div key={d.day} className="flex h-full flex-1 flex-col items-center justify-end gap-1" title={t("{day}: {tasks} tasks", { day: d.day, tasks: d.tasks })}>
              <span className="text-micro text-soft">{d.tasks || ""}</span>
              <span className="w-full rounded-sm bg-accent" style={{ height: `${Math.max(d.tasks ? 6 : 2, (d.tasks / max) * 80)}%`, opacity: d.tasks ? 1 : 0.25 }} />
              <span className="text-micro text-soft">{d.day.slice(8)}</span>
            </div>
          ))}
        </div>
      </div>
      <p className="text-xs text-soft">
        {t("Done {done} · Error {error} · Stopped {stopped} · Interrupted {interrupted}", {
          done: u.status.done ?? 0,
          error: u.status.error ?? 0,
          stopped: u.status.cancelled ?? 0,
          interrupted: u.status.interrupted ?? 0,
        })}
      </p>
      <MetricsBlock />
    </Card>
  );
}

/** Speed, size and failure figures from the task history (GET /api/metrics). Shown only when the figures load. */
function MetricsBlock() {
  const { t } = useI18n();
  const [m, setM] = useState<Metrics | null>(null);
  useEffect(() => {
    let alive = true;
    getMetrics(30)
      .then((v) => alive && setM(v))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  if (!m) return null;
  const sec = (v: number | null | undefined) => (v == null ? "—" : t("{n} s", { n: Math.round(v) }));
  const num = (v: number | null | undefined) => (v == null ? "—" : String(Math.round(v)));
  const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);
  const stat = (label: string, value: string) => (
    <div className={panel}>
      <div className="text-xs text-soft">{label}</div>
      <div className="mt-0.5 font-serif text-xl font-semibold">{value}</div>
    </div>
  );
  const failed = m.statuses.error ?? 0;
  const interrupted = m.statuses.interrupted ?? 0;
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">{t("Response and cost, last 30 days")}</p>
      <div className="grid gap-3 sm:grid-cols-4">
        {stat(t("Median time to finish"), sec(m.duration_seconds.p50))}
        {stat(t("90th percentile time to finish"), sec(m.duration_seconds.p90))}
        {stat(t("Median time to first visible step"), sec(m.first_visible_seconds.p50))}
        {stat(t("Median model rounds per task"), num(m.model_rounds_per_task.p50))}
        {stat(t("Median input tokens per task"), num(m.input_tokens_per_task.p50))}
        {stat(t("Input share of all tokens"), pct(m.input_share_of_all_tokens))}
        {stat(t("Failed or interrupted"), `${pct(m.failed_or_interrupted_share)} (${failed + interrupted})`)}
        {stat(t("Low ratings (1–2) / all ratings"), `${m.ratings.low_1_or_2} / ${m.ratings.count}`)}
      </div>
      <p className="text-xs text-soft">{t("Timed on finished tasks only; definitions in biomni_ui/metrics.py.")}</p>
    </div>
  );
}

/** Where the program and the data are on this computer (shown under Data and privacy). */
export function LocalPathsCard() {
  const { t } = useI18n();
  const [c, setC] = useState<Connections | null>(null);
  useEffect(() => {
    let alive = true;
    getConnections()
      .then((v) => alive && setC(v))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);
  if (!c) return null;
  return (
    <Card title={t("Local paths")}>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        <dt className="text-soft">{t("Working folder")}</dt>
        <dd className="break-all font-mono text-xs">{c.workdir}</dd>
        <dt className="text-soft">{t("Data folder")}</dt>
        <dd className="break-all font-mono text-xs">{c.data_path}</dd>
      </dl>
    </Card>
  );
}

export function DataSection() {
  const { t } = useI18n();
  const [info, setInfo] = useState<DataInfo | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(async () => {
    try {
      setInfo(await getDataInfo());
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  }, []);
  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, [load]);

  return (
    <div className="space-y-4">
      <Card title={t("Data")} hint={t("All conversations, notes and published pages are kept only on this computer. Nothing is uploaded anywhere.")}>
        {info && (
          <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-xs text-soft">{t("Conversations")}</dt>
              <dd>{info.conversations}</dd>
            </div>
            <div>
              <dt className="text-xs text-soft">{t("Tasks")}</dt>
              <dd>{info.tasks}</dd>
            </div>
            <div>
              <dt className="text-xs text-soft">{t("Published pages")}</dt>
              <dd>{info.published}</dd>
            </div>
            <div>
              <dt className="text-xs text-soft">{t("Database size")}</dt>
              <dd>{formatSize(info.db_bytes)}</dd>
            </div>
            <div>
              <dt className="text-xs text-soft">{t("Drive files")}</dt>
              <dd>{formatSize(info.uploads_bytes)}</dd>
            </div>
            <div>
              <dt className="text-xs text-soft">{t("Published pages size")}</dt>
              <dd>{formatSize(info.published_bytes)}</dd>
            </div>
          </dl>
        )}
        <div>
          <button
            type="button"
            onClick={async () => {
              try {
                await downloadExport();
                setMsg({ ok: true, text: t("Exported all conversations (JSON).") });
              } catch (e) {
                setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
              }
            }}
            className={btnSecondary}
          >
            {t("Export all conversations (JSON)")}
          </button>
        </div>
        {msg && (
          <p role="status" className={msg.ok ? "text-sm text-accent" : alertError}>
            {msg.text}
          </p>
        )}
      </Card>

    </div>
  );
}

/** Deletes every conversation and task record once the word is typed. Drive files, published pages and settings are kept. */
export function ClearConversationsCard() {
  const { t } = useI18n();
  const [word, setWord] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const confirmWord = t("clear");
  return (
    <Card
      hint={t("Deletes all conversations and task records. This cannot be undone. Drive files, published pages and settings are not affected. Export first.")}
    >
      <div className="flex flex-wrap items-center gap-2">
        <input
          className={`${inputCls} max-w-[12rem]`}
          value={word}
          onChange={(e) => setWord(e.target.value)}
          placeholder={t("Type “{word}” to confirm", { word: confirmWord })}
          aria-label={t("Type “{word}” to confirm", { word: confirmWord })}
        />
        <button
          type="button"
          disabled={word !== confirmWord}
          onClick={async () => {
            try {
              const r = await clearAllData();
              setWord("");
              setMsg({ ok: true, text: t("Deleted {count} conversations.", { count: r.deleted }) });
            } catch (e) {
              setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
            }
          }}
          className={`${btnDanger} px-3 py-1.5 text-sm`}
        >
          {t("Clear all conversations")}
        </button>
      </div>
      {msg && (
        <p role="status" className={msg.ok ? "text-sm text-accent" : alertError}>
          {msg.text}
        </p>
      )}
    </Card>
  );
}
