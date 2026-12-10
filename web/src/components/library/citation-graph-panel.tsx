"use client";

import { useState } from "react";
import { getCitationGraph, savePaper, type CitationGraph, type CitationNode } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** The citation graph of one paper: what it cites and what cites it (OpenAlex), one hop each way. "Set as centre" shows the graph of that
 *  paper instead; "Save" puts a paper in the library. Nothing is saved without a click. */
export function CitationGraphPanel({ identifier }: { identifier: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [graph, setGraph] = useState<CitationGraph | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<Record<string, boolean>>({});

  const load = async (id: string) => {
    setLoading(true);
    setError(null);
    try {
      setGraph(await getCitationGraph(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next && graph === null && !loading) void load(identifier);
  };

  const save = async (n: CitationNode) => {
    const id = n.doi || (n.pmid ? `PMID:${n.pmid}` : "");
    if (!id) return;
    try {
      await savePaper(id);
      setSaved((s) => ({ ...s, [n.id]: true }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const node = (n: CitationNode) => (
    <li key={n.id} className="flex flex-wrap items-start justify-between gap-2 rounded-md border border-line px-3 py-2">
      <div className="min-w-0 flex-1">
        <p className="text-sm">{n.title || n.id}</p>
        <p className="text-xs text-soft">
          {[n.authors, n.venue, n.year].filter(Boolean).join(" · ")} · {t("cited {n} times", { n: n.cited_by })}
        </p>
      </div>
      <div className="flex gap-3 text-xs">
        <button type="button" onClick={() => load(n.id)} className="text-soft hover:text-accent">
          {t("Set as centre")}
        </button>
        {n.in_library || saved[n.id] ? (
          <span className="text-soft">{t("In the library")}</span>
        ) : n.doi || n.pmid ? (
          <button type="button" onClick={() => save(n)} className="text-soft hover:text-accent">
            {t("Save")}
          </button>
        ) : null}
      </div>
    </li>
  );

  return (
    <div className="mt-3">
      <button type="button" onClick={toggle} aria-expanded={open} className="rounded-md border border-line px-2 py-0.5 text-xs hover:border-accent">
        {open ? t("Hide citation graph") : t("Citation graph")}
      </button>
      {open && (
        <div className="mt-2 space-y-3">
          {loading && <p className="text-xs text-soft">{t("Loading…")}</p>}
          {error && <p className="text-xs text-warn">{error}</p>}
          {graph?.message && <p className="text-xs text-soft">{graph.message}</p>}
          {graph?.center && (
            <>
              <p className="text-xs text-soft">
                {t("Centre")}: <span className="text-ink">{graph.center.title}</span>
              </p>
              <section>
                <h4 className="text-xs font-medium">
                  {t("Cites")} ({t("{shown} of {total}, most cited first", { shown: graph.references.length, total: graph.counts.references })})
                </h4>
                <ul className="mt-1 space-y-2">{graph.references.map(node)}</ul>
              </section>
              <section>
                <h4 className="text-xs font-medium">
                  {t("Cited by")} ({t("{shown} of {total}, most cited first", { shown: graph.cited_by.length, total: graph.counts.cited_by })})
                </h4>
                <ul className="mt-1 space-y-2">{graph.cited_by.map(node)}</ul>
              </section>
              <p className="text-xs text-soft">{t("Source: OpenAlex")}</p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
