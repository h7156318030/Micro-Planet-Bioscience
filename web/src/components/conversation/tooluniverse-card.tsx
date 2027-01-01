"use client";

import { useEffect, useState } from "react";
import { getToolUniverse, listToolUniverse, type ToolUniverseStatus, type ToolUniverseTool } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

import { cardBox } from "@/components/settings/ui";
const PAGE = 50;

/**
 * ToolUniverse as the agent uses it, shown where the tools are listed: the installed version, how many tools there are, and the full
 * list, which is filtered by keywords and read a page at a time. The agent finds a tool the same way (tooluniverse_search), then runs it
 * by its exact name (tooluniverse_run).
 */
export function ToolUniverseCard() {
  const { t } = useI18n();
  const [status, setStatus] = useState<ToolUniverseStatus | null>(null);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<ToolUniverseTool[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  // The full list is folded away by default: it is about 2,700 tools, and it is read only when someone opens it or searches.
  const [listOpen, setListOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    getToolUniverse()
      .then((s) => alive && setStatus(s))
      .catch(() => alive && setStatus({ version: "unknown", count: 0, families: [], error: "unreachable" }));
    return () => {
      alive = false;
    };
  }, []);

  const load = async (keywords: string, offset: number) => {
    setBusy(true);
    setErr(null);
    try {
      const page = await listToolUniverse(keywords, offset, PAGE);
      setTotal(page.total);
      setItems(offset === 0 ? page.items : (prev) => [...prev, ...page.items]);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!listOpen && !query) return;  // folded and not searching: nothing is read yet
    load(query, 0);
    setOpen(null);
    // the list reloads when the search changes or the list is opened; paging adds the next page below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, listOpen]);

  return (
    <section className={`mt-5 ${cardBox}`}>
      <h2 className="font-serif text-base font-semibold">
        ToolUniverse{" "}
        {status && (
          <span className="ml-1 text-sm font-normal text-soft">
            {status.version === "unknown" || status.version === "not installed" ? t("Not installed") : status.version} · {t("{n} tools", { n: status.count.toLocaleString() })}
          </span>
        )}
      </h2>
      <p className="mt-1 text-sm text-soft">
        {t("Maintained database and API tools the agent calls by name. It searches for a tool by keyword, then runs it. For a fact a database holds, it uses these before the open web.")}
      </p>
      <details className="mt-2 text-sm text-soft">
        <summary className="cursor-pointer text-ink">{t("How the agent uses them")}</summary>
        <ol className="mt-2 list-decimal space-y-1 pl-5">
          <li>{t("Search by keywords, such as “chembl target” or “clinvar variant”: tooluniverse_search returns the tool names and the arguments each needs.")}</li>
          <li>{t("Run one by its exact name with its arguments: tooluniverse_run. The result comes back as data, and the agent reads it before answering.")}</li>
          <li>{t("If a tool fails, the message says why; the agent corrects the argument or tries another tool that returns the same kind of fact.")}</li>
        </ol>
      </details>
      {status?.error && (
        <p className="mt-2 text-sm text-soft">
          {/No module named ['"]tooluniverse['"]|not installed/i.test(status.error)
            ? t("Optional package tooluniverse is not installed yet. Install it from Packages or pip if needed.")
            : t("ToolUniverse could not be read: {error}", { error: status.error })}
        </p>
      )}
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q.trim());
          if (q.trim()) setListOpen(true);  // a search shows its matches
        }}
      >
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("Search, for example: chembl target")}
          aria-label={t("Search ToolUniverse")}
          className="min-w-0 flex-1 rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
        />
        <button type="submit" disabled={busy} className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40 dark:text-black">
          {t("Search")}
        </button>
      </form>
      {err && <p className="mt-2 text-sm text-warn">{err}</p>}
      <details
        className="mt-3 rounded-lg border border-line"
        open={listOpen}
        onToggle={(e) => setListOpen((e.target as HTMLDetailsElement).open)}
      >
        <summary className="cursor-pointer select-none px-3 py-2 text-sm text-ink">
          {query
            ? t("{n} tools match “{q}”", { n: (total ?? 0).toLocaleString(), q: query })
            : t("Show the tool list ({n} tools)", { n: (status?.count ?? 0).toLocaleString() })}
        </summary>
        <div className="border-t border-line px-3 pb-3">
          <ul className="mt-2 divide-y divide-line">
            {items.map((it) => (
              <li key={it.name} className="py-2">
                <button type="button" onClick={() => setOpen(open === it.name ? null : it.name)} className="block w-full text-left">
                  <span className="font-mono text-code text-ink">{it.name}</span>
                  {it.required.length > 0 && <span className="ml-2 text-xs text-soft">({it.required.join(", ")})</span>}
                  <span className="mt-0.5 block text-xs text-soft">{it.description}</span>
                </button>
                {open === it.name && (
                  <pre className="mt-2 rounded-md bg-codebg p-2 text-xs whitespace-pre-wrap">
                    {`tooluniverse_run(name="${it.name}", arguments={${it.required.map((r) => `"${r}": ...`).join(", ")}})`}
                  </pre>
                )}
              </li>
            ))}
          </ul>
          {busy && <p className="mt-2 text-xs text-soft">{t("Loading…")}</p>}
          {total !== null && items.length < total && (
            <button
              type="button"
              disabled={busy}
              onClick={() => load(query, items.length)}
              className="mt-3 rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent disabled:opacity-40"
            >
              {busy ? t("Loading…") : t("Show more ({n} left)", { n: (total - items.length).toLocaleString() })}
            </button>
          )}
        </div>
      </details>
    </section>
  );
}
