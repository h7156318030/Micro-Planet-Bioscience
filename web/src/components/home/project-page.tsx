"use client";

import { useI18n } from "@/lib/i18n";
import { relativeTime } from "@/lib/time";

type Session = { id: string; title: string; updated: number };

/** One project's page: its sessions. Opening a session shows the conversation; the composer below starts a new one in this project. */
export function ProjectPage({
  name,
  count,
  sessions,
  onBack,
  onOpenSession,
}: {
  name: string;
  count: number;
  sessions: Session[];
  onBack: () => void;
  onOpenSession: (id: string) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 text-left">
      <button type="button" onClick={onBack} className="flex items-center gap-1.5 text-sm text-soft hover:text-ink">
        <span aria-hidden="true">←</span>
        {t("Projects")}
      </button>
      <section>
        <h2 className="font-serif text-3xl font-semibold tracking-tight">{name}</h2>
        <p className="mt-1 text-sm text-soft">{t("{n} sessions", { n: count })}</p>
      </section>
      {sessions.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line p-6 text-center text-sm text-soft">
          {t("No sessions in this project yet. Ask a question below to start one.")}
        </p>
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line bg-card">
          {sessions.map((c) => (
            <li key={c.id}>
              <button type="button" onClick={() => onOpenSession(c.id)} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-paper-2">
                <span className="line-clamp-1 text-sm">{c.title}</span>
                <span className="shrink-0 text-xs text-soft">{relativeTime(c.updated)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
