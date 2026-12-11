"use client";

import { useCallback, useEffect, useState } from "react";
import {
  applyWorldModel,
  exportProjectPack,
  extractWorldModel,
  getWorldModel,
  importProjectPack,
  reproducibilityBundleUrl,
  rollbackWorldModel,
  saveWorldModel,
  type ResearchWorldModel,
  type WorldModelDelta,
  type WorldModelHypothesis,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const STATUS_STYLE: Record<WorldModelHypothesis["status"], string> = {
  untested: "bg-paper-2 text-soft",
  supported: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  weakened: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  refuted: "bg-rose-500/15 text-rose-700 dark:text-rose-300",
};

const STATUS_LABELS: Record<WorldModelHypothesis["status"], string> = {
  untested: "Untested",
  supported: "Supported",
  weakened: "Weakened",
  refuted: "Refuted",
};

export function WorldModelPanel({ projectId }: { projectId: string }) {
  const { t } = useI18n();
  const [model, setModel] = useState<ResearchWorldModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [objective, setObjective] = useState("");
  const [newHyp, setNewHyp] = useState("");
  const [newFinding, setNewFinding] = useState("");
  const [newSource, setNewSource] = useState("");
  const [newQuestion, setNewQuestion] = useState("");
  const [proposal, setProposal] = useState<WorldModelDelta | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const m = await getWorldModel(projectId);
      setModel(m);
      setObjective(m.objective || "");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const persist = async (next: ResearchWorldModel, note: string) => {
    setBusy(true);
    setNotice(null);
    try {
      const saved = await saveWorldModel(projectId, {
        objective: next.objective,
        hypotheses: next.hypotheses,
        findings: next.findings,
        assets: next.assets,
        open_questions: next.open_questions,
        note,
      });
      setModel(saved);
      setObjective(saved.objective || "");
      setNotice(t("Saved research model (v{v}).", { v: saved.version }));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleExtract = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const delta = await extractWorldModel(projectId, {});
      const count =
        (delta.hypotheses?.length ?? 0) +
        (delta.findings?.length ?? 0) +
        (delta.open_questions?.length ?? 0) +
        (delta.assets?.length ?? 0);
      if (count === 0) {
        setNotice(t("No structured findings or hypotheses found in recent tasks yet."));
      } else {
        setProposal(delta);
      }
    } catch (e) {
      setNotice(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const confirmProposal = async () => {
    if (!proposal) return;
    setBusy(true);
    setNotice(null);
    try {
      const merged = await applyWorldModel(projectId, { ...proposal, note: "extract_from_task" });
      setModel(merged);
      setObjective(merged.objective || "");
      setProposal(null);
      setNotice(t("Merged into research model (v{v}).", { v: merged.version }));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const restored = await rollbackWorldModel(projectId);
      setModel(restored);
      setObjective(restored.objective || "");
      setNotice(t("Rolled back to previous snapshot (v{v}).", { v: restored.version }));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleExportPack = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const pack = await exportProjectPack(projectId);
      const blob = new Blob([JSON.stringify(pack, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${projectId}.mpbpack.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice(t("Exported shareable project pack (.mpbpack)."));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleImportPackFile = async (file: File | null) => {
    if (!file) return;
    setBusy(true);
    setNotice(null);
    try {
      const parsed = JSON.parse(await file.text()) as Record<string, unknown>;
      const res = await importProjectPack(projectId, parsed);
      await load();
      setNotice(
        t("Imported project pack: {h} hypotheses, {f} findings, {s} new skills.", {
          h: res.hypotheses_count,
          f: res.findings_count,
          s: res.imported_skills.length,
        }),
      );
    } catch (e) {
      setNotice(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (loading || !model) {
    return <p className="py-6 text-center text-sm text-soft">{t("Loading research model…")}</p>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-card p-3.5">
        <div>
          <p className="text-sm font-medium">{t("Project Research World Model")}</p>
          <p className="text-xs text-soft">
            {t("Structured hypotheses, verified citations, counter-evidence, and open questions automatically injected into new tasks in this project.")}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-md bg-paper-2 px-2 py-0.5 font-mono text-xs text-soft">v{model.version}</span>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleExtract()}
            className="rounded-lg border border-line px-2.5 py-1 text-xs hover:bg-paper-2 disabled:opacity-50"
          >
            {t("Extract from latest task")}
          </button>
          {model.history.length > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleRollback()}
              className="rounded-lg border border-line px-2.5 py-1 text-xs text-soft hover:bg-paper-2 hover:text-ink disabled:opacity-50"
            >
              {t("Rollback")}
            </button>
          )}
          <a
            href={reproducibilityBundleUrl(projectId)}
            download
            className="rounded-lg border border-line px-2.5 py-1 text-xs text-soft hover:bg-paper-2 hover:text-ink"
          >
            {t("Reproducibility Bundle (.zip)")}
          </a>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleExportPack()}
            className="rounded-lg border border-line px-2.5 py-1 text-xs text-soft hover:bg-paper-2 hover:text-ink disabled:opacity-50"
          >
            {t("Export Pack (.mpbpack)")}
          </button>
          <label className="cursor-pointer rounded-lg border border-line px-2.5 py-1 text-xs text-soft hover:bg-paper-2 hover:text-ink">
            {t("Import Pack")}
            <input
              type="file"
              accept=".json,.mpbpack"
              className="hidden"
              onChange={(e) => {
                void handleImportPackFile(e.target.files?.[0] ?? null);
                e.target.value = "";
              }}
            />
          </label>
        </div>
      </div>

      {notice && <p className="rounded-lg bg-paper-2 px-3 py-2 text-xs text-ink">{notice}</p>}

      {proposal && (
        <div className="rounded-xl border border-accent/50 bg-card p-4 shadow-sm">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{t("Proposed updates from latest task")}</h3>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => void confirmProposal()}
                className="rounded-md bg-accent px-3 py-1 text-xs text-white dark:text-black disabled:opacity-50"
              >
                {t("Merge into Research Model")}
              </button>
              <button type="button" onClick={() => setProposal(null)} className="rounded-md px-2 py-1 text-xs text-soft hover:text-ink">
                {t("Dismiss")}
              </button>
            </div>
          </div>
          <div className="mt-2 space-y-1.5 text-xs text-soft">
            {(proposal.hypotheses?.length ?? 0) > 0 && (
              <p>{t("Hypotheses")}: {proposal.hypotheses?.map((h) => h.statement).join(" · ")}</p>
            )}
            {(proposal.findings?.length ?? 0) > 0 && (
              <p>{t("Findings")}: {proposal.findings?.map((f) => f.claim).join(" · ")}</p>
            )}
            {(proposal.open_questions?.length ?? 0) > 0 && (
              <p>{t("Open questions")}: {proposal.open_questions?.map((q) => q.question).join(" · ")}</p>
            )}
          </div>
        </div>
      )}

      {/* Objective */}
      <section className="rounded-xl border border-line bg-card p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">{t("Research objective")}</h3>
          {objective !== model.objective && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void persist({ ...model, objective }, "edit_objective")}
              className="rounded-md bg-accent px-2.5 py-1 text-xs text-white dark:text-black"
            >
              {t("Save")}
            </button>
          )}
        </div>
        <textarea
          rows={2}
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          placeholder={t("Define the core scientific goal and scope boundary of this project…")}
          className="mt-2 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm focus:border-accent focus:outline-none"
        />
      </section>

      {/* Hypotheses */}
      <section className="rounded-xl border border-line bg-card p-4">
        <h3 className="text-sm font-semibold">
          {t("Hypotheses")} <span className="ml-1 text-xs font-normal text-soft">({model.hypotheses.length})</span>
        </h3>
        <ul className="mt-3 space-y-2.5">
          {model.hypotheses.map((h) => (
            <li key={h.id} className="rounded-lg border border-line bg-paper p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <p className="min-w-0 flex-1 text-sm font-medium">{h.statement}</p>
                <div className="flex items-center gap-1.5">
                  <select
                    aria-label={t("Hypothesis status")}
                    value={h.status}
                    onChange={(e) => {
                      const status = e.target.value as WorldModelHypothesis["status"];
                      const next = {
                        ...model,
                        hypotheses: model.hypotheses.map((x) => (x.id === h.id ? { ...x, status } : x)),
                      };
                      void persist(next, "update_hypothesis_status");
                    }}
                    className={`rounded-md px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[h.status]}`}
                  >
                    {(Object.keys(STATUS_LABELS) as WorldModelHypothesis["status"][]).map((k) => (
                      <option key={k} value={k}>
                        {t(STATUS_LABELS[k])}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    aria-label={t("Remove")}
                    onClick={() =>
                      void persist(
                        { ...model, hypotheses: model.hypotheses.filter((x) => x.id !== h.id) },
                        "remove_hypothesis",
                      )
                    }
                    className="rounded px-1.5 py-0.5 text-xs text-soft hover:text-warn"
                  >
                    ✕
                  </button>
                </div>
              </div>
              {(h.supporting_evidence.length > 0 || h.counter_evidence.length > 0 || h.next_test) && (
                <div className="mt-2 space-y-1 text-xs text-soft">
                  {h.supporting_evidence.length > 0 && (
                    <p>
                      <span className="font-medium text-emerald-700 dark:text-emerald-400">{t("Supporting")}:</span>{" "}
                      {h.supporting_evidence.join(", ")}
                    </p>
                  )}
                  {h.counter_evidence.length > 0 && (
                    <p>
                      <span className="font-medium text-rose-700 dark:text-rose-400">{t("Counter-evidence")}:</span>{" "}
                      {h.counter_evidence.join(", ")}
                    </p>
                  )}
                  {h.next_test && (
                    <p>
                      <span className="font-medium text-ink">{t("Next falsification test")}:</span> {h.next_test}
                    </p>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
        <form
          className="mt-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!newHyp.trim()) return;
            const next: ResearchWorldModel = {
              ...model,
              hypotheses: [
                ...model.hypotheses,
                {
                  id: "",
                  statement: newHyp.trim(),
                  status: "untested",
                  confidence: "medium",
                  supporting_evidence: [],
                  counter_evidence: [],
                  next_test: "",
                },
              ],
            };
            setNewHyp("");
            void persist(next, "add_hypothesis");
          }}
        >
          <input
            value={newHyp}
            onChange={(e) => setNewHyp(e.target.value)}
            placeholder={t("Add a testable hypothesis…")}
            className="min-w-0 flex-1 rounded-lg border border-line bg-paper px-3 py-1.5 text-sm focus:border-accent focus:outline-none"
          />
          <button type="submit" disabled={busy || !newHyp.trim()} className="rounded-lg border border-line px-3 py-1.5 text-xs hover:bg-paper-2 disabled:opacity-50">
            + {t("Add")}
          </button>
        </form>
      </section>

      {/* Findings */}
      <section className="rounded-xl border border-line bg-card p-4">
        <h3 className="text-sm font-semibold">
          {t("Findings")} <span className="ml-1 text-xs font-normal text-soft">({model.findings.length})</span>
        </h3>
        <ul className="mt-3 space-y-2">
          {model.findings.map((f) => (
            <li key={f.id} className="flex items-start justify-between gap-2 rounded-lg border border-line bg-paper p-2.5 text-sm">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
                      f.verified ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                    }`}
                  >
                    {f.verified ? t("Verified") : t("Unverified (no citation)")}
                  </span>
                  {f.sources.map((s) => (
                    <span key={s} className="rounded bg-paper-2 px-1.5 py-0.5 font-mono text-[11px] text-soft">
                      {s}
                    </span>
                  ))}
                </div>
                <p className="mt-1 text-sm">{f.claim}</p>
              </div>
              <button
                type="button"
                aria-label={t("Remove")}
                onClick={() =>
                  void persist({ ...model, findings: model.findings.filter((x) => x.id !== f.id) }, "remove_finding")
                }
                className="rounded px-1.5 py-0.5 text-xs text-soft hover:text-warn"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
        <form
          className="mt-3 flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!newFinding.trim()) return;
            const sources = newSource
              .split(/[,;]+/)
              .map((s) => s.trim())
              .filter(Boolean);
            const next: ResearchWorldModel = {
              ...model,
              findings: [
                ...model.findings,
                { id: "", claim: newFinding.trim(), sources, task_id: "", verified: sources.length > 0 },
              ],
            };
            setNewFinding("");
            setNewSource("");
            void persist(next, "add_finding");
          }}
        >
          <input
            value={newFinding}
            onChange={(e) => setNewFinding(e.target.value)}
            placeholder={t("Record a key finding…")}
            className="min-w-0 flex-1 rounded-lg border border-line bg-paper px-3 py-1.5 text-sm focus:border-accent focus:outline-none"
          />
          <input
            value={newSource}
            onChange={(e) => setNewSource(e.target.value)}
            placeholder={t("Source (PMID / DOI / NCT)")}
            className="w-48 rounded-lg border border-line bg-paper px-3 py-1.5 text-sm focus:border-accent focus:outline-none"
          />
          <button type="submit" disabled={busy || !newFinding.trim()} className="rounded-lg border border-line px-3 py-1.5 text-xs hover:bg-paper-2 disabled:opacity-50">
            + {t("Add")}
          </button>
        </form>
      </section>

      {/* Open questions */}
      <section className="rounded-xl border border-line bg-card p-4">
        <h3 className="text-sm font-semibold">
          {t("Open questions")} <span className="ml-1 text-xs font-normal text-soft">({model.open_questions.length})</span>
        </h3>
        <ul className="mt-3 space-y-2">
          {model.open_questions.map((q) => (
            <li key={q.id} className="flex items-center justify-between gap-2 rounded-lg border border-line bg-paper px-3 py-2 text-sm">
              <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={q.status === "resolved"}
                  onChange={() =>
                    void persist(
                      {
                        ...model,
                        open_questions: model.open_questions.map((x) =>
                          x.id === q.id ? { ...x, status: x.status === "resolved" ? "open" : "resolved" } : x,
                        ),
                      },
                      "toggle_question",
                    )
                  }
                />
                <span className={q.status === "resolved" ? "line-through text-soft" : ""}>{q.question}</span>
              </label>
              <button
                type="button"
                aria-label={t("Remove")}
                onClick={() =>
                  void persist(
                    { ...model, open_questions: model.open_questions.filter((x) => x.id !== q.id) },
                    "remove_question",
                  )
                }
                className="rounded px-1.5 py-0.5 text-xs text-soft hover:text-warn"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
        <form
          className="mt-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!newQuestion.trim()) return;
            const next: ResearchWorldModel = {
              ...model,
              open_questions: [
                ...model.open_questions,
                { id: "", question: newQuestion.trim(), priority: "medium", status: "open" },
              ],
            };
            setNewQuestion("");
            void persist(next, "add_question");
          }}
        >
          <input
            value={newQuestion}
            onChange={(e) => setNewQuestion(e.target.value)}
            placeholder={t("Add an open question or next experiment…")}
            className="min-w-0 flex-1 rounded-lg border border-line bg-paper px-3 py-1.5 text-sm focus:border-accent focus:outline-none"
          />
          <button type="submit" disabled={busy || !newQuestion.trim()} className="rounded-lg border border-line px-3 py-1.5 text-xs hover:bg-paper-2 disabled:opacity-50">
            + {t("Add")}
          </button>
        </form>
      </section>
    </div>
  );
}
