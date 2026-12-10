"use client";

import { useEffect, useState } from "react";
import { getToolCatalog, getToolSchema, type ToolCatalog, type ToolSchema } from "@/lib/api";
import { Card, alertError, chipBox, chipWarn, inputCls } from "@/components/settings/ui";
import { argumentRows, isUsable, statusLabel } from "@/lib/tool-catalog";
import { useI18n } from "@/lib/i18n";

const PAGE = 40;

/** The specialist tools the agent can call (search by words, filter by whether they can run here), and what each one takes. Read-only. */
export function ToolCatalogCard() {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const [typed, setTyped] = useState("");
  const [status, setStatus] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [data, setData] = useState<ToolCatalog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [schema, setSchema] = useState<ToolSchema | null>(null);
  const [schemaError, setSchemaError] = useState<string | null>(null);

  useEffect(() => {
    const id = setTimeout(() => {
      setQ(typed);
      setLimit(PAGE);
    }, 300);
    return () => clearTimeout(id);
  }, [typed]);

  useEffect(() => {
    let current = true;
    getToolCatalog(q, status, 0, limit)
      .then((r) => {
        if (current) {
          setData(r);
          setError(null);
        }
      })
      .catch((e) => {
        if (current) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      current = false;
    };
  }, [q, status, limit]);

  const show = (name: string) => {
    if (open === name) {
      setOpen(null);
      return;
    }
    setOpen(name);
    setSchema(null);
    setSchemaError(null);
    getToolSchema(name)
      .then(setSchema)
      .catch((e) => setSchemaError(e instanceof Error ? e.message : String(e)));
  };

  const statuses = Object.keys(data?.statuses ?? {}).sort();

  return (
    <Card
      hint={t("The specialist tools the agent can call. A tool marked as not ready cannot run on this computer, so the agent is not offered it.")}
    >
      <div className="grid gap-3 sm:grid-cols-[1fr_14rem]">
        <input
          type="search"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          placeholder={t("Search tools by name or description")}
          aria-label={t("Search tools by name or description")}
          className={inputCls}
        />
        <select value={status} onChange={(e) => { setStatus(e.target.value); setLimit(PAGE); }} aria-label={t("Status")} className={inputCls}>
          <option value="">{t("All statuses")}</option>
          {statuses.map((s) => (
            <option key={s} value={s}>
              {t(statusLabel(s))} ({data?.statuses[s]})
            </option>
          ))}
        </select>
      </div>
      {error && <div className={alertError}>{error}</div>}
      {!data && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {data && data.total === 0 && <p className="text-sm text-soft">{t("No tool catalog was found on this computer.")}</p>}
      {data && data.total > 0 && (
        <>
          <p className="text-xs text-soft">{t("{matched} of {total} tools", { matched: data.matched, total: data.total })}</p>
          <ul className="space-y-2">
            {data.tools.map((tool) => (
              <li key={tool.name} className="rounded-md border border-line px-3 py-2">
                <button type="button" onClick={() => show(tool.name)} aria-expanded={open === tool.name} className="w-full text-left">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium">{tool.name}</span>
                    <span className={isUsable(tool.status) ? chipBox : chipWarn}>{t(statusLabel(tool.status))}</span>
                    <span className="text-xs text-soft">{t("{r} required, {o} optional", { r: tool.required, o: tool.optional })}</span>
                  </div>
                  {open !== tool.name && <p className="mt-0.5 line-clamp-2 text-xs text-soft">{tool.description}</p>}
                </button>
                {open === tool.name && (
                  <div className="mt-2 space-y-2 border-t border-line pt-2">
                    {schemaError && <div className={alertError}>{schemaError}</div>}
                    {!schema && !schemaError && <p className="text-xs text-soft">{t("Loading…")}</p>}
                    {schema && schema.name === tool.name && (
                      <>
                        <p className="whitespace-pre-wrap text-sm">{schema.description}</p>
                        <p className="text-xs text-soft">{schema.module}</p>
                        {argumentRows(schema).length === 0 ? (
                          <p className="text-xs text-soft">{t("This tool takes no arguments.")}</p>
                        ) : (
                          <table className="w-full text-left text-xs">
                            <thead>
                              <tr className="text-soft">
                                <th className="py-1 pr-3 font-normal">{t("Argument")}</th>
                                <th className="py-1 pr-3 font-normal">{t("Type")}</th>
                                <th className="py-1 pr-3 font-normal">{t("Needed")}</th>
                                <th className="py-1 font-normal">{t("Default")}</th>
                              </tr>
                            </thead>
                            <tbody>
                              {argumentRows(schema).map((r) => (
                                <tr key={r.name} className="border-t border-line">
                                  <td className="py-1 pr-3 font-mono">{r.name}</td>
                                  <td className="py-1 pr-3">{r.type}</td>
                                  <td className="py-1 pr-3">{r.required ? t("Required") : t("Optional")}</td>
                                  <td className="py-1 font-mono">{r.default}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        )}
                      </>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
          {data.matched > data.tools.length && (
            <button type="button" onClick={() => setLimit(limit + PAGE)} className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent">
              {t("Show more")}
            </button>
          )}
        </>
      )}
    </Card>
  );
}
