"use client";

import { useEffect, useState } from "react";
import { getCodeReviewLog, type ReviewEntry } from "@/lib/api";
import { Card, alertError, chipBox, chipWarn } from "@/components/settings/ui";
import { counts, filtered, firstFinding, outcomeOf, verdictNote, type Outcome } from "@/lib/review-log";
import { useI18n } from "@/lib/i18n";

/** The decisions made about Python and R code before it ran: let through, refused, or declined. Read-only; newest first. */
export function ReviewLogCard() {
  const { t } = useI18n();
  const [data, setData] = useState<{ entries: ReviewEntry[]; total: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [show, setShow] = useState<Outcome | "all">("all");

  useEffect(() => {
    getCodeReviewLog(200)
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const outcomeText: Record<Outcome, string> = { allowed: t("Let through"), refused: t("Refused"), declined: t("Declined by you") };
  const filters: { id: Outcome | "all"; label: string }[] = [
    { id: "all", label: t("All") },
    { id: "allowed", label: outcomeText.allowed },
    { id: "refused", label: outcomeText.refused },
    { id: "declined", label: outcomeText.declined },
  ];
  const noteText = (note: string) => (note === "full tier" ? t("full tier") : note === "network allowlist" ? t("network allowlist") : note);

  const entries = data?.entries ?? [];
  const n = counts(entries);
  const rows = filtered(entries, show);

  return (
    <Card
      hint={t("Before Python or R code runs, the app reads it for steps that delete, overwrite outside the task folder, upload, run commands or change the system. This lists what was decided.")}
    >
      {error && <div className={alertError}>{error}</div>}
      {!data && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {data && data.total === 0 && <p className="text-sm text-soft">{t("Nothing has needed a decision yet. Code with no risky step runs without being listed here.")}</p>}
      {data && data.total > 0 && (
        <>
          <div role="group" aria-label={t("Show")} className="flex flex-wrap gap-2">
            {filters.map((f) => (
              <button
                key={f.id}
                type="button"
                aria-pressed={show === f.id}
                onClick={() => setShow(f.id)}
                className={`rounded-md border px-2.5 py-1 text-xs ${show === f.id ? "border-accent text-accent" : "border-line text-soft hover:border-accent"}`}
              >
                {f.label}
                {f.id !== "all" && ` · ${n[f.id]}`}
              </button>
            ))}
          </div>
          {data.total > entries.length && <p className="text-xs text-soft">{t("The newest {n} of {total} decisions are shown.", { n: entries.length, total: data.total })}</p>}
          {rows.length === 0 ? (
            <p className="text-sm text-soft">{t("No decisions of this kind.")}</p>
          ) : (
            <ul className="space-y-2">
              {rows.map((e, i) => {
                const outcome = outcomeOf(e.verdict);
                const note = verdictNote(e.verdict);
                const line = firstFinding(e);
                return (
                  <li key={`${e.ts}-${i}`} className="rounded-md border border-line px-3 py-2">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className={outcome === "allowed" ? chipBox : chipWarn}>{outcomeText[outcome]}</span>
                      {note && <span className="text-soft">{noteText(note)}</span>}
                      <span className="text-soft">{new Date(e.ts * 1000).toLocaleString()}</span>
                    </div>
                    {line && <p className="mt-1 text-sm">{line}</p>}
                    {e.findings.length > 1 && <p className="text-xs text-soft">{t("and {n} more steps", { n: e.findings.length - 1 })}</p>}
                    {e.code && (
                      <details className="mt-1">
                        <summary className="cursor-pointer text-xs text-soft">{t("Show the start of the code")}</summary>
                        <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap rounded-md bg-paper-2 p-2 text-xs">{e.code}</pre>
                      </details>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </Card>
  );
}
