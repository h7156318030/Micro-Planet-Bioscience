"use client";

import { useState } from "react";
import { installOptionalPack, type AgentEvent } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type PackHint = { module: string; packId: string; title: string; downloadMb: number };

const MODULE_MAP: Record<string, { packId: string; title: string; downloadMb: number }> = {
  matplotlib: { packId: "analysis", title: "Analysis & Plotting Pack", downloadMb: 120 },
  scipy: { packId: "analysis", title: "Analysis & Plotting Pack", downloadMb: 120 },
  sklearn: { packId: "analysis", title: "Analysis & Plotting Pack", downloadMb: 120 },
  statsmodels: { packId: "analysis", title: "Analysis & Plotting Pack", downloadMb: 120 },
  lifelines: { packId: "analysis", title: "Analysis & Plotting Pack", downloadMb: 120 },
  seaborn: { packId: "analysis", title: "Analysis & Plotting Pack", downloadMb: 120 },
  scanpy: { packId: "genomics", title: "Genomics, Single-Cell & Cheminformatics Pack", downloadMb: 180 },
  anndata: { packId: "genomics", title: "Genomics, Single-Cell & Cheminformatics Pack", downloadMb: 180 },
  pydeseq2: { packId: "genomics", title: "Genomics, Single-Cell & Cheminformatics Pack", downloadMb: 180 },
  gseapy: { packId: "genomics", title: "Genomics, Single-Cell & Cheminformatics Pack", downloadMb: 180 },
  rdkit: { packId: "genomics", title: "Genomics, Single-Cell & Cheminformatics Pack", downloadMb: 180 },
  primer3: { packId: "genomics", title: "Genomics, Single-Cell & Cheminformatics Pack", downloadMb: 180 },
  pptx: { packId: "office-extra", title: "Extended Office, PDF Annotation & ToolUniverse Pack", downloadMb: 150 },
  xlsxwriter: { packId: "office-extra", title: "Extended Office, PDF Annotation & ToolUniverse Pack", downloadMb: 150 },
  fitz: { packId: "office-extra", title: "Extended Office, PDF Annotation & ToolUniverse Pack", downloadMb: 150 },
  pymupdf: { packId: "office-extra", title: "Extended Office, PDF Annotation & ToolUniverse Pack", downloadMb: 150 },
  tooluniverse: { packId: "office-extra", title: "Extended Office, PDF Annotation & ToolUniverse Pack", downloadMb: 150 },
};

const MOD_RE = /No module named ['"]([A-Za-z0-9_.-]+)['"]/;

export function detectMissingPackFromEvents(events: AgentEvent[]): PackHint | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const ev = events[i] as Record<string, unknown>;
    const txt = String(ev.text ?? ev.output ?? ev.error ?? "");
    const m = MOD_RE.exec(txt);
    if (!m) continue;
    const mod = m[1].split(".")[0].toLowerCase();
    const info = MODULE_MAP[mod];
    if (info) return { module: mod, ...info };
  }
  return null;
}

/** Inline one-click scientific pack installer surfaced automatically when a run hits ModuleNotFoundError. */
export function MissingPackBanner({
  events,
  onRetry,
}: {
  events: AgentEvent[];
  onRetry?: () => void;
}) {
  const { t } = useI18n();
  const [mirror, setMirror] = useState("official");
  const [state, setState] = useState<"idle" | "installing" | "started" | "error">("idle");
  const [msg, setMsg] = useState("");
  const [dismissed, setDismissed] = useState(false);

  const hint = detectMissingPackFromEvents(events);
  if (!hint || dismissed) return null;

  const install = async () => {
    setState("installing");
    setMsg("");
    try {
      await installOptionalPack(hint.packId, mirror);
      setState("started");
      setMsg(t("Installing {pack} in the background. Once finished, click Retry to continue.", { pack: t(hint.title) }));
    } catch (e) {
      setState("error");
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="mt-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-ink">
          <span className="font-semibold">{t("Missing Python package detected:")}</span>{" "}
          <code className="rounded bg-paper px-1 py-0.5 font-mono">{hint.module}</code>{" "}
          ({t(hint.title)}, ~{hint.downloadMb} MB)
        </p>
        <div className="flex flex-wrap items-center gap-1.5">
          <select
            aria-label={t("Download source")}
            value={mirror}
            onChange={(e) => setMirror(e.target.value)}
            className="rounded border border-line bg-paper px-2 py-1 text-xs"
          >
            <option value="official">{t("Official PyPI (pypi.org)")}</option>
            <option value="tuna">{t("Tsinghua Mirror (China, fast)")}</option>
            <option value="aliyun">{t("Aliyun Mirror (China, fast)")}</option>
          </select>
          <button
            type="button"
            disabled={state === "installing"}
            onClick={() => void install()}
            className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-white dark:text-black disabled:opacity-50"
          >
            {state === "installing" ? t("Starting…") : t("Install pack now")}
          </button>
          {state === "started" && onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="rounded-md border border-line bg-paper px-2.5 py-1 text-xs hover:bg-card"
            >
              {t("Retry task")}
            </button>
          )}
          <button type="button" onClick={() => setDismissed(true)} className="px-1.5 py-1 text-soft hover:text-ink">
            ✕
          </button>
        </div>
      </div>
      {msg && <p className={`mt-1.5 ${state === "error" ? "text-warn" : "text-soft"}`}>{msg}</p>}
    </div>
  );
}
