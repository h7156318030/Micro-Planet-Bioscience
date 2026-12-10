"use client";

import { useEffect, useState } from "react";
import { getHealth, type Health } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";
import { ComputePanel } from "@/components/library/compute-panel";

/** What the program is doing right now: the agent, the model, and the versions. Read-only (U2-5). */
export function RuntimeSection() {
  const { t } = useI18n();
  const [h, setH] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () =>
    getHealth()
      .then((r) => {
        setH(r);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  useEffect(() => {
    load();
    const timer = setInterval(load, 15000);
    return () => clearInterval(timer);
  }, []);

  const rows: [string, string][] = h
    ? [
        [t("Agent"), h.agent_error ? `${t("Failed to start")}: ${h.agent_error}` : h.agent_ready ? t("Ready") : t("Starting…")],
        [t("Busy"), h.busy ? t("Yes, a task is running") : t("No")],
        [t("Model"), String(h.model ?? "—")],
        [t("Model source"), String(h.source ?? "—")],
        [t("Tool retrieval"), h.tool_retriever ? t("On") : t("Off")],
        [t("Commercial mode"), h.commercial_mode ? t("On") : t("Off (all datasets)")],
        [t("Program version"), String(h.version ?? "—")],
        [t("Data format"), `${h.data_schema ?? "—"}`],
        [t("Database version"), `${h.schema ?? "—"}`],
      ]
    : [];

  return (
    <Card title={t("Runtime")} hint={t("What the program is doing right now. Refreshes every 15 seconds.")}>
      {error && <div className={alertError}>{error}</div>}
      {!h && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {h && (
        <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-ink-2">{k}</dt>
              <dd className="break-words">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      {/* Compute moved here from the side panel (redesign): where the code runs, and what runs in the background. */}
      <div className="mt-5 border-t border-line pt-4">
        <div className="mb-2 text-sm font-medium">{t("Where code runs")}</div>
        <ComputePanel events={[]} turns={[]} running={false} />
      </div>
    </Card>
  );
}
