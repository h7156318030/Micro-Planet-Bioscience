"use client";

import { useEffect, useState } from "react";
import { chemPage, type Artifact, type ChemItem } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** The molecules of a SMILES file (.smi, .smiles), each drawn in 2D by RDKit on the server (biomni_ui/chem_view.py). Shown in blocks,
 *  so a long file is not drawn all at once: "Load more" asks for the next block. A line that cannot be drawn says why. */

export const CHEM_EXTS = ["smi", "smiles"];
const BLOCK = 24;

export function MoleculesView({ file }: { file: Artifact }) {
  const { t } = useI18n();
  const [items, setItems] = useState<ChemItem[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [next, setNext] = useState<number | null>(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // the view is keyed by the file (see file-preview.tsx), so the first block is loaded once per file
  useEffect(() => {
    let alive = true;
    chemPage(file.path, 0, BLOCK)
      .then((r) => {
        if (!alive) return;
        setItems(r.items);
        setTotal(r.total);
        setNext(r.next);
      })
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, [file.path]);

  const loadMore = (offset: number) => {
    setLoading(true);
    chemPage(file.path, offset, BLOCK)
      .then((r) => {
        setItems((prev) => [...prev, ...r.items]);
        setNext(r.next);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  };

  if (error) return <p className="p-4 text-sm text-warn">{error}</p>;
  if (total === null) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (total === 0) return <p className="p-4 text-sm text-soft">{t("No molecules found in this file.")}</p>;

  return (
    <div className="space-y-3 p-4">
      <p className="text-xs text-soft">{t("{n} molecules", { n: total })}</p>
      <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
        {items.map((m, i) => (
          <li key={i} className="flex min-w-0 flex-col gap-1 rounded-lg border border-line bg-card p-2">
            {m.svg ? (
              // as an image, so nothing in the drawing can run
              // eslint-disable-next-line @next/next/no-img-element
              <img alt={m.name || m.smiles} src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(m.svg)}`} className="w-full" />
            ) : (
              <div className="grid h-28 place-items-center text-xs text-warn">{t("Not drawn")}</div>
            )}
            {m.name && <span className="truncate text-xs">{m.name}</span>}
            <code className="truncate font-mono text-micro text-soft" title={m.smiles}>
              {m.smiles}
            </code>
            {m.error && <span className="text-micro text-warn">{t(m.error)}</span>}
          </li>
        ))}
      </ul>
      {next !== null && (
        <button
          type="button"
          disabled={loading}
          onClick={() => loadMore(next)}
          className="rounded-full border border-line px-3 py-1 text-xs text-soft hover:border-accent disabled:opacity-40"
        >
          {loading ? t("Loading…") : t("Load more")}
        </button>
      )}
    </div>
  );
}
