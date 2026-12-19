"use client";

import { useState } from "react";
import { addLibrary, kbAutodiscover, type DiscoveredFolder } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const CATEGORIES = ["literature", "regulations", "protocols", "datasets", "templates", "other"] as const;

export function AutodiscoverPanel({ onMounted }: { onMounted: () => void }) {
  const { t } = useI18n();
  const [folders, setFolders] = useState<DiscoveredFolder[] | null>(null);
  const [cats, setCats] = useState<Record<string, string>>({});
  const [scanning, setScanning] = useState(false);
  const [mounting, setMounting] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const scan = async () => {
    setScanning(true);
    setNote(null);
    try {
      const r = await kbAutodiscover(12);
      setFolders(r.folders);
      const nextCats: Record<string, string> = {};
      for (const f of r.folders) nextCats[f.path] = f.suggested_category;
      setCats(nextCats);
      if (r.folders.length === 0) setNote(t("No unmounted research folders found in Desktop, Documents, Downloads, or Zotero."));
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setScanning(false);
    }
  };

  const mount = async (f: DiscoveredFolder) => {
    setMounting(f.path);
    setNote(null);
    try {
      const chosen = cats[f.path] || f.suggested_category;
      await addLibrary(f.path, f.name, chosen, false);
      setFolders((prev) => (prev ? prev.filter((item) => item.path !== f.path) : null));
      setNote(t("Mounted {name} into {category}. Source files are never modified.", { name: f.name, category: chosen }));
      onMounted();
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setMounting(null);
    }
  };

  return (
    <section className="rounded-2xl border border-line bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-medium">{t("Auto-discover local research folders")}</h2>
          <p className="mt-1 text-xs text-soft">
            {t("Read-only scan of Desktop, Documents, Downloads, and Zotero to find papers, regulations, protocols, and datasets.")}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void scan()}
          disabled={scanning}
          className="rounded-lg border border-accent bg-accent/10 px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent/20 disabled:opacity-50"
        >
          {scanning ? t("Scanning…") : t("Scan folders")}
        </button>
      </div>
      {note && <p className="mt-3 text-xs text-soft">{note}</p>}
      {folders && folders.length > 0 && (
        <ul className="mt-4 divide-y divide-line rounded-xl border border-line">
          {folders.map((f) => (
            <li key={f.path} className="flex flex-wrap items-center justify-between gap-3 p-3">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="truncate text-sm font-medium">{f.name}</span>
                  <span className="rounded-full bg-surface px-2 py-0.5 text-[11px] text-soft">
                    {f.scientific_files} {t("files")}
                  </span>
                </div>
                <p className="mt-0.5 truncate font-mono text-[11px] text-soft" title={f.path}>
                  {f.path}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={cats[f.path] || f.suggested_category}
                  onChange={(e) => setCats((prev) => ({ ...prev, [f.path]: e.target.value }))}
                  className="rounded-lg border border-line bg-surface px-2 py-1 text-xs"
                  aria-label={t("Category")}
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {t(c)}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => void mount(f)}
                  disabled={mounting === f.path}
                  className="rounded-lg border border-line bg-surface px-3 py-1 text-xs hover:border-accent disabled:opacity-50"
                >
                  {mounting === f.path ? t("Mounting…") : t("Mount")}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
