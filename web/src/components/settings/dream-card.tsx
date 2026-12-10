"use client";

import { useCallback, useEffect, useState } from "react";
import { getDreamRuns, getDreamVersions, restoreDreamVersion, runDream, type DreamRun, type DreamVersions } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, btnPrimary } from "@/components/settings/ui";

const KIND_LABEL: Record<string, string> = {
  added: "added",
  rewritten: "rewritten",
  approved: "approved",
  archived: "retired or merged",
  proposed: "back to waiting",
};

/**
 * The consolidation pass ("dream") as the user sees it: what the last pass changed, when the next one is due, the saved versions, and
 * a way to go back. The pass runs between sessions by itself (at least a day after the last one, and after five finished tasks), or on
 * demand. Nothing is deleted, and the user's own notes are never changed.
 */
export function DreamCard() {
  const { t } = useI18n();
  const [runs, setRuns] = useState<DreamRun[] | null>(null);
  const [versions, setVersions] = useState<DreamVersions | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([getDreamRuns(5), getDreamVersions()])
      .then(([r, v]) => {
        setRuns(r.runs);
        setVersions(v);
      })
      .catch((e) => setMsg(e instanceof Error ? e.message : String(e)));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const runNow = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const s = await runDream();
      setMsg(s.skipped ? t("A consolidation pass is already running.") : t("Done. The changes below are recorded."));
      load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const restore = async (id: string, label: string) => {
    if (!window.confirm(t("Go back to the memory saved {when}? The memory as it is now is kept as a version, so this can be undone.", { when: label }))) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await restoreDreamVersion(id);
      setMsg(t("Restored. {n} notes brought back, {a} retired.", { n: r.restored, a: r.archived }));
      load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const last = runs?.[0];
  const changes = (last?.summary.changes as { kind: string; text?: string; from?: string; to?: string }[] | undefined) ?? [];
  return (
    <Card
      title={t("Tidy memory")}
      hint={t("Between sessions the app reviews what it has learned, reading the recent sessions as the ground truth: it merges copies, corrects wording, retires what the sessions contradict, and notes habits that repeat. Each pass is saved as a version, so it can be undone. Your own notes are never changed.")}
    >
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={runNow} disabled={busy} className={btnPrimary}>
            {busy ? t("Running…") : t("Run now")}
          </button>
          {versions && (
            <span className="text-soft">
              {versions.trigger.due ? t("A pass is due: a day has passed and five or more tasks have finished.") : t("The next pass runs when a day has passed and five tasks have finished.")}
            </span>
          )}
        </div>
        {msg && <p className="text-soft">{msg}</p>}
        {runs === null && <p className="text-soft">{t("Loading…")}</p>}
        {runs && runs.length === 0 && <p className="text-soft">{t("No consolidation pass has run yet.")}</p>}
        {last && (
          <div>
            <div className="mb-1 text-soft">
              {t("Last run")}: {new Date(last.finished * 1000).toLocaleString()} · {t("sessions read")}: {String(last.summary.model_pass?.sessions ?? 0)}
            </div>
            {changes.length === 0 && <p className="text-soft">{t("No change to the notes in this pass.")}</p>}
            <ul className="list-disc space-y-1 pl-5">
              {changes.slice(0, 30).map((c, i) => (
                <li key={i}>
                  <span className="text-soft">{t(KIND_LABEL[c.kind] ?? c.kind)}: </span>
                  {c.kind === "rewritten" ? `${c.from ?? ""} → ${c.to ?? ""}` : c.text}
                </li>
              ))}
            </ul>
            {last.summary.version_before && (
              <button
                type="button"
                disabled={busy}
                onClick={() => restore(last.summary.version_before as string, new Date(last.started * 1000).toLocaleString())}
                className="mt-3 rounded-md border border-line px-3 py-1.5 hover:border-accent disabled:opacity-40"
              >
                {t("Undo this pass")}
              </button>
            )}
          </div>
        )}
        {versions && versions.versions.length > 0 && (
          <details>
            <summary className="cursor-pointer text-ink">{t("Saved versions ({n})", { n: versions.versions.length })}</summary>
            <ul className="mt-2 space-y-1">
              {versions.versions.map((v) => (
                <li key={v.id} className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-soft">
                    {new Date(v.created * 1000).toLocaleString()} · {v.reason}
                  </span>
                  <button type="button" disabled={busy} onClick={() => restore(v.id, new Date(v.created * 1000).toLocaleString())} className="rounded-md px-2 py-0.5 text-soft hover:text-ink disabled:opacity-40">
                    {t("Go back here")}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </Card>
  );
}
