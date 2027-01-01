"use client";

import { useEffect, useState } from "react";
import { emptyLibraryTrash, listLibraryTrash, purgeFromTrash, restoreFromTrash, type TrashItem, type TrashKind } from "@/lib/api";
import { Card, alertError, btnSmall } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const KIND_LABEL: Record<TrashKind, string> = {
  paper: "Paper",
  folder: "Folder",
  file: "File",
  site: "Saved website",
  template: "Template",
  collection: "Collection",
};

type Filter = "all" | TrashKind;

/** 回收站: everything deleted from the library, of any kind: papers, folders taken out of the library, files, websites, research templates and collections. Restore puts one back where
 *  it was; deleting for good cannot be undone. A folder in the trash is only the app's link to it: the folder on the computer is never deleted. */
export function TrashView({ onChanged }: { onChanged?: () => void }) {
  const { t } = useI18n();
  const [rows, setRows] = useState<TrashItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");

  const load = () =>
    listLibraryTrash()
      .then((r) => {
        setRows(r.items);
        onChanged?.();
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const run = async (id: string, fn: () => Promise<unknown>, done?: string) => {
    setBusy(id);
    setError(null);
    setNote(null);
    try {
      await fn();
      if (done) setNote(done);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const restore = (p: TrashItem) => run(p.id, () => restoreFromTrash(p.id), t("Brought back: {title}", { title: p.title }));

  const purge = (p: TrashItem) => {
    if (!window.confirm(t("Delete “{title}” for good? This cannot be undone.", { title: p.title }))) return;
    void run(p.id, () => purgeFromTrash(p.id));
  };

  const empty = () => {
    if (!rows?.length) return;
    if (!window.confirm(t("Delete everything in the trash for good? This cannot be undone. Folders on your computer are not touched."))) return;
    void run("*", () => emptyLibraryTrash(), t("Trash emptied."));
  };

  const formatSubtitle = (sub: string) => {
    const m = /^(\d+)\s+papers?$/i.exec(sub.trim());
    return m ? t("{n} papers", { n: Number(m[1]) }) : sub;
  };

  const kinds = Array.from(new Set((rows ?? []).map((r) => r.kind)));
  const shown = (rows ?? []).filter((r) => filter === "all" || r.kind === filter);

  return (
    <div className="space-y-6">
      {error && <div className={alertError}>{error}</div>}
      {note && <p role="status" className="text-sm text-accent">{note}</p>}
      <Card
        title={t("Trash")}
        hint={t("Everything you delete from the library comes here first: papers, folders, files, websites, templates and collections. Restore one to bring it back; deleting for good cannot be undone.")}
      >
        {rows === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
        {rows && rows.length === 0 && <p className="text-sm text-ink-2">{t("The trash is empty.")}</p>}
        {rows && rows.length > 0 && (
          <>
            <div className="flex flex-wrap items-center gap-1.5">
              {(["all", ...kinds] as Filter[]).map((k) => (
                <button
                  key={k}
                  type="button"
                  aria-pressed={filter === k}
                  onClick={() => setFilter(k)}
                  className={`rounded-full border px-2.5 py-0.5 text-xs ${filter === k ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
                >
                  {k === "all" ? t("All") : t(KIND_LABEL[k])} {k === "all" ? rows.length : rows.filter((r) => r.kind === k).length}
                </button>
              ))}
              <button type="button" disabled={busy !== null} onClick={empty} className={`${btnSmall} ml-auto text-warn`}>
                {t("Empty the trash")}
              </button>
            </div>
            <ul className="divide-y divide-line">
              {shown.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                  <div className="min-w-0">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="shrink-0 rounded bg-codebg px-1.5 py-px text-[11px] text-soft">{t(KIND_LABEL[p.kind])}</span>
                      <span className="truncate text-sm">{p.title}</span>
                    </div>
                    <div className="truncate text-xs text-ink-2" title={p.subtitle}>
                      {formatSubtitle(p.subtitle)}
                      {p.deleted && p.kind !== "paper" ? `${p.subtitle ? " · " : ""}${t("Deleted {when}", { when: new Date(p.deleted * 1000).toLocaleString() })}` : ""}
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button type="button" disabled={busy !== null} onClick={() => restore(p)} className={btnSmall}>
                      {t("Restore")}
                    </button>
                    <button type="button" disabled={busy !== null} onClick={() => purge(p)} className={`${btnSmall} text-warn`}>
                      {t("Delete for good")}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </Card>
    </div>
  );
}
