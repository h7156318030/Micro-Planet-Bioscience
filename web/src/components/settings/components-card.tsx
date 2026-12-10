"use client";

import { useCallback, useEffect, useState } from "react";
import { exportComponent, importComponent, listComponents, runComponentAction, type AppComponent } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { btnSecondary, inputCls } from "@/components/settings/ui";

const mb = (bytes: number) => (bytes >= 1_048_576 ? `${Math.round(bytes / 1_048_576)} MB` : bytes > 0 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : "0");

/** Everything the app downloads or deploys on request, in one list: what it is for, where it is on this computer, how big, install or remove it, and carry it to another computer as a zip. */
export function ComponentsCard() {
  const { t } = useI18n();
  const [rows, setRows] = useState<AppComponent[] | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [folder, setFolder] = useState<Record<string, string>>({});
  const [zip, setZip] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    listComponents()
      .then((r) => {
        setRows(r.components);
        setError("");
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, [load]);

  const act = async (id: string, what: () => Promise<string>) => {
    setBusy(id);
    setNote("");
    try {
      setNote(await what());
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy("");
      load();
    }
  };

  if (error) return <p className="text-sm text-warn">{error}</p>;
  if (!rows) return <p className="text-sm text-soft">{t("Loading…")}</p>;
  return (
    <div className="space-y-3 text-sm">
      <p className="text-xs text-soft">
        {t("To use the app on a computer without network access to the model hosts: install a component here on a computer that has network, press Export to write it as a zip, copy the zip over, and press Import on the other computer.")}
      </p>
      {note && <p role="status" className="break-all text-xs text-accent">{note}</p>}
      <ul className="space-y-3">
        {rows.map((c) => (
          <li key={c.id} className="space-y-2 rounded-xl border border-line p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">{t(c.title)}</span>
              <span className={`rounded px-1.5 text-xs ${c.installed ? "bg-accent-soft text-accent" : "bg-codebg text-soft"}`}>
                {c.installed ? t("On this computer") : t("Not installed")}
                {c.size_bytes > 0 ? ` · ${mb(c.size_bytes)}` : c.download_mb > 0 && !c.installed ? ` · ${t("download about {n} MB", { n: c.download_mb })}` : ""}
              </span>
            </div>
            <p className="text-xs text-soft">{t(c.purpose)}</p>
            {c.path && (
              <p className="break-all text-xs text-soft">
                {t("Folder")}: <code className="rounded bg-codebg px-1">{c.path}</code>
              </p>
            )}
            {c.needs && <p className="text-xs text-soft">{t("Needs")}: {t(c.needs)}</p>}
            <div className="flex flex-wrap items-center gap-2">
              {c.can_install && !c.installed && (
                <button type="button" disabled={busy === c.id} className={btnSecondary} onClick={() => void act(c.id, async () => { await runComponentAction("POST", c.install_url); return t("Installing… this can take a few minutes; the size above grows while it downloads."); })}>
                  {t("Install")}
                </button>
              )}
              {c.can_remove && c.installed && (
                <button type="button" disabled={busy === c.id} className={btnSecondary} onClick={() => window.confirm(t("Remove {name} from this computer? It can be installed again.", { name: t(c.title) })) && void act(c.id, async () => { await runComponentAction(c.remove_method, c.remove_url); return t("Removed."); })}>
                  {t("Remove")}
                </button>
              )}
            </div>
            {c.can_move && (
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="flex gap-2">
                  <input value={folder[c.id] ?? ""} onChange={(e) => setFolder({ ...folder, [c.id]: e.target.value })} placeholder={t("Folder to write the zip in, e.g. D:\\exports")} aria-label={t("Export folder")} className={`${inputCls} min-w-0 flex-1`} />
                  <button type="button" disabled={busy === c.id || !c.installed || !(folder[c.id] ?? "").trim()} className={btnSecondary} onClick={() => void act(c.id, async () => t("Written: {path}", { path: (await exportComponent(c.id, (folder[c.id] ?? "").trim())).path }))}>
                    {t("Export")}
                  </button>
                </div>
                <div className="flex gap-2">
                  <input value={zip[c.id] ?? ""} onChange={(e) => setZip({ ...zip, [c.id]: e.target.value })} placeholder={t("Zip made by Export on another computer")} aria-label={t("Zip to import")} className={`${inputCls} min-w-0 flex-1`} />
                  <button type="button" disabled={busy === c.id || !(zip[c.id] ?? "").trim()} className={btnSecondary} onClick={() => void act(c.id, async () => t("Imported {n} files.", { n: (await importComponent(c.id, (zip[c.id] ?? "").trim())).imported }))}>
                    {t("Import")}
                  </button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
