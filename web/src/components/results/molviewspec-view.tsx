"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { Artifact } from "@/lib/api";
import { parseMvsjScene, resolveMvsjStructureUrl, type ParsedMvsj } from "@/lib/api/export-v2";
import { useFileText } from "@/components/results/viewers";
import { useI18n } from "@/lib/i18n";

type ThreeDmolViewer = {
  addModel: (data: string, format: string) => void;
  setStyle: (sel: Record<string, unknown>, style: Record<string, unknown>) => void;
  addStyle?: (sel: Record<string, unknown>, style: Record<string, unknown>) => void;
  addSurface?: (type: unknown, style: Record<string, unknown>, sel?: Record<string, unknown>) => void;
  removeAllSurfaces?: () => void;
  addLabel?: (text: string, options: Record<string, unknown>, sel?: Record<string, unknown>) => void;
  removeAllLabels?: () => void;
  setBackgroundColor?: (color: string) => void;
  pngURI?: () => string;
  zoomTo: () => void;
  render: () => void;
};

type ThreeDmol = {
  createViewer: (el: HTMLElement, cfg?: Record<string, unknown>) => ThreeDmolViewer;
  SurfaceType?: { VDW?: unknown };
};

let loading3Dmol: Promise<ThreeDmol> | null = null;
function loadBundled3Dmol(): Promise<ThreeDmol> {
  if (loading3Dmol) return loading3Dmol;
  loading3Dmol = new Promise<ThreeDmol>((resolve, reject) => {
    const w = window as unknown as { $3Dmol?: ThreeDmol };
    if (w.$3Dmol) return resolve(w.$3Dmol);
    const s = document.createElement("script");
    s.src = "/vendor/3Dmol-2.5.4.min.js";
    s.onload = () => (w.$3Dmol ? resolve(w.$3Dmol) : reject(new Error("3Dmol did not load")));
    s.onerror = () => reject(new Error("Bundled 3Dmol.js could not be loaded"));
    document.head.appendChild(s);
  });
  return loading3Dmol;
}

