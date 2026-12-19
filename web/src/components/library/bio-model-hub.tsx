"use client";

import { useEffect, useState } from "react";
import { getBioHubModels, probeBioHubModel, type BioHubModel } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cardBox } from "@/components/settings/ui";

export function BioModelHub() {
  const { t } = useI18n();
  const [models, setModels] = useState<BioHubModel[]>([]);
  const [probing, setProbing] = useState<string | null>(null);
  const [probeMsg, setProbeMsg] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    getBioHubModels()
      .then((r) => setModels(r.models))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, []);

  const probe = async (id: string) => {
    setProbing(id);
    try {
      const r = await probeBioHubModel(id);
      setProbeMsg((prev) => ({
        ...prev,
        [id]: r.ok ? `${t("Online")} · ${r.latency_ms ?? 0} ms` : `${t(r.status)}${r.error ? `: ${r.error}` : ""}`,
      }));
    } catch (e) {
      setProbeMsg((prev) => ({ ...prev, [id]: e instanceof Error ? e.message : String(e) }));
    } finally {
      setProbing(null);
    }
  };

  return (
    <section className={cardBox}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-medium">{t("2026 Bio-Model Hub")}</h3>
          <p className="mt-0.5 text-xs text-soft">
            {t("Zero-bloat adapters for structure, DNA, protein, therapeutics, and single-cell foundation models. No multi-GB weights bundled locally.")}
          </p>
        </div>
      </div>
      {err && <p className="mb-2 text-xs text-warn">{err}</p>}
      <ul className="grid gap-3 sm:grid-cols-2">
        {models.map((m) => (
          <li key={m.id} className="rounded-xl border border-line bg-surface p-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-sm font-medium">{m.name}</p>
                <p className="text-[11px] text-soft">{m.modality} · {m.provider}</p>
              </div>
              <span
                className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                  m.status === "ready" ? "bg-accent/15 text-accent" : "bg-codebg text-soft"
                }`}
              >
                {t(m.status)}
              </span>
            </div>
            <p className="mt-2 text-xs text-soft">{m.description}</p>
            <p className="mt-1.5 text-[11px] text-soft">{m.note}</p>
            <div className="mt-2.5 flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => void probe(m.id)}
                disabled={probing === m.id}
                className="rounded-lg border border-line bg-card px-2.5 py-1 text-xs hover:border-accent disabled:opacity-50"
              >
                {probing === m.id ? t("Probing…") : t("Test connection")}
              </button>
              {probeMsg[m.id] && <span className="truncate text-[11px] text-soft">{probeMsg[m.id]}</span>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
