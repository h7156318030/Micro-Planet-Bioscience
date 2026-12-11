"use client";

import { useEffect, useState } from "react";
import { getInstitutionalAccess, saveInstitutionalAccess, type InstitutionalConfig } from "@/lib/api";
import { Card, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Settings card for University / Institute EZproxy & OpenURL literature access. */
export function InstitutionalAccessCard() {
  const { t } = useI18n();
  const [cfg, setCfg] = useState<InstitutionalConfig>({ institution_name: "", ezproxy_prefix: "", openurl_base: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    getInstitutionalAccess()
      .then(setCfg)
      .catch(() => {});
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      const saved = await saveInstitutionalAccess(cfg);
      setCfg(saved);
      setMsg(t("Institutional access settings saved locally."));
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={t("Institutional literature access (EZproxy / OpenURL)")}
      hint={t("Configure your university or hospital library EZproxy prefix or OpenURL resolver to open paywalled journal articles directly via your institutional subscription. Stored locally only.")}
    >
      <form onSubmit={save} className="space-y-3 text-sm">
        <label className="block">
          <span className="text-xs text-soft">{t("Institution name (optional)")}</span>
          <input
            value={cfg.institution_name}
            onChange={(e) => setCfg({ ...cfg, institution_name: e.target.value })}
            placeholder={t("e.g., University Medical Library")}
            className={`mt-1 ${inputCls}`}
          />
        </label>
        <label className="block">
          <span className="text-xs text-soft">{t("EZproxy prefix URL")}</span>
          <input
            value={cfg.ezproxy_prefix}
            onChange={(e) => setCfg({ ...cfg, ezproxy_prefix: e.target.value })}
            placeholder="https://ezproxy.example.edu/login?url="
            className={`mt-1 ${inputCls}`}
          />
        </label>
        <label className="block">
          <span className="text-xs text-soft">{t("OpenURL link resolver base URL")}</span>
          <input
            value={cfg.openurl_base}
            onChange={(e) => setCfg({ ...cfg, openurl_base: e.target.value })}
            placeholder="https://resolver.example.edu/openurl"
            className={`mt-1 ${inputCls}`}
          />
        </label>
        <div className="flex items-center gap-3">
          <button type="submit" disabled={busy} className="rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-white dark:text-black disabled:opacity-50">
            {busy ? t("Saving…") : t("Save")}
          </button>
          {msg && <span className="text-xs text-accent">{msg}</span>}
          {err && <span className="text-xs text-warn">{err}</span>}
        </div>
      </form>
    </Card>
  );
}
