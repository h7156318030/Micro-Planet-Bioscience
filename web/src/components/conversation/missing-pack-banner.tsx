"use client";

import { useEffect, useRef, useState } from "react";
import { getOptional, installOptionalPack, type AgentEvent } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export type PackHint = { module: string; packId: string; title: string; downloadMb: number };

const PACK_META: Record<string, { title: string; downloadMb: number }> = {
  analysis: { title: "Analysis & Plotting Pack", downloadMb: 120 },
  "office-extra": { title: "Extended Office & PDF Reading Pack", downloadMb: 85 },
  genomics: { title: "Genomics, Single-Cell & Cheminformatics Pack", downloadMb: 190 },
  "literature-ai": { title: "ToolUniverse 2700+, Voice & Browser Automation Pack", downloadMb: 140 },
  "singlecell-extra": { title: "Advanced Bio-Modeling & Drug Discovery Pack", downloadMb: 160 },
};

const MODULE_MAP: Record<string, { packId: string; title: string; downloadMb: number }> = {
  matplotlib: { packId: "analysis", ...PACK_META.analysis },
  pylab: { packId: "analysis", ...PACK_META.analysis },
  scipy: { packId: "analysis", ...PACK_META.analysis },
  sklearn: { packId: "analysis", ...PACK_META.analysis },
  "scikit-learn": { packId: "analysis", ...PACK_META.analysis },
  statsmodels: { packId: "analysis", ...PACK_META.analysis },
  lifelines: { packId: "analysis", ...PACK_META.analysis },
  seaborn: { packId: "analysis", ...PACK_META.analysis },
  plotly: { packId: "analysis", ...PACK_META.analysis },
  pptx: { packId: "office-extra", ...PACK_META["office-extra"] },
  "python-pptx": { packId: "office-extra", ...PACK_META["office-extra"] },
  xlsxwriter: { packId: "office-extra", ...PACK_META["office-extra"] },
  fitz: { packId: "office-extra", ...PACK_META["office-extra"] },
  pymupdf: { packId: "office-extra", ...PACK_META["office-extra"] },
  pdfplumber: { packId: "office-extra", ...PACK_META["office-extra"] },
  reportlab: { packId: "office-extra", ...PACK_META["office-extra"] },
  scanpy: { packId: "genomics", ...PACK_META.genomics },
  anndata: { packId: "genomics", ...PACK_META.genomics },
  pydeseq2: { packId: "genomics", ...PACK_META.genomics },
  gseapy: { packId: "genomics", ...PACK_META.genomics },
  rdkit: { packId: "genomics", ...PACK_META.genomics },
  primer3: { packId: "genomics", ...PACK_META.genomics },
  "primer3-py": { packId: "genomics", ...PACK_META.genomics },
  mygene: { packId: "genomics", ...PACK_META.genomics },
  tooluniverse: { packId: "literature-ai", ...PACK_META["literature-ai"] },
  edge_tts: { packId: "literature-ai", ...PACK_META["literature-ai"] },
  "edge-tts": { packId: "literature-ai", ...PACK_META["literature-ai"] },
  playwright: { packId: "literature-ai", ...PACK_META["literature-ai"] },
  decoupler: { packId: "singlecell-extra", ...PACK_META["singlecell-extra"] },
  pyranges: { packId: "singlecell-extra", ...PACK_META["singlecell-extra"] },
  pyhmmer: { packId: "singlecell-extra", ...PACK_META["singlecell-extra"] },
  tdc: { packId: "singlecell-extra", ...PACK_META["singlecell-extra"] },
  pytdc: { packId: "singlecell-extra", ...PACK_META["singlecell-extra"] },
  openbabel: { packId: "singlecell-extra", ...PACK_META["singlecell-extra"] },
};

const MOD_RE = /No module named ['"]([A-Za-z0-9_.-]+)['"]/;

function normMod(name: string): string {
  return name.replace(/[-_.]+/g, "-").toLowerCase();
}

export function detectMissingPackFromEvents(events: AgentEvent[]): PackHint | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const ev = events[i] as Record<string, unknown>;
    if (ev.type === "notice" && ev.kind === "missing_pack") {
      const packId = String(ev.pack_id ?? "").trim();
      const mod = String(ev.module ?? "").trim().toLowerCase();
      const byPack = PACK_META[packId];
      if (byPack) {
        return { module: mod || packId, packId, ...byPack };
      }
      const byMod = MODULE_MAP[mod] ?? MODULE_MAP[normMod(mod)];
      if (byMod) {
        return { module: mod, ...byMod };
      }
    }
    const txt = String(ev.text ?? ev.output ?? ev.error ?? "");
    const m = MOD_RE.exec(txt);
    if (!m) continue;
    const mod = m[1].split(".")[0].toLowerCase();
    const info = MODULE_MAP[mod] ?? MODULE_MAP[normMod(mod)];
    if (info) return { module: mod, ...info };
  }
  return null;
}

