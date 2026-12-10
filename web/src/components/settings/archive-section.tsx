"use client";

import { useEffect, useMemo, useState } from "react";
import { listConversations, setArchived, type ConversationSummary } from "@/lib/api";
import { Card, alertError, btnSmall, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";
import { HistoryKeepCard } from "@/components/settings/prefs-sections";

/** Archived sessions. Nothing is deleted here: a session can be restored at any time (AIPOCH keeps a separate archive page too). */
export function ArchiveSection() {
  const { t } = useI18n();
  const [rows, setRows] = useState<ConversationSummary[] | null>(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = () =>
    listConversations()
      .then((all) => setRows(all.filter((c) => Boolean(c.archived))))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  useEffect(() => {
    load();
  }, []);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (rows ?? []).filter((c) => !q || c.title.toLowerCase().includes(q));
  }, [rows, query]);

  const restore = async (id: string) => {
    setBusy(id);
    setError(null);
    try {
      await setArchived(id, false);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-6">
      <HistoryKeepCard />
      <input className={inputCls} placeholder={t("Search archived sessions by title")} value={query} onChange={(e) => setQuery(e.target.value)} />
      {error && <div className={alertError}>{error}</div>}
      <Card title={t("Sessions")} hint={t("Restore a session to bring it back to the list.")}>
        {rows === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
        {rows && shown.length === 0 && <p className="text-sm text-ink-2">{t("No archived sessions.")}</p>}
        {shown.length > 0 && (
          <ul className="divide-y divide-line">
            {shown.map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <div className="truncate text-sm">{c.title}</div>
                  <div className="text-xs text-ink-2">{new Date(c.updated * 1000).toLocaleString()}</div>
                </div>
                <button type="button" disabled={busy === c.id} onClick={() => restore(c.id)} className={btnSmall}>
                  {busy === c.id ? t("Restoring…") : t("Restore")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
