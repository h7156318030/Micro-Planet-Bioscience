"use client";

import { useEffect, useRef, useState } from "react";
import { addComment, fileUrl, listComments, type Artifact, type Comment } from "@/lib/api";
import { exportMvsj } from "@/lib/api/export-v2";
import { parseSpot, spotFromClick, spotQuote, type Spot } from "@/lib/figure-spot";
import { CodeBlock } from "@/components/conversation/code";
import { Markdown } from "@/components/ui/markdown";
import { useI18n } from "@/lib/i18n";

/** Native renderers for the scientific files a result can be (2026-11-13, benchmark: Claude Science renders proteins, alignments and
 *  notebooks in place). Each one reads the file and shows it in its own form; the raw text stays one click away in the preview. */

export const NOTEBOOK_EXTS = ["ipynb"];
export const ALIGNMENT_EXTS = ["fa", "fasta", "fas", "faa", "fna", "aln"];
export const STRUCTURE_EXTS = ["pdb", "cif", "mmcif", "sdf", "mol", "mol2", "xyz"];

/** The text of a result file, read once per path. */
export function useFileText(path: string) {
  const [state, setState] = useState<{ path: string; text?: string; error?: string } | null>(null);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    fetch(fileUrl(path))
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.text();
      })
      .then((text) => alive && setState({ path, text }))
      .catch((e) => alive && setState({ path, error: e instanceof Error ? e.message : String(e) }));
    return () => {
      alive = false;
    };
  }, [path]);
  return state && state.path === path ? state : null;
}

