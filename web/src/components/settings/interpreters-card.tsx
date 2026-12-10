"use client";

import { useEffect, useState } from "react";
import { listInterpreters, setNotebookPython, type Interpreter } from "@/lib/api";
import { Card, alertError, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** The Python programs on this computer. The notebook's Python steps run on the one marked Current; the user can pick another
 *  program that runs, or go back to the default. Installs and the diagnostics still use the Python this program runs on. */
export function InterpretersCard() {
  const { t } = useI18n();
  const [items, setItems] = useState<Interpreter[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listInterpreters()
      .then((r) => setItems(r.items))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const choose = async (path: string | null) => {
    setBusy(true);
    setError(null);
    try {
      const r = await setNotebookPython(path);
      setItems(r.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const chosenIsCustom = items?.some((i) => i.current && !i.default) ?? false;

  return (
    <Card title={t("Python for the notebook")} hint={t("Python steps in the notebook run on the one marked Current. Changing it starts the notebook's Python session again at the next step, so its variables are cleared. Package installs and the diagnostics still check the Python this program runs on.")}>
      {error && <div className={alertError}>{error}</div>}
      {items === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {items && items.length === 0 && <p className="text-sm text-ink-2">{t("No Python programs found.")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-line">
          {items.map((i) => (
            <li key={i.path} className="flex flex-wrap items-center gap-3 py-3">
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium">
                  {i.version ? `Python ${i.version}` : t("Not runnable")}
                  {i.current && <span className="ml-2 rounded-full bg-emerald-50 px-2 py-0.5 text-xs text-emerald-700">{t("Current")}</span>}
                  {i.default && <span className="ml-2 rounded-full bg-paper-2 px-2 py-0.5 text-xs text-ink-2">{t("Default")}</span>}
                </div>
                <div className="truncate text-xs text-ink-2">{i.path}</div>
              </div>
              {!i.current && i.version && (
                <button type="button" disabled={busy} onClick={() => choose(i.path)} className={btnSecondary}>
                  {t("Use for notebook")}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {chosenIsCustom && (
        <button type="button" disabled={busy} onClick={() => choose(null)} className="rounded-md px-2 py-1 text-xs text-ink-2 hover:text-ink">
          {t("Use the default")}
        </button>
      )}
    </Card>
  );
}
