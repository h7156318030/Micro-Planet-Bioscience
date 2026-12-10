"use client";

import { useEffect, useState } from "react";
import { apiBase, getAssistant, type AssistantThread } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card } from "@/components/settings/ui";

// The proactive chats kept for audit: each one can be exported as a zip (the messages, every step in order, the tasks it started) and
// replayed as a timeline in the browser. Nothing runs from either.

export function ChatAudit() {
  const { t } = useI18n();
  const [threads, setThreads] = useState<AssistantThread[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    getAssistant("quick")
      .then((v) => setThreads(v.threads))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  return (
    <Card title={t("Chats and their audit")} hint={t("Every step of a chat is kept: what was asked, how it was answered, each card and the yes or no on it. Export a chat as a zip, or replay it in the browser.")}>
      {error && <p className="text-sm text-warn">{error}</p>}
      {threads && threads.length === 0 && <p className="text-sm text-soft">{t("No chat yet.")}</p>}
      {threads && threads.length > 0 && (
        <ul className="divide-y divide-line text-sm">
          {threads.slice(0, 30).map((th) => (
            <li key={th.id} className="flex flex-wrap items-center gap-3 py-2">
              <span className="min-w-0 flex-1 truncate">{th.title || t("Chat")}</span>
              <a href={`${apiBase()}/api/assistant/thread/${th.id}/replay?project_id=quick`} target="_blank" rel="noreferrer" className="text-xs text-accent underline">
                {t("Replay")}
              </a>
              <a href={`${apiBase()}/api/assistant/thread/${th.id}/audit?project_id=quick`} className="text-xs text-accent underline">
                {t("Export")}
              </a>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
