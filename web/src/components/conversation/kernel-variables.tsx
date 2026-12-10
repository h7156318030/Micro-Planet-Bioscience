"use client";

import { useCallback, useEffect, useState } from "react";
import { getKernelVariables, type KernelVariables } from "@/lib/api";
import { LANGUAGE_LABEL, emptyMessage, sizeText, sortedRows, total, type Language } from "@/lib/kernel-variables";
import { useI18n } from "@/lib/i18n";

/** What the conversation's Python and R sessions hold right now: name, type and size of each variable. The two sessions are separate: a
 *  timeout or a stop in one leaves the other, and its variables, alone. Asking never starts a session. */
export function KernelVariablesPanel({ conversationId, active }: { conversationId: string; active: boolean }) {
  const { t } = useI18n();
  const [data, setData] = useState<KernelVariables | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    getKernelVariables(conversationId)
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [conversationId]);

  useEffect(() => {
    load();
  }, [load]);

  // while a task runs, the lists change as its steps run: they are read again every few seconds, and not otherwise
  useEffect(() => {
    if (!active) return;
    const i = setInterval(load, 4000);
    return () => clearInterval(i);
  }, [active, load]);

  if (error) return <p className="text-sm text-warn">{error}</p>;
  if (!data) return <p className="text-sm text-soft">{t("Loading…")}</p>;

  const languages: Language[] = ["python", "r"];
  return (
    <div className="space-y-4 text-sm">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-soft">{t("The variables each session holds now. They are kept between steps; a step that times out, or 30 idle minutes, ends that session and they are gone.")}</p>
        <button type="button" onClick={load} className="shrink-0 rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent">
          {t("Refresh")}
        </button>
      </div>
      {languages.map((lang) => {
        const rows = sortedRows(data[lang]);
        return (
          <section key={lang} aria-label={LANGUAGE_LABEL[lang]}>
            <h3 className="mb-1 flex items-center gap-2 text-sm font-medium">
              {LANGUAGE_LABEL[lang]}
              <span className="rounded-full border border-line px-1.5 text-micro font-normal text-soft">{data.running[lang] ? t("running") : t("not running")}</span>
            </h3>
            {rows.length === 0 ? (
              <p className="text-xs text-soft">{t(emptyMessage(lang, data))}</p>
            ) : (
              <div className="overflow-x-auto rounded-md border border-line">
                <table className="min-w-full text-left text-xs">
                  <thead className="bg-paper">
                    <tr>
                      <th className="border-b border-line px-2 py-1 font-medium">{t("Name")}</th>
                      <th className="border-b border-line px-2 py-1 font-medium">{t("Type")}</th>
                      <th className="border-b border-line px-2 py-1 font-medium">{t("Size")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((v) => (
                      <tr key={v.name} className="odd:bg-card">
                        <td className="border-t border-line px-2 py-1 font-mono">{v.name}</td>
                        <td className="border-t border-line px-2 py-1">{v.type}</td>
                        <td className="border-t border-line px-2 py-1">{sizeText(v)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      })}
      {total(data) > 0 && <p className="text-xs text-soft">{t("{n} variables in all.", { n: total(data) })}</p>}
    </div>
  );
}
