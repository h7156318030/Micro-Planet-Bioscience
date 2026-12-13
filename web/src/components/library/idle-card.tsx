"use client";

import { useEffect, useState } from "react";
import { getIdle, listProjects, runIdleNow, saveIdle, unwatchProject, watchProject, type IdleState, type Project } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, inputCls } from "@/components/settings/ui";

/**
 * Idle work: between sessions the app looks for new papers in the projects the user watches (weekly, no model), and reviews tasks rated 1
 * or 2 out of 5 (one model call each, within a daily budget). What it finds is written to the inbox above.
 */
export function IdleCard() {
  const { t } = useI18n();
  const [st, setSt] = useState<IdleState | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [budget, setBudget] = useState("20");
  const [project, setProject] = useState("");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const fail = (e: unknown) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });

  useEffect(() => {
    getIdle()
      .then((s) => {
        setSt(s);
        setBudget(String(s.daily_budget));
      })
      .catch(fail);
    listProjects()
      .then((ps) => setProjects(ps.filter((p) => p.id !== "quick")))
      .catch(() => {});
  }, []);

  const apply = (fn: () => Promise<IdleState>, ok?: string) => {
    setBusy(true);
    setMsg(null);
    fn()
      .then((s) => {
        setSt(s);
        setBudget(String(s.daily_budget));
        if (ok) setMsg({ ok: true, text: ok });
      })
      .catch(fail)
      .finally(() => setBusy(false));
  };

  const nameOf = (id: string) => projects.find((p) => p.id === id)?.name ?? id;

  return (
    <Card
      title={t("Idle work")}
      hint={t("While the app is open, it looks now and then for new papers in the projects you watch (once a week, no model needed), and reviews tasks you rated 1 or 2 out of 5 (one model call each, within the daily budget). What it finds appears in the inbox above.")}
    >
      <div className="space-y-4 text-sm">
        {msg && <p className={msg.ok ? "text-accent" : "text-warn"}>{msg.text}</p>}
        {!st ? (
          <p className="text-soft">{t("Loading…")}</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-soft">{t("Switched on and off with the proactive agent's master switch (Settings → Proactive agent).")}</p>
              <label className="flex items-center gap-2 text-xs text-soft">
                {t("Model reviews per day")}
                <input
                  type="number"
                  min={0}
                  max={500}
                  className={`${inputCls} w-20`}
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                  onBlur={() => {
                    const n = Math.max(0, Math.min(500, Math.round(Number(budget) || 0)));
                    if (n !== st.daily_budget) apply(() => saveIdle({ daily_budget: n }), t("Saved."));
                  }}
                  aria-label={t("Model reviews per day")}
                />
              </label>
            </div>
            <p className="text-xs text-soft">
              {t("Used today: {spent} of {budget}.", { spent: st.spent_today, budget: st.daily_budget })}
            </p>

            <div className="space-y-2">
              <div className="font-medium">{t("Watch a project for new papers")}</div>
              <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
                <select className={inputCls} value={project} onChange={(e) => setProject(e.target.value)} aria-label={t("Project")}>
                  <option value="">{t("Choose a project")}</option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <input
                  className={inputCls}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t("Search words (optional): blank uses the words of its saved papers")}
                  aria-label={t("Search words")}
                />
                <button
                  type="button"
                  disabled={busy || !project}
                  onClick={() => {
                    apply(() => watchProject(project, query), t("Watching “{name}”.", { name: nameOf(project) }));
                    setQuery("");
                  }}
                  className="rounded-md border border-line px-3 py-1.5 hover:border-accent disabled:opacity-40"
                >
                  {t("Watch")}
                </button>
              </div>
              {st.watches.length === 0 ? (
                <p className="text-soft">{t("No project is watched yet.")}</p>
              ) : (
                <ul className="space-y-1">
                  {st.watches.map((w) => (
                    <li key={w.project_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-2">
                      <span className="min-w-0">
                        <span className="font-medium">{nameOf(w.project_id)}</span>{" "}
                        <span className="text-xs text-soft">
                          {w.query || t("words from its saved papers")} ·{" "}
                          {w.last_run ? t("last checked {when}", { when: new Date(w.last_run * 1000).toLocaleDateString() }) : t("not checked yet")}
                        </span>
                      </span>
                      <button type="button" disabled={busy} onClick={() => apply(() => unwatchProject(w.project_id), t("Stopped watching."))} className="text-xs text-soft hover:text-warn disabled:opacity-40">
                        {t("Stop")}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={busy || !st.enabled}
                onClick={() => {
                  setBusy(true);
                  setMsg(null);
                  runIdleNow()
                    .then(() => getIdle())
                    .then((s) => {
                      setSt(s);
                      setMsg({ ok: true, text: t("Checked. Anything found is in the inbox.") });
                    })
                    .catch(fail)
                    .finally(() => setBusy(false));
                }}
                className="rounded-md border border-line px-3 py-1.5 hover:border-accent disabled:opacity-40"
              >
                {t("Check now")}
              </button>
            </div>

            {st.last_runs.length > 0 && (
              <ul className="space-y-0.5 text-xs text-soft">
                {st.last_runs.slice(0, 6).map((r, i) => (
                  <li key={i}>
                    {new Date(r.started * 1000).toLocaleString()} · {r.kind === "digest" ? t("literature") : t("review")} · {r.kind === "digest" ? nameOf(r.subject) : r.subject} · {r.result}
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </Card>
  );
}
