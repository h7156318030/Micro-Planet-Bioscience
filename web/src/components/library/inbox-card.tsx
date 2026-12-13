"use client";

import { useCallback, useEffect, useState } from "react";
import { getInbox, markAllInboxSeen, markInboxSeen, savePapersBatch, sendInboxFeedback, type InboxItem } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

import { cardBox } from "@/components/settings/ui";
const KIND_LABEL: Record<string, string> = {
  brief: "Morning brief",
  prep: "Prepared",
  watch: "Watch",
  memory: "Memory",
  skill: "Skill",
  failed: "Failed task",
  self_review: "Self-review",
  digest: "Literature",
  review: "Review",
  progress: "Progress",
};
/** What the user does with a card (T23): accept it (useful), keep it for later (only marked seen), or stop it from coming back
 *  (recorded as not useful; a kind judged not useful three times is stopped by the existing rule). */
const ACTIONS: { id: "accept" | "later" | "never"; label: string; verdict: "useful" | "not_useful" | null; said: string }[] = [
  { id: "accept", label: "Accept", verdict: "useful", said: "Accepted." },
  { id: "later", label: "Later", verdict: null, said: "Kept for later." },
  { id: "never", label: "Don't show this again", verdict: "not_useful", said: "Noted. Cards like this will come less often." },
];

/**
 * What the agent noticed between sessions: a watched question whose answer changed, a memory pass that changed something, a task that
 * failed, and the weekly self-review. The app does these checks by itself; nothing here changes a setting or sends anything.
 */
export function InboxCard() {
  const { t } = useI18n();
  const [items, setItems] = useState<InboxItem[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [judged, setJudged] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<Record<string, string>>({});

  const load = useCallback(() => {
    getInbox(40).then((r) => setItems(r.items)).catch(() => setItems([]));
  }, []);

  /** The papers of a literature card go into the library, only when the user presses the button. */
  const saveToLibrary = (it: InboxItem) => {
    const ids = it.link?.papers ?? "";
    savePapersBatch(ids)
      .then((r) => setSaved((s) => ({ ...s, [it.id]: r.added > 0 ? t("{n} added to the library.", { n: r.added }) : t("Already in the library.") })))
      .catch((e) => setSaved((s) => ({ ...s, [it.id]: e instanceof Error ? e.message : String(e) })));
  };

  useEffect(() => {
    load();
    const timer = setInterval(load, 60000);
    return () => clearInterval(timer);
  }, [load]);

  const unseen = items?.filter((i) => !i.seen).length ?? 0;
  return (
    <section className={`mb-6 ${cardBox}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-serif text-base font-semibold">
          {t("Inbox")}
          {unseen > 0 && <span className="ml-2 rounded-full bg-accent px-2 py-px text-xs text-white dark:text-black">{unseen}</span>}
        </h2>
        {unseen > 0 && (
          <button
            type="button"
            onClick={() => markAllInboxSeen().then((r) => setItems(r.items))}
            className="rounded-md px-2 py-1 text-sm text-soft hover:text-ink"
          >
            {t("Mark all as seen")}
          </button>
        )}
      </div>
      <p className="mt-1 text-sm text-soft">
        {t("What the agent noticed while you were away: a watched result that changed, a memory pass, a failed task, the weekly self-review. It only reads and reports; it changes nothing on its own.")}
      </p>
      {items === null && <p className="mt-3 text-sm text-soft">{t("Loading…")}</p>}
      {items && items.length === 0 && <p className="mt-3 text-sm text-soft">{t("Nothing new.")}</p>}
      <ul className="mt-3 divide-y divide-line text-sm">
        {items?.slice(0, 20).map((it) => (
          <li key={it.id} className={`py-2 ${it.seen ? "text-soft" : ""}`}>
            <button
              type="button"
              className="flex w-full flex-wrap items-baseline gap-2 text-left"
              onClick={() => {
                setOpen(open === it.id ? null : it.id);
                if (!it.seen) markInboxSeen(it.id).then((r) => setItems(r.items));
              }}
            >
              <span className="rounded border border-line px-1.5 text-xs text-soft">{t(KIND_LABEL[it.kind] ?? it.kind)}</span>
              <span className={it.seen ? "" : "font-medium"}>{it.title}</span>
              <span className="ml-auto text-xs text-soft">{new Date(it.created * 1000).toLocaleString()}</span>
            </button>
            {open === it.id && it.body && <p className="mt-2 whitespace-pre-wrap text-sm text-soft">{it.body}</p>}
            {open === it.id && it.link?.papers && (
              <div className="mt-2 text-xs">
                {saved[it.id] ? (
                  <span className="text-soft">{saved[it.id]}</span>
                ) : (
                  <button type="button" onClick={() => saveToLibrary(it)} className="rounded-md border border-line px-2.5 py-0.5 hover:border-accent">
                    {t("Save these to the library")}
                  </button>
                )}
              </div>
            )}
            {open === it.id && (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                {judged[it.id] ? (
                  <span className="text-soft">{t(ACTIONS.find((a) => a.id === judged[it.id])?.said ?? "Thanks.")}</span>
                ) : (
                  <>
                    {ACTIONS.map((a) => (
                      <button
                        key={a.id}
                        type="button"
                        className="rounded-md border border-line px-2 py-0.5 hover:border-accent"
                        onClick={async () => {
                          if (a.verdict) await sendInboxFeedback(it.id, a.verdict);
                          if (!it.seen) await markInboxSeen(it.id);
                          setJudged((j) => ({ ...j, [it.id]: a.id }));
                          load();
                        }}
                      >
                        {t(a.label)}
                      </button>
                    ))}
                  </>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
