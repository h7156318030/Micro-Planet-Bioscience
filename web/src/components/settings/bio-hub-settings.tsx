"use client";

import { useEffect, useState } from "react";
import {
  configureBioHubModel,
  getBioHubModels,
  probeBioHubModel,
  type BioHubModel,
} from "@/lib/api/bio-hub";
import { useI18n } from "@/lib/i18n";
import {
  btnDanger,
  btnPrimary,
  btnSecondaryHover,
  btnSmall,
  Card,
  inputCls,
} from "@/components/settings/ui";

type DraftMap = Record<string, { endpoint: string; apiKey: string }>;

export function BioHubSettingsCard() {
  const { t } = useI18n();
  const [models, setModels] = useState<BioHubModel[]>([]);
  const [drafts, setDrafts] = useState<DraftMap>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<Record<string, { ok: boolean; text: string }>>({});
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    getBioHubModels()
      .then((r) => {
        setModels(r.models);
        const initial: DraftMap = {};
        for (const m of r.models) {
          initial[m.id] = { endpoint: m.endpoint ?? "", apiKey: "" };
        }
        setDrafts(initial);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, []);

  const updateDraft = (id: string, patch: Partial<{ endpoint: string; apiKey: string }>) => {
    setDrafts((prev) => ({
      ...prev,
      [id]: { endpoint: prev[id]?.endpoint ?? "", apiKey: prev[id]?.apiKey ?? "", ...patch },
    }));
  };

  const replaceModel = (updated: BioHubModel) => {
    setModels((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    updateDraft(updated.id, { endpoint: updated.endpoint ?? "", apiKey: "" });
  };

  const saveModel = async (m: BioHubModel) => {
    const d = drafts[m.id] ?? { endpoint: "", apiKey: "" };
    setBusy(`save:${m.id}`);
    setMsg((prev) => {
      const copy = { ...prev };
      delete copy[m.id];
      return copy;
    });
    try {
      const res = await configureBioHubModel(m.id, {
        endpoint: d.endpoint.trim(),
        ...(d.apiKey.trim() ? { api_key: d.apiKey.trim() } : {}),
      });
      replaceModel(res.model);
      setMsg((prev) => ({ ...prev, [m.id]: { ok: true, text: t("Saved") } }));
    } catch (e) {
      setMsg((prev) => ({
        ...prev,
        [m.id]: { ok: false, text: e instanceof Error ? e.message : String(e) },
      }));
    } finally {
      setBusy(null);
    }
  };

  const clearKey = async (m: BioHubModel) => {
    setBusy(`clear:${m.id}`);
    try {
      const res = await configureBioHubModel(m.id, { clear_key: true });
      replaceModel(res.model);
      setMsg((prev) => ({ ...prev, [m.id]: { ok: true, text: t("API key cleared") } }));
    } catch (e) {
      setMsg((prev) => ({
        ...prev,
        [m.id]: { ok: false, text: e instanceof Error ? e.message : String(e) },
      }));
    } finally {
      setBusy(null);
    }
  };

  const testModel = async (m: BioHubModel) => {
    setBusy(`probe:${m.id}`);
    try {
      const r = await probeBioHubModel(m.id);
      setMsg((prev) => ({
        ...prev,
        [m.id]: {
          ok: r.ok,
          text: r.ok
            ? `${t("Online")} · ${r.latency_ms ?? 0} ms`
            : `${t(r.status)}${r.error ? `: ${r.error}` : ""}`,
        },
      }));
    } catch (e) {
      setMsg((prev) => ({
        ...prev,
        [m.id]: { ok: false, text: e instanceof Error ? e.message : String(e) },
      }));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card
      title={t("2026 Bio-Model Hub")}
      hint={t("Configure endpoint URLs and API keys for biomedical foundation models. Keys are stored locally and masked in responses.")}
    >
      <p className="text-xs text-soft">
        {t("Configure endpoint URLs and API keys for external foundation model adapters. Credentials stay on this computer.")}
      </p>
      {err && <p className="text-xs text-warn">{err}</p>}
      <div className="space-y-3">
        {models.map((m) => {
          const d = drafts[m.id] ?? { endpoint: "", apiKey: "" };
          const statusMsg = msg[m.id];
          const isSaving = busy === `save:${m.id}`;
          const isClearing = busy === `clear:${m.id}`;
          const isProbing = busy === `probe:${m.id}`;
          return (
            <div key={m.id} className="space-y-2.5 rounded-lg border border-line bg-paper p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium">{m.name}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        m.status === "ready" ? "bg-accent/15 text-accent" : "bg-codebg text-soft"
                      }`}
                    >
                      {t(m.status)}
                    </span>
                  </div>
                  <p className="text-[11px] text-soft">
                    {t(m.modality)} · {t(m.provider)}
                  </p>
                </div>
                <a
                  href={m.docs_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-xs text-accent hover:underline"
                >
                  {t("Docs")}
                </a>
              </div>

              <div className="grid gap-2 sm:grid-cols-2">
                <label className="block space-y-1">
                  <span className="text-xs text-soft">{t("Endpoint URL")}</span>
                  <input
                    type="url"
                    value={d.endpoint}
                    onChange={(e) => updateDraft(m.id, { endpoint: e.target.value })}
                    placeholder={m.default_endpoint || m.env_endpoint || "https://..."}
                    className={inputCls}
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-xs text-soft">
                    {t("API key")}
                    {m.key_preview ? ` (${m.key_preview})` : ""}
                  </span>
                  <input
                    type="password"
                    value={d.apiKey}
                    onChange={(e) => updateDraft(m.id, { apiKey: e.target.value })}
                    placeholder={
                      m.key_preview
                        ? t("Key saved — enter new value to replace")
                        : m.env_key
                    }
                    className={inputCls}
                  />
                </label>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void saveModel(m)}
                    disabled={busy !== null}
                    className={btnPrimary}
                  >
                    {isSaving ? t("Saving…") : t("Save")}
                  </button>
                  <button
                    type="button"
                    onClick={() => void testModel(m)}
                    disabled={busy !== null}
                    className={btnSecondaryHover}
                  >
                    {isProbing ? t("Probing…") : t("Test connection")}
                  </button>
                  {(m.key_configured || m.has_key) && (
                    <button
                      type="button"
                      onClick={() => void clearKey(m)}
                      disabled={busy !== null}
                      className={`${btnDanger} ${btnSmall}`}
                    >
                      {isClearing ? t("Clearing…") : t("Clear key")}
                    </button>
                  )}
                </div>
                {statusMsg && (
                  <span className={`text-xs ${statusMsg.ok ? "text-accent" : "text-warn"}`}>
                    {statusMsg.text}
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