const ANSI = /\u001b\[[0-9;]*m/g;
const joined = (v: unknown) => (Array.isArray(v) ? v.join("") : typeof v === "string" ? v : "");

type Cell = { cell_type?: string; source?: unknown; outputs?: Array<Record<string, unknown>> };

/** A Jupyter notebook: markdown cells rendered, code cells with their outputs (text, tables as text, pictures, errors). */
export function NotebookView({ file }: { file: Artifact }) {
  const { t } = useI18n();
  const got = useFileText(file.path);
  if (!got) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (got.error) return <p className="p-4 text-sm text-warn">{got.error}</p>;
  let cells: Cell[] = [];
  try {
    cells = (JSON.parse(got.text ?? "{}").cells ?? []) as Cell[];
  } catch {
    return <p className="p-4 text-sm text-warn">{t("This notebook could not be read.")}</p>;
  }
  return (
    <div className="space-y-4 p-4">
      {cells.map((c, i) => {
        const source = joined(c.source);
        if (c.cell_type === "markdown") {
          return (
            <div key={i} className="md">
              <Markdown>{source}</Markdown>
            </div>
          );
        }
        return (
          <div key={i} className="space-y-2">
            {source.trim() && <CodeBlock code={source} />}
            {(c.outputs ?? []).map((o, j) => {
              if (o.output_type === "stream") return <pre key={j} className="whitespace-pre-wrap rounded-md bg-codebg p-3 font-mono text-xs">{joined(o.text)}</pre>;
              if (o.output_type === "error") {
                // a traceback is a list of lines: each one ends a line, unlike stream text
                const trace = Array.isArray(o.traceback) ? o.traceback.map((l) => String(l)).join("\n") : joined(o.traceback);
                return <pre key={j} className="whitespace-pre-wrap rounded-md bg-codebg p-3 font-mono text-xs text-warn">{trace.replace(ANSI, "")}</pre>;
              }
              const data = (o.data ?? {}) as Record<string, unknown>;
              if (typeof data["image/png"] === "string") {
                return <img key={j} alt="" src={`data:image/png;base64,${data["image/png"]}`} className="max-w-full rounded-md border border-line" />;
              }
              if (typeof data["image/svg+xml"] === "string" || Array.isArray(data["image/svg+xml"])) {
                // as an image, so a script inside the SVG cannot run
                const svg = joined(data["image/svg+xml"]);
                return <img key={j} alt="" src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`} className="max-w-full" />;
              }
              const text = joined(data["text/plain"]);
              return text ? <pre key={j} className="whitespace-pre-wrap rounded-md bg-codebg p-3 font-mono text-xs">{text.replace(ANSI, "")}</pre> : null;
            })}
          </div>
        );
      })}
    </div>
  );
}

/** Residue colours by class, the usual scheme of alignment viewers: hydrophobic, polar, positive, negative, special, and nucleotides. */
const RESIDUE: Record<string, string> = {
  A: "#c8e6c9", V: "#c8e6c9", I: "#c8e6c9", L: "#c8e6c9", M: "#c8e6c9", F: "#c8e6c9", W: "#c8e6c9", C: "#c8e6c9",
  S: "#d8f3dc", T: "#d8f3dc", N: "#d8f3dc", Q: "#d8f3dc", Y: "#d8f3dc", H: "#d8f3dc",
  K: "#f9c6c6", R: "#f9c6c6",
  D: "#c9d6f8", E: "#c9d6f8",
  G: "#fde7b5", P: "#fde7b5",
  A_NT: "#c8e6c9", T_NT: "#d8f3dc", G_NT: "#fde7b5", C_NT: "#c9d6f8",
};

/** FASTA records (and aligned FASTA, where gaps are '-'). Sequences are shown in blocks of 60 columns with their names. */
export function parseFasta(text: string): { name: string; seq: string }[] {
  const out: { name: string; seq: string }[] = [];
  for (const line of text.split(/\r?\n/)) {
    if (line.startsWith(">")) out.push({ name: line.slice(1).trim(), seq: "" });
    else if (out.length && line.trim()) out[out.length - 1].seq += line.trim();
  }
  return out;
}

export function AlignmentView({ file }: { file: Artifact }) {
  const { t } = useI18n();
  const got = useFileText(file.path);
  if (!got) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (got.error) return <p className="p-4 text-sm text-warn">{got.error}</p>;
  const records = parseFasta(got.text ?? "");
  if (!records.length) return <p className="p-4 text-sm text-soft">{t("No sequences found in this file.")}</p>;
  const width = Math.max(...records.map((r) => r.seq.length));
  const nucleotide = records.every((r) => /^[ACGTUN\-]*$/i.test(r.seq));
  const block = 60;
  const blocks: number[] = [];
  for (let s = 0; s < width; s += block) blocks.push(s);
  const nameWidth = Math.min(28, Math.max(...records.map((r) => r.name.length)));
  return (
    <div className="space-y-4 overflow-x-auto p-4 font-mono text-xs leading-5">
      <p className="font-sans text-soft">{t("{n} sequences, {w} columns", { n: records.length, w: width })}</p>
      {blocks.map((start) => (
        <div key={start} className="space-y-0.5">
          {records.map((r, i) => (
            <div key={i} className="flex gap-3 whitespace-pre">
              <span className="shrink-0 truncate text-soft" style={{ width: `${nameWidth}ch` }}>{r.name}</span>
              <span>
                {r.seq.slice(start, start + block).split("").map((ch, k) => (
                  <span
                    key={k}
                    style={{ background: nucleotide ? RESIDUE[`${ch.toUpperCase()}_NT`] ?? "transparent" : RESIDUE[ch.toUpperCase()] ?? "transparent" }}
                  >
                    {ch}
                  </span>
                ))}
              </span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

type ThreeDmolViewer = {
  addModel: (data: string, format: string) => void;
  setStyle: (sel: Record<string, unknown>, style: Record<string, unknown>) => void;
  addStyle?: (sel: Record<string, unknown>, style: Record<string, unknown>) => void;
  addSurface?: (type: unknown, style: Record<string, unknown>, sel?: Record<string, unknown>) => void;
  removeAllSurfaces?: () => void;
  setBackgroundColor?: (color: string) => void;
  spin?: (axis?: string | boolean) => void;
  pngURI?: () => string;
  zoomTo: () => void;
  render: () => void;
};
type ThreeDmol = {
  createViewer: (el: HTMLElement, cfg?: Record<string, unknown>) => ThreeDmolViewer;
  SurfaceType?: { VDW?: unknown; SAS?: unknown };
};

/** Parse lightweight structural summary (chains, residues, ligands) directly from PDB/CIF/SDF text. */
function summarizeStructure(text: string, ext: string): { chains: number; atoms: number; hetGroups: number } {
  const lines = text.split(/\r?\n/);
  if (ext === "pdb") {
    const chains = new Set<string>();
    const hets = new Set<string>();
    let atoms = 0;
    for (const l of lines) {
      if (l.startsWith("ATOM  ")) {
        atoms++;
        const ch = l.slice(21, 22).trim();
        if (ch) chains.add(ch);
      } else if (l.startsWith("HETATM")) {
        atoms++;
        const res = l.slice(17, 20).trim();
        if (res && res !== "HOH") hets.add(res);
      }
    }
    return { chains: chains.size, atoms, hetGroups: hets.size };
  }
  const atoms = lines.filter((l) => l.startsWith("ATOM ") || l.startsWith("HETATM ")).length;
  return { chains: 0, atoms, hetGroups: 0 };
}

/** The 3Dmol.js build shipped with the app (web/public/vendor, BSD-3). Loaded once, when a structure is first shown. */
let loading: Promise<ThreeDmol> | null = null;
function load3Dmol(): Promise<ThreeDmol> {
  if (loading) return loading;
  loading = new Promise<ThreeDmol>((resolve, reject) => {
    const w = window as unknown as { $3Dmol?: ThreeDmol };
    if (w.$3Dmol) return resolve(w.$3Dmol);
    const s = document.createElement("script");
    s.src = "/vendor/3Dmol-2.5.4.min.js";
    s.onload = () => (w.$3Dmol ? resolve(w.$3Dmol) : reject(new Error("3Dmol did not load")));
    s.onerror = () => reject(new Error("3Dmol.js could not be loaded"));
    document.head.appendChild(s);
  });
  return loading;
}

type MolStyle = "cartoon" | "stick" | "sphere" | "surface";
type MolColor = "spectrum" | "plddt" | "ss" | "element";

/** Interactive offline 3D protein & small-molecule workbench (cartoon/stick/sphere/surface, pLDDT/spectrum/CPK coloring, ligand highlight, PNG export). */
export function StructureView({ file }: { file: Artifact }) {
  const { t } = useI18n();
  const got = useFileText(file.path);
  const box = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<ThreeDmolViewer | null>(null);
  const molRef = useRef<ThreeDmol | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ext = file.name.slice(file.name.lastIndexOf(".") + 1).toLowerCase();
  const isProtein = ["pdb", "cif", "mmcif"].includes(ext);

  const [rep, setRep] = useState<MolStyle>(isProtein ? "cartoon" : "stick");
  const [colorBy, setColorBy] = useState<MolColor>(isProtein ? "spectrum" : "element");
  const [showLigand, setShowLigand] = useState(true);
  const [spinning, setSpinning] = useState(false);
  const [darkBg, setDarkBg] = useState(false);
  const [exportingMvsj, setExportingMvsj] = useState(false);

  const applyStyling = (viewer: ThreeDmolViewer, mol: ThreeDmol, style: MolStyle, color: MolColor, ligand: boolean, dark: boolean) => {
    viewer.setBackgroundColor?.(dark ? "#0f172a" : "#ffffff");
    viewer.removeAllSurfaces?.();
    const colorSpec: Record<string, unknown> =
      color === "spectrum"
        ? { color: "spectrum" }
        : color === "plddt"
          ? { colorscheme: { prop: "b", gradient: "rwb", min: 50, max: 95 } }
          : color === "ss"
            ? { colorscheme: "ssJmol" }
            : { colorscheme: "Jmol" };

    if (style === "cartoon") {
      viewer.setStyle({}, { cartoon: colorSpec });
    } else if (style === "stick") {
      viewer.setStyle({}, { stick: { radius: 0.18, ...colorSpec } });
    } else if (style === "sphere") {
      viewer.setStyle({}, { sphere: { scale: 0.45, ...colorSpec } });
    } else {
      viewer.setStyle({}, isProtein ? { cartoon: { ...colorSpec, opacity: 0.85 } } : { stick: colorSpec });
      viewer.addSurface?.(mol.SurfaceType?.VDW ?? 1, { opacity: 0.72, ...colorSpec }, {});
    }

    if (isProtein && ligand) {
      viewer.addStyle?.({ hetflag: true, not: { resn: "HOH" } }, { stick: { colorscheme: "greenCarbon", radius: 0.22 }, sphere: { scale: 0.25, colorscheme: "greenCarbon" } });
    }
    viewer.render();
  };

  useEffect(() => {
    if (!got || got.error || !box.current) return;
    let alive = true;
    const format = { pdb: "pdb", cif: "cif", mmcif: "cif", sdf: "sdf", mol: "mol", mol2: "mol2", xyz: "xyz" }[ext] ?? "pdb";
    load3Dmol()
      .then((mol) => {
        if (!alive || !box.current) return;
        box.current.innerHTML = "";
        const viewer = mol.createViewer(box.current, { backgroundColor: darkBg ? "#0f172a" : "#ffffff" });
        viewer.addModel(got.text ?? "", format);
        viewerRef.current = viewer;
        molRef.current = mol;
        applyStyling(viewer, mol, rep, colorBy, showLigand, darkBg);
        viewer.zoomTo();
        viewer.render();
      })
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [got, ext]);

  useEffect(() => {
    if (viewerRef.current && molRef.current) {
      applyStyling(viewerRef.current, molRef.current, rep, colorBy, showLigand, darkBg);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rep, colorBy, showLigand, darkBg]);

  useEffect(() => {
    viewerRef.current?.spin?.(spinning ? "y" : false);
  }, [spinning]);

  if (!got) return <p className="p-4 text-sm text-soft">{t("Loading…")}</p>;
  if (got.error || error) return <p className="p-4 text-sm text-warn">{got.error || error}</p>;

  const stats = summarizeStructure(got.text ?? "", ext);
  const exportPng = () => {
    const uri = viewerRef.current?.pngURI?.();
    if (!uri) return;
    const a = document.createElement("a");
    a.href = uri;
    a.download = `${file.name.replace(/\.[^.]+$/, "")}_3d.png`;
    a.click();
  };

  const downloadMvsj = async () => {
    setExportingMvsj(true);
    setError(null);
    try {
      const pdbMatch = /^([A-Za-z0-9]{4})\.(pdb|cif|mmcif)$/i.exec(file.name);
      const scene = await exportMvsj({
        pdb_id: pdbMatch ? pdbMatch[1].toUpperCase() : undefined,
        structure_url: pdbMatch ? undefined : fileUrl(file.path),
        label: file.name,
      });
      const blob = new Blob([JSON.stringify(scene, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${file.name.replace(/\.[^.]+$/, "")}.mvsj`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setExportingMvsj(false);
    }
  };

  return (
    <div className="flex h-full min-h-[60vh] flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-panel px-3 py-2 text-xs">
        <div className="flex items-center gap-1">
          {(["cartoon", "stick", "sphere", "surface"] as MolStyle[]).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setRep(s)}
              className={`rounded-md px-2 py-1 capitalize ${rep === s ? "bg-accent text-white dark:text-black" : "border border-line bg-card text-soft hover:text-ink"}`}
            >
              {t(s === "cartoon" ? "Cartoon" : s === "stick" ? "Stick" : s === "sphere" ? "Sphere" : "Surface")}
            </button>
          ))}
        </div>
        <select
          aria-label={t("Color scheme")}
          value={colorBy}
          onChange={(e) => setColorBy(e.target.value as MolColor)}
          className="rounded-md border border-line bg-card px-2 py-1 text-xs"
        >
          <option value="spectrum">{t("Spectrum (Chain)")}</option>
          <option value="plddt">{t("pLDDT / B-factor")}</option>
          <option value="ss">{t("Secondary structure")}</option>
          <option value="element">{t("Element (CPK)")}</option>
        </select>
        {isProtein && (
          <label className="flex cursor-pointer items-center gap-1 text-soft">
            <input type="checkbox" checked={showLigand} onChange={(e) => setShowLigand(e.target.checked)} />
            {t("Ligands")}
          </label>
        )}
        <button
          type="button"
          onClick={() => setSpinning((v) => !v)}
          className={`rounded-md border border-line px-2 py-1 ${spinning ? "bg-accent-soft text-accent" : "bg-card text-soft hover:text-ink"}`}
        >
          {spinning ? t("Stop spin") : t("Spin")}
        </button>
        <button
          type="button"
          onClick={() => setDarkBg((v) => !v)}
          className="rounded-md border border-line bg-card px-2 py-1 text-soft hover:text-ink"
        >
          {darkBg ? t("Light bg") : t("Dark bg")}
        </button>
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
        <div className="ml-auto flex items-center gap-1.5">
          <button
            type="button"
            disabled={exportingMvsj}
            onClick={downloadMvsj}
            className="rounded-md border border-line bg-card px-2 py-1 font-medium text-ink hover:bg-paper-2 disabled:opacity-50"
          >
            {exportingMvsj ? t("Exporting…") : t("Export .mvsj")}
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
      <div ref={box} className="relative min-h-[55vh] flex-1" />
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2 text-xs text-soft">
        <span>{t("Drag to rotate, scroll to zoom.")}</span>
        {stats.atoms > 0 && (
          <span className="font-mono">
            {stats.chains > 0 ? `${stats.chains} ${t("chains")} · ` : ""}
            {stats.atoms.toLocaleString()} {t("atoms")}
            {stats.hetGroups > 0 ? ` · ${stats.hetGroups} ${t("ligands")}` : ""}
          </span>
        )}
      </div>
    </div>
  );
}

/** A picture the reader can mark: "Mark a spot", then a click on the picture places a numbered spot and a note goes with it. Notes
 *  are comments on the file (sent with the next message, as before); each spot is drawn back on the picture from its comment. */
export function ImageWithSpots({ file, conversationId, fit }: { file: Artifact; conversationId?: string; fit: boolean }) {
  const { t } = useI18n();
  const [marking, setMarking] = useState(false);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [note, setNote] = useState("");
  const [items, setItems] = useState<Comment[]>([]);
  const [error, setError] = useState<string | null>(null);
  const img = useRef<HTMLImageElement>(null);

  useEffect(() => {
    if (!conversationId) return;
    let alive = true;
    listComments(conversationId)
      .then((r) => alive && setItems(r.items))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [conversationId, file.path]);

  const spots = items
    .filter((c) => c.path === file.path)
    .map((c) => ({ c, s: parseSpot(c.quote) }))
    .filter((x): x is { c: Comment; s: Spot } => x.s !== null);

  const onClick = (e: React.MouseEvent<HTMLSpanElement>) => {
    if (!marking || !img.current) return;
    const s = spotFromClick(e.clientX, e.clientY, img.current.getBoundingClientRect());
    if (s) setSpot({ x: s.x, y: s.y });
  };

  const save = async () => {
    if (!spot || !conversationId || !note.trim()) return;
    try {
      const r = await addComment(conversationId, file.path, note.trim(), spotQuote(spot));
      setItems(r.items);
      setSpot(null);
      setNote("");
      setMarking(false);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="flex flex-col gap-3 p-2">
      {conversationId && (
        <div className="flex items-center gap-3 text-xs text-soft">
          <button type="button" onClick={() => { setMarking((m) => !m); setSpot(null); }} className="hover:text-accent">
            {marking ? t("Stop marking") : t("Mark a spot")}
          </button>
          {marking && <span>{t("Click the picture where the change is needed, then write a note. The note is sent with your next message.")}</span>}
        </div>
      )}
      <span className="relative inline-block max-w-full self-center" onClick={onClick} style={{ cursor: marking ? "crosshair" : undefined }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img ref={img} src={fileUrl(file.path)} alt={file.name} className={`block ${fit ? "mx-auto max-h-full max-w-full object-contain" : ""}`} draggable={false} />
        {spots.map(({ c, s }, i) => (
          <span
            key={c.id}
            title={c.text}
            className="absolute grid h-5 w-5 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-accent text-micro font-medium text-white dark:text-black"
            style={{ left: `${s.x}%`, top: `${s.y}%` }}
          >
            {i + 1}
          </span>
        ))}
        {spot && (
          <span className="absolute h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-accent" style={{ left: `${spot.x}%`, top: `${spot.y}%` }} />
        )}
      </span>
      {spot && (
        <div className="flex flex-col gap-2 rounded-xl border border-line bg-card p-3">
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={2}
            placeholder={t("Describe the change or ask a question")}
            className="w-full resize-none rounded-md border border-line bg-panel p-2 text-sm outline-none focus:border-accent"
          />
          <div className="flex items-center justify-end gap-2">
            {error && <span className="mr-auto text-xs text-warn">{error}</span>}
            <button type="button" onClick={() => setSpot(null)} className="text-xs text-soft hover:text-ink">
              {t("Cancel")}
            </button>
            <button type="button" onClick={save} disabled={!note.trim()} className="rounded-full bg-accent px-3 py-1 text-xs text-white disabled:opacity-40 dark:text-black">
              {t("Add comment")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
