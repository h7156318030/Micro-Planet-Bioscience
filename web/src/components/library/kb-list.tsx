"use client";

import { useEffect, useState } from "react";
import { kbItems, kbLink, kbSearch, kbTextUrl, kbUnlink, type KbItem, type KbKind, type KbScope } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { FileUseBadge } from "@/components/library/use-badge";
import { inputCls, cardBox } from "@/components/settings/ui";

/**
 * The files of the folders the user added, or the Notion pages the user shared: searched and read here, and, when a project or a
 * conversation is chosen in the library, added to it or removed from it. Papers have their own tab (paper-library.tsx).
 */
export function KbList({
  kind,
  scope,
  version,
  onChanged,
}: {
  kind: Exclude<KbKind, "paper">;
  scope: KbScope;
  version: number;
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const [items, setItems] = useState<KbItem[] | null>(null);
  const [pick, setPick] = useState("");
  const [pickResults, setPickResults] = useState<KbItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const failed = (e: unknown) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
  const scopeKey = scope ? `${scope.level}:${scope.ref_id}` : "";

  useEffect(() => {
    let alive = true;
    const req = q.trim() ? kbSearch(q.trim(), kind, scope) : kbItems(kind, scope);
    req
      .then((r) => {
        if (alive) setItems("results" in r ? r.results : r.items);
      })
      .catch((e) => alive && setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));
    return () => {
      alive = false;
    };
    // the scope is the level and the chosen project or conversation (scopeKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, kind, scopeKey, version]);

  /** Removing an item here only takes it out of the chosen project or conversation. */
  const removeHere = (item: KbItem) => {
    if (!scope) return;
    setBusy(true);
    kbUnlink(item.id, scope.level, scope.ref_id)
      .then(() => onChanged())
      .catch(failed)
      .finally(() => setBusy(false));
  };

  const addHere = (item: KbItem) => {
    if (!scope) return;
    kbLink(item.id, scope.level, scope.ref_id)
      .then(() => {
        setMsg({ ok: true, text: t("Added to this project or conversation.") });
        onChanged();
      })
      .catch(failed);
  };

  const searchToAdd = (e: React.FormEvent) => {
    e.preventDefault();
    if (!pick.trim()) return;
    kbSearch(pick.trim(), kind)
      .then((r) => setPickResults(r.results))
      .catch(failed);
  };

  return (
    <div className="space-y-4">
      {msg && <p className={`text-sm ${msg.ok ? "text-accent" : "text-warn"}`}>{msg.text}</p>}
      <input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder={kind === "file" ? t("Search the files…") : t("Search the Notion pages…")}
        aria-label={kind === "file" ? t("Search the files") : t("Search the Notion pages")}
        className={inputCls}
      />

      <ul className="space-y-3">
        {items === null && <li className="text-sm text-soft">{t("Loading…")}</li>}
        {items && items.length === 0 && <li className="text-sm text-soft">{q ? t("Nothing matches.") : t("Nothing here yet.")}</li>}
        {items?.map((it) => (
          <li key={it.id} className={`${cardBox}`}>
            <div className="flex flex-wrap items-start gap-2">
              <div className="min-w-0 flex-1">
                <span className="font-medium">{it.title}</span> <FileUseBadge id={it.id} />
                {it.subtitle && <p className="mt-0.5 break-all text-xs text-soft">{it.subtitle}</p>}
                {it.snippet && <p className="mt-1 text-sm text-soft">…{it.snippet}…</p>}
              </div>
              <div className="flex shrink-0 gap-3 text-xs">
                <a href={kbTextUrl(it.id)} target="_blank" rel="noreferrer" className="text-soft hover:text-accent">
                  {t("Read")}
                </a>
                {scope && (
                  <button type="button" disabled={busy} onClick={() => removeHere(it)} className="text-soft hover:text-warn disabled:opacity-40">
                    {t("Remove from here")}
                  </button>
                )}
              </div>
            </div>
          </li>
        ))}
      </ul>

      {scope && (
        <section className={`space-y-3 ${cardBox}`}>
          <h2 className="font-serif text-base font-semibold">{t("Add existing items to this project or conversation")}</h2>
          <form onSubmit={searchToAdd} className="flex gap-2">
            <input
              className={`${inputCls} min-w-0 flex-1`}
              value={pick}
              onChange={(e) => setPick(e.target.value)}
              placeholder={t("Search the whole library")}
              aria-label={t("Search the whole library")}
            />
            <button type="submit" className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent">
              {t("Search")}
            </button>
          </form>
          {pickResults && (
            <ul className="space-y-2 text-sm">
              {pickResults.length === 0 && <li className="text-soft">{t("Nothing matches.")}</li>}
              {pickResults.map((it) => (
                <li key={it.id} className="flex items-start justify-between gap-3">
                  <span className="min-w-0 break-words">{it.title}</span>
                  <button type="button" onClick={() => addHere(it)} className="shrink-0 text-xs text-soft hover:text-accent">
                    {t("Add to here")}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