function downloadBlob(filename: string, content: string, mime: string) {
  const url = URL.createObjectURL(new Blob([content], { type: `${mime};charset=utf-8` }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Interactive MolViewSpec v1 (.mvsj) viewer using bundled 3Dmol.js and SSRF-safe structure proxy. */
export function MolViewSpecView({ file, sceneJson }: { file: Artifact; sceneJson?: string }) {
  const { t } = useI18n();
  const got = useFileText(sceneJson ? "" : file.path);
  const rawText = sceneJson ?? got?.text;
  const box = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<ThreeDmolViewer | null>(null);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [loadingStruct, setLoadingStruct] = useState(false);

  const parsedResult = useMemo<{ parsed?: ParsedMvsj; error?: string }>(() => {
    if (!rawText) return {};
    try {
      return { parsed: parseMvsjScene(rawText) };
    } catch (e) {
      return { error: e instanceof Error ? e.message : String(e) };
    }
  }, [rawText]);

  useEffect(() => {
    const parsed = parsedResult.parsed;
    if (!parsed || !box.current) return;
    let alive = true;
    setRenderError(null);
    setLoadingStruct(true);

    let proxiedUrl: string;
    try {
      proxiedUrl = resolveMvsjStructureUrl(parsed.structureUrl);
    } catch (e) {
      setRenderError(e instanceof Error ? e.message : String(e));
      setLoadingStruct(false);
      return;
    }

    Promise.all([
      fetch(proxiedUrl).then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.text();
      }),
      loadBundled3Dmol(),
    ])
      .then(([structText, mol]) => {
        if (!alive || !box.current) return;
        box.current.innerHTML = "";
        const viewer = mol.createViewer(box.current, { backgroundColor: "#ffffff" });
        viewer.addModel(structText, parsed.format);

        if (parsed.representation === "stick") {
          viewer.setStyle({}, { stick: { radius: 0.18, color: parsed.color } });
        } else if (parsed.representation === "sphere") {
          viewer.setStyle({}, { sphere: { scale: 0.45, color: parsed.color } });
        } else if (parsed.representation === "surface") {
          viewer.setStyle({}, { cartoon: { color: parsed.color, opacity: 0.85 } });
          viewer.addSurface?.(mol.SurfaceType?.VDW ?? 1, { opacity: 0.7, color: parsed.color }, {});
        } else {
          viewer.setStyle({}, { cartoon: { color: parsed.color } });
        }

        viewer.removeAllLabels?.();
        for (const h of parsed.highlights) {
          const sel: Record<string, unknown> = { resi: [h.residue] };
          if (h.chain) sel.chain = h.chain;
          viewer.addStyle?.(sel, {
            stick: { color: h.color, radius: 0.24 },
            sphere: { scale: 0.34, color: h.color },
          });
          if (h.label) {
            viewer.addLabel?.(
              h.label,
              { fontColor: "#111827", backgroundColor: "#fef3c7", borderThickness: 1, fontSize: 11 },
              sel,
            );
          }
        }

        viewer.zoomTo();
        viewer.render();
        viewerRef.current = viewer;
      })
      .catch((e) => {
        if (alive) setRenderError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (alive) setLoadingStruct(false);
      });

    return () => {
      alive = false;
    };
  }, [parsedResult.parsed]);

  if (!sceneJson && !got) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (!sceneJson && got?.error) return <p className="p-4 text-sm text-warn">{got.error}</p>;
  if (parsedResult.error) return <p className="p-4 text-sm text-warn">{parsedResult.error}</p>;
  const parsed = parsedResult.parsed;
  if (!parsed) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;

  const exportPng = () => {
    const uri = viewerRef.current?.pngURI?.();
    if (!uri) return;
    const a = document.createElement("a");
    a.href = uri;
    a.download = `${file.name.replace(/\.[^.]+$/, "")}_mvsj.png`;
    a.click();
  };

  const downloadMvsj = () => {
    if (!rawText) return;
    const outName = file.name.toLowerCase().endsWith(".mvsj") ? file.name : `${file.name.replace(/\.[^.]+$/, "")}.mvsj`;
    downloadBlob(outName, rawText, "application/json");
  };

  return (
    <div className="flex h-full min-h-[60vh] flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-panel px-3 py-2 text-xs">
        <span className="font-medium text-ink">{parsed.title}</span>
        <span className="rounded bg-card px-1.5 py-0.5 font-mono text-micro text-soft">
          MolViewSpec v{parsed.version} · {parsed.format.toUpperCase()}
        </span>
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              viewerRef.current?.zoomTo();
              viewerRef.current?.render();
            }}
            className="rounded-md border border-line bg-card px-2 py-1 text-soft hover:text-ink"
          >
            {t("Reset view")}
          </button>
          <button
            type="button"
            onClick={downloadMvsj}
            className="rounded-md border border-line bg-card px-2 py-1 font-medium text-ink hover:bg-paper-2"
          >
            {t("Download .mvsj")}
          </button>
          <button
            type="button"
            onClick={exportPng}
            className="rounded-md border border-line bg-card px-2 py-1 font-medium text-ink hover:bg-paper-2"
          >
            {t("Export PNG")}
          </button>
        </div>
      </div>

      {renderError ? (
        <div className="p-4 text-sm text-warn">{renderError}</div>
      ) : (
        <div className="relative min-h-[55vh] flex-1">
          {loadingStruct && (
            <div className="absolute inset-0 z-10 grid place-items-center bg-card/70 text-xs text-soft">
              {t("Loading structure…")}
            </div>
          )}
          <div ref={box} className="h-full min-h-[55vh] w-full" />
        </div>
      )}

      {(parsed.highlights.length > 0 || parsed.labels.length > 0) && (
        <div className="flex flex-wrap items-center gap-1.5 border-t border-line bg-panel px-3 py-2 text-xs">
          <span className="text-soft">{t("Highlighted residues")}:</span>
          {parsed.highlights.map((h, i) => (
            <span
              key={`${h.residue}-${i}`}
              className="inline-flex items-center gap-1 rounded-full border border-line bg-card px-2 py-0.5 font-mono text-micro"
            >
              <span className="inline-block h-2 w-2 rounded-full" style={{ backgroundColor: h.color }} />
              {h.chain ? `${h.chain}:` : ""}
              {h.compId ? `${h.compId} ` : ""}
              {h.residue}
              {h.label ? ` (${h.label})` : ""}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