const POLL_MS = 1500;

/** Inline one-click scientific pack installer surfaced automatically when a run hits ModuleNotFoundError. */
export function MissingPackBanner({
  events,
  onRetry,
  onResume,
}: {
  events: AgentEvent[];
  onRetry?: () => void;
  onResume?: () => void;
}) {
  const { t } = useI18n();
  const [mirror, setMirror] = useState("official");
  const [state, setState] = useState<"idle" | "installing" | "failed">("idle");
  const [logTail, setLogTail] = useState<string[]>([]);
  const [errorMsg, setErrorMsg] = useState("");
  const [dismissed, setDismissed] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const resumeRef = useRef(onResume ?? onRetry);
  resumeRef.current = onResume ?? onRetry;

  const stopPolling = () => {
    if (pollRef.current !== null) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  useEffect(() => {
    return () => stopPolling();
  }, []);

  const hint = detectMissingPackFromEvents(events);
  if (!hint || dismissed) return null;

  const checkJob = async () => {
    try {
      const listing = await getOptional();
      const job = listing.jobs?.python;
      if (!job) return;
      const lines = Array.isArray(job.log) ? job.log : [];
      if (lines.length > 0) setLogTail(lines.slice(-8));
      if (job.state === "done") {
        stopPolling();
        setState("idle");
        setDismissed(true);
        resumeRef.current?.();
      } else if (job.state === "failed") {
        stopPolling();
        setState("failed");
        setErrorMsg(lines.slice(-8).join("\n") || t("Pack installation failed."));
      }
    } catch (e) {
      stopPolling();
      setState("failed");
      setErrorMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const installAndResume = async () => {
    stopPolling();
    setState("installing");
    setErrorMsg("");
    setLogTail([]);
    try {
      const res = await installOptionalPack(hint.packId, mirror);
      const initialLog = Array.isArray(res.log) ? res.log : [];
      if (initialLog.length > 0) setLogTail(initialLog.slice(-8));
      if (res.state === "done") {
        setState("idle");
        setDismissed(true);
        resumeRef.current?.();
        return;
      }
      if (res.state === "failed") {
        setState("failed");
        setErrorMsg(initialLog.slice(-8).join("\n") || t("Pack installation failed."));
        return;
      }
      pollRef.current = setInterval(() => {
        void checkJob();
      }, POLL_MS);
    } catch (e) {
      setState("failed");
      setErrorMsg(e instanceof Error ? e.message : String(e));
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
            disabled={state === "installing"}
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
            onClick={() => void installAndResume()}
            className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-white dark:text-black disabled:opacity-50"
          >
            {state === "installing" ? t("Installing & Resuming…") : t("Install & Resume")}
          </button>
          <button
            type="button"
            aria-label={t("Dismiss")}
            onClick={() => {
              stopPolling();
              setDismissed(true);
            }}
            className="px-1.5 py-1 text-soft hover:text-ink"
          >
            ✕
          </button>
        </div>
      </div>
      {state === "installing" && (
        <div className="mt-2 space-y-1">
          <p className="text-soft">
            {t("Installing {pack} in the background; task will resume automatically once ready.", { pack: t(hint.title) })}
          </p>
          {logTail.length > 0 && (
            <pre className="max-h-28 overflow-y-auto whitespace-pre-wrap rounded border border-line bg-paper p-2 font-mono text-[11px] text-soft">
              {logTail.slice(-4).join("\n")}
            </pre>
          )}
        </div>
      )}
      {state === "failed" && errorMsg && (
        <pre role="alert" className="mt-2 max-h-36 overflow-y-auto whitespace-pre-wrap rounded border border-warn/40 bg-paper p-2 font-mono text-[11px] text-warn">
          {errorMsg}
        </pre>
      )}
    </div>
  );
}
