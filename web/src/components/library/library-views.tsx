"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { deletePaper, listPapers, listTrashedPapers, mergePapers, paperDuplicates, restorePaper, updatePaper, type SavedPaper } from "@/lib/api";
import { Card, alertError, btnSmall } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** The papers waiting to be read, one by one: read the abstract, then start reading, mark it read, or ignore it (it goes to the Ignored list, from where it can be brought back). */
export function InboxView({ onChanged }: { onChanged?: () => void }) {
  const { t } = useI18n();
  const [tab, setTab] = useState<"waiting" | "ignored">("waiting");
  const [rows, setRows] = useState<SavedPaper[] | null>(null);
  const [ignored, setIgnored] = useState<SavedPaper[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [undo, setUndo] = useState<SavedPaper | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e));

  const load = useCallback(() => {
    const oops = (e: unknown) => setError(e instanceof Error ? e.message : String(e));
    listPapers("to_read")
      .then((r) => setRows(r.papers))
      .catch(oops);
    listTrashedPapers()
      .then((r) => setIgnored(r.papers))
      .catch(oops);
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const act = async (what: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await what();
      load();
      onChanged?.();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const ignore = (p: SavedPaper) =>
    act(async () => {
      await deletePaper(p.id);
      setUndo(p);
    });

  const list = tab === "waiting" ? rows : ignored;
  return (
    <div className="space-y-4">
      <div role="tablist" aria-label={t("Inbox")} className="flex gap-1 border-b border-line">
        {(["waiting", "ignored"] as const).map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${tab === id ? "border-accent font-medium text-ink" : "border-transparent text-soft hover:text-ink"}`}
          >
            {id === "waiting" ? t("Waiting") : t("Ignored")} <span className="text-xs text-soft">{(id === "waiting" ? rows : ignored)?.length ?? ""}</span>
          </button>
        ))}
      </div>
      {error && <div className={alertError}>{error}</div>}
      {undo && (
        <p role="status" className="flex items-center gap-3 rounded-lg border border-line bg-card px-3 py-2 text-sm">
          <span className="min-w-0 flex-1 truncate">{t("Ignored “{title}”.", { title: undo.title })}</span>
          <button type="button" disabled={busy} onClick={() => act(async () => { await restorePaper(undo.id); setUndo(null); })} className="shrink-0 text-accent hover:underline">
            {t("Undo")}
          </button>
        </p>
      )}
      {list === null && !error && <p className="text-sm text-soft">{t("Loading…")}</p>}
      {list && list.length === 0 && (
        <p className="rounded-xl border border-dashed border-line p-8 text-center text-sm text-soft">
          {tab === "waiting" ? t("Nothing waiting to be read. Papers you save land here until you start reading them.") : t("Nothing ignored. A paper you ignore waits here, and you can bring it back.")}
        </p>
      )}
      {list && list.length > 0 && (
        <ul className="space-y-3">
          {list.map((p) => (
            <li key={p.id} className="rounded-xl border border-line bg-card p-4">
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <h3 className="font-medium leading-snug">{p.title || p.url}</h3>
                  <p className="mt-0.5 text-xs text-soft">{[authorLine(p.authors), p.journal, p.year].filter(Boolean).join(" · ")}</p>
                </div>
                {p.has_pdf && <span className="shrink-0 rounded-full border border-line px-2 py-px text-xs text-soft">PDF</span>}
              </div>
              {p.abstract && (
                <p className={`mt-2 text-sm leading-relaxed text-ink-2 ${open === p.id ? "" : "line-clamp-3"}`}>
                  {p.abstract}
                </p>
              )}
              <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                {tab === "waiting" ? (
                  <>
                    <button type="button" disabled={busy} onClick={() => act(() => updatePaper(p.id, { status: "reading" }))} className="rounded-md bg-accent px-2.5 py-1 text-white dark:text-black">
                      {t("Start reading")}
                    </button>
                    <button type="button" disabled={busy} onClick={() => act(() => updatePaper(p.id, { status: "done" }))} className={btnSmall}>
                      {t("Mark as read")}
                    </button>
                    <button type="button" disabled={busy} onClick={() => ignore(p)} className="rounded-md px-2.5 py-1 text-soft hover:text-warn">
                      {t("Ignore")}
                    </button>
                  </>
                ) : (
                  <button type="button" disabled={busy} onClick={() => act(() => restorePaper(p.id))} className={btnSmall}>
                    {t("Bring back")}
                  </button>
                )}
                {p.abstract && (
                  <button type="button" onClick={() => setOpen(open === p.id ? null : p.id)} className="text-soft hover:text-ink">
                    {open === p.id ? t("Show less") : t("Read the abstract")}
                  </button>
                )}
                {p.url && (
                  <a href={p.url} target="_blank" rel="noreferrer" className="ml-auto text-soft hover:text-accent">
                    {t("Open the page")} ↗
                  </a>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** The first author and how many more ("Smith JA, Lee K, … +3"). */
function authorLine(text: string): string {
  const names = text.split(", ").filter(Boolean);
  return names.length > 3 ? `${names.slice(0, 2).join(", ")}, … +${names.length - 2}` : text;
}

type Group = SavedPaper[];

/** Papers that look like the same paper (same DOI, PMID or title). Merging keeps the first and removes the others, after you confirm. */
export function DuplicatesView() {
  const { t } = useI18n();
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    paperDuplicates()
      .then((r) => setGroups(r.groups))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  useEffect(() => {
    load();
  }, []);

  const merge = async (group: Group) => {
    const [keep, ...drop] = group;
    if (!keep || drop.length === 0) return;
    if (!window.confirm(t("Keep “{title}” and remove the {n} other copies? Their notes and tags are merged into it.", { title: keep.title, n: drop.length }))) return;
    setBusy(true);
    setError(null);
    try {
      for (const d of drop) await mergePapers(keep.id, d.id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title={t("Duplicates")} hint={t("Papers that look like the same paper: the same DOI, PubMed ID or title. Check them before you merge.")}>
      {error && <div className={alertError}>{error}</div>}
      {groups === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {groups && groups.length === 0 && <p className="text-sm text-ink-2">{t("No duplicates found.")}</p>}
      {groups && groups.length > 0 && (
        <ul className="space-y-4">
          {groups.map((g, i) => (
            <li key={i} className="rounded-lg border border-line p-3">
              <ul className="space-y-1">
                {g.map((p, j) => (
                  <li key={p.id} className="text-sm">
                    {j === 0 && <span className="mr-2 text-xs text-accent">{t("Keep")}</span>}
                    <span className={j === 0 ? "font-medium" : "text-ink-2"}>{p.title}</span>
                    <span className="text-xs text-ink-2"> · {[p.journal, p.year, p.doi].filter(Boolean).join(" · ")}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-2 flex justify-end">
                <button type="button" disabled={busy} onClick={() => merge(g)} className={btnSmall}>
                  {t("Merge into the first copy")}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Papers grouped by journal, with the number of papers in each (a view of the library, not a separate list). */
export function JournalsView() {
  const { t } = useI18n();
  const [papers, setPapers] = useState<SavedPaper[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listPapers()
      .then((r) => setPapers(r.papers))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  const groups = useMemo(() => {
    const m = new Map<string, SavedPaper[]>();
    for (const p of papers ?? []) {
      const key = (p.journal || "").trim() || t("No journal recorded");
      m.set(key, [...(m.get(key) ?? []), p]);
    }
    return [...m.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [papers, t]);
  return (
    <Card title={t("Journals")} hint={t("Your papers grouped by journal.")}>
      {error && <div className={alertError}>{error}</div>}
      {papers === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {papers && papers.length === 0 && <p className="text-sm text-ink-2">{t("No papers yet.")}</p>}
      {groups.length > 0 && (
        <ul className="divide-y divide-line">
          {groups.map(([journal, items]) => (
            <li key={journal} className="py-2.5">
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-sm font-medium">{journal}</span>
                <span className="text-xs text-ink-2">{items.length}</span>
              </div>
              <div className="mt-1 text-xs text-ink-2 line-clamp-2">{items.map((p) => p.title).join(" · ")}</div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
