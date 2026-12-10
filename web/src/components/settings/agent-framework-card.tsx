"use client";

import { useEffect, useState } from "react";
import { chooseAgentFramework, getAgentFrameworks, type AgentFramework } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const TIER_TEXT: Record<string, string> = {
  manual: "Manual: it may look things up and read, and change nothing.",
  auto: "Auto: it may read and write in the task's folder and run commands, except deleting.",
  full: "Full: no permission checks, the framework's own judgement.",
};

/** The engine that runs a task: the built-in Self-Bioscience Agent, or a mature coding-agent runtime installed on this computer. Nothing is installed from here:
 *  a framework that is not installed shows how to install it, and "Check again" finds it afterwards. */
export function AgentFrameworkCard() {
  const { t } = useI18n();
  const [rows, setRows] = useState<AgentFramework[] | null>(null);
  const [tier, setTier] = useState("manual");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = (refresh = false) => {
    setBusy(true);
    getAgentFrameworks(refresh)
      .then((r) => {
        setRows(r.frameworks);
        setTier(r.tier);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };
  useEffect(() => load(), []);

  const choose = (id: string) =>
    chooseAgentFramework(id)
      .then((r) => setRows(r.frameworks))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  const installed = (rows ?? []).filter((r) => r.installed);
  const missing = (rows ?? []).filter((r) => !r.installed);

  const card = (r: AgentFramework) => (
    <li key={r.id} className={`rounded-xl border p-4 ${r.selected ? "border-accent bg-accent-soft/40" : "border-line bg-card"}`}>
      <label className="flex cursor-pointer items-start gap-3">
        <input type="radio" name="agent-framework" className="mt-1.5" checked={r.selected} disabled={!r.installed} onChange={() => choose(r.id)} aria-label={r.name} />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{r.name}</span>
            {r.version && <span className="text-xs text-soft">{r.version}</span>}
            <span className="rounded bg-codebg px-1.5 py-px text-[11px] text-soft">{r.installed ? t("Installed") : t("Not installed")}</span>
            {r.selected && <span className="rounded bg-accent px-1.5 py-px text-[11px] text-white">{t("In use")}</span>}
            {!r.builtin && !r.verified && <span className="rounded bg-codebg px-1.5 py-px text-[11px] text-warn">{t("Not tested here")}</span>}
          </span>
          <span className="mt-1 block text-sm text-ink-2">{t(r.description)}</span>
          {r.stats && r.stats.runs > 0 && (
            <span className="mt-1 block text-xs text-soft">
              {t("{n} runs · {rate}% finished · {s}s on average", {
                n: r.stats.runs,
                rate: Math.round(((r.stats.runs - r.stats.failed) / r.stats.runs) * 100),
                s: Math.round(r.stats.avg_seconds ?? 0),
              })}
            </span>
          )}
          {r.path && <code className="mt-1.5 inline-block max-w-full truncate rounded bg-codebg px-1.5 py-0.5 text-xs">{r.path}</code>}
          {!r.installed && r.install && (
            <span className="mt-2 block text-xs text-soft">
              {t("Install it yourself, then check again:")} <code className="rounded bg-codebg px-1.5 py-0.5">{r.install}</code>
              {r.home && (
                <>
                  {" · "}
                  <a href={r.home} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                    {t("Documentation")}
                  </a>
                </>
              )}
            </span>
          )}
        </span>
      </label>
    </li>
  );

  return (
    <Card
      title={t("Agent framework")}
      hint={t(
        "Choose the engine that runs your tasks. The Self-Bioscience Agent is this app's own: it has your libraries, skills, connectors, plan files and the record of what works. If it is not good enough for a task, a mature coding-agent runtime installed on this computer can run the task instead. It works in the task's folder with its own tools; it does not have this app's libraries or connectors. If it cannot run, the Self-Bioscience Agent runs the task and says so. Switching applies to new tasks.",
      )}
    >
      {error && <div className={alertError}>{error}</div>}
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-soft">{t(TIER_TEXT[tier] ?? TIER_TEXT.manual)} {t("(set in Permissions; it also limits an external framework)")}</p>
        <button type="button" onClick={() => load(true)} disabled={busy} className="rounded-lg border border-line px-3 py-1 text-sm hover:border-accent disabled:opacity-50">
          {t("Check again")}
        </button>
      </div>
      {!rows && !error && <p className="text-sm text-soft">{t("Loading…")}</p>}
      {rows && (
        <>
          <h3 className="text-sm font-medium text-soft">{t("Installed")} / {installed.length}</h3>
          <ul className="space-y-2">{installed.map(card)}</ul>
          {missing.length > 0 && (
            <>
              <h3 className="pt-2 text-sm font-medium text-soft">{t("Available to install")} / {missing.length}</h3>
              <ul className="space-y-2">{missing.map(card)}</ul>
            </>
          )}
        </>
      )}
    </Card>
  );
}
