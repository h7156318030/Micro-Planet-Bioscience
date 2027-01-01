"use client";

import { OfficeView } from "@/components/results/office-view";
import { previewKind } from "@/lib/previewable";
import { isSpreadsheet } from "@/lib/sheet-grid";
import { PdfPane } from "@/components/results/pdf-review";
import { createContext, useContext, useEffect, useState } from "react";
import { downloadUrl, fileUrl, getOfficeText, type Artifact } from "@/lib/api";
import { FileActions } from "@/components/results/file-actions";
import { useI18n } from "@/lib/i18n";
import { ALIGNMENT_EXTS, AlignmentView, ImageWithSpots, NOTEBOOK_EXTS, NotebookView, STRUCTURE_EXTS, StructureView } from "@/components/results/viewers";
import { TRACK_EXTS, TrackView } from "@/components/results/tracks";
import { CHEM_EXTS, MoleculesView } from "@/components/results/molecules";
import { EDITABLE_EXTS, ManuscriptEditor } from "@/components/results/manuscript";
import { MolViewSpecView } from "@/components/results/molviewspec-view";
import { McpAppFileView } from "@/components/results/mcp-app-frame";

/** Lets any artifact link in the page open the preview instead of a new tab. */
export const PreviewContext = createContext<((a: Artifact) => void) | null>(null);
export const usePreview = () => useContext(PreviewContext);

type ViewerKind = "notebook" | "alignment" | "structure" | "track" | "chem" | "molviewspec" | "mcpui";

function isMcpUiArtifact(file: Artifact): boolean {
  const lower = file.name.toLowerCase();
  return lower.endsWith(".mcp-ui.html") || file.path.startsWith("ui://") || file.name.startsWith("ui://");
}

/** Which native view a result file gets, if any (components/results/). */
function viewerKind(file: Artifact): ViewerKind | null {
  if (isMcpUiArtifact(file)) return "mcpui";
  const ext = file.name.slice(file.name.lastIndexOf(".") + 1).toLowerCase();
  if (ext === "mvsj") return "molviewspec";
  if (NOTEBOOK_EXTS.includes(ext)) return "notebook";
  if (ALIGNMENT_EXTS.includes(ext)) return "alignment";
  if (STRUCTURE_EXTS.includes(ext)) return "structure";
  if (TRACK_EXTS.includes(ext)) return "track";
  if (CHEM_EXTS.includes(ext)) return "chem";
  return null;
}

/** The native view of a file. Keyed by the path, so a view never keeps the text of the file before it. */
function NativeView({ kind, file }: { kind: ViewerKind; file: Artifact }) {
  switch (kind) {
    case "mcpui":
      return <McpAppFileView key={file.path} file={file} />;
    case "molviewspec":
      return <MolViewSpecView key={file.path} file={file} />;
    case "notebook":
      return <NotebookView key={file.path} file={file} />;
    case "alignment":
      return <AlignmentView key={file.path} file={file} />;
    case "track":
      return <TrackView key={file.path} file={file} />;
    case "chem":
      return <MoleculesView key={file.path} file={file} />;
    default:
      return <StructureView key={file.path} file={file} />;
  }
}

/** CSV / TSV text -> rows. Quotes may hold the delimiter, newlines and doubled quotes. */
export function parseDelimited(text: string, delimiter: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  const src = text.replace(/^﻿/, "");
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (quoted) {
      if (ch === '"' && src[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"' && cell === "") quoted = true;
    else if (ch === delimiter) {
      row.push(cell);
      cell = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && src[i + 1] === "\n") i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else cell += ch;
  }
  if (cell !== "" || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

const MAX_ROWS = 200;
const MAX_BYTES = 400_000;
/** U10: these are read as text by the server (the same reader the agent uses) and shown as text. */
const OFFICE_EXTS = ["docx", "pptx", "xlsx", "xlsm"];

function extOf(name: string) {
  return name.slice(name.lastIndexOf(".") + 1).toLowerCase();
}

function TextBody({ file }: { file: Artifact }) {
  const { t } = useI18n();
  const [state, setState] = useState<{ path: string; text?: string; error?: string; truncated?: boolean } | null>(null);
  const ext = extOf(file.name);
  const office = OFFICE_EXTS.includes(ext);
  const BINARY = ["zip", "gz", "h5ad"]; // kind "text" in the file list, but not text
  const readable = office || (file.kind === "text" && !BINARY.includes(ext)) || (file.kind === "table" && ["csv", "tsv", "txt"].includes(ext));

  useEffect(() => {
    if (!readable) return;
    let alive = true;
    const done = (s: { path: string; text?: string; error?: string; truncated?: boolean }) => {
      if (alive) setState(s);
    };
    if (office) {
      getOfficeText(file.path)
        .then((r) => done({ path: file.path, text: r.text, truncated: /call again with start=/.test(r.text) }))
        .catch((e) => done({ path: file.path, error: String(e) }));
    } else {
      fetch(fileUrl(file.path))
        .then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))))
        .then((txt) => done({ path: file.path, text: txt.slice(0, MAX_BYTES) }))
        .catch((e) => done({ path: file.path, error: String(e) }));
    }
    return () => {
      alive = false;
    };
  }, [file.path, readable, office]);

  if (!readable)
    return (
      <div className="space-y-3 p-6 text-sm text-soft">
        <p>{t("This file cannot be previewed on the page. You can open it with a program on this computer:")}</p>
        <FileActions path={file.path} />
      </div>
    );
  if (!state || state.path !== file.path) return <p className="p-6 text-sm text-soft">{t("Loading…")}</p>;
  if (state.error) return <p className="p-6 text-sm text-warn">{t("Failed to read: {error}", { error: state.error })}</p>;
  const text = state.text ?? "";

  if (file.kind === "table" && ext !== "txt") {
    const rows = parseDelimited(text, ext === "tsv" ? "\t" : ",");
    const [head, ...body] = rows;
    return (
      <div className="overflow-auto">
        <table className="min-w-full border-collapse text-sm">
          <thead className="sticky top-0 bg-panel">
            <tr>
              {head?.map((h, i) => (
                <th key={i} className="border border-line px-2 py-1 text-left font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {body.slice(0, MAX_ROWS).map((r, i) => (
              <tr key={i}>
                {r.map((c, j) => (
                  <td key={j} className="border border-line px-2 py-1">
                    {c}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="p-2 text-xs text-soft">
          {t("{n} rows in all{suffix}", {
            n: body.length,
            suffix: body.length > MAX_ROWS ? t(", only the first {max} rows shown", { max: MAX_ROWS }) : "",
          })}
        </p>
      </div>
    );
  }
  return (
    <>
      {state.truncated && <p className="px-4 pt-3 text-xs text-soft">{t("Only the first part is shown here. Open the file to read all of it.")}</p>}
      <pre className={`overflow-auto whitespace-pre-wrap p-4 leading-snug ${office ? "font-sans text-sm" : "font-mono text-code"}`}>{text}</pre>
    </>
  );
}

/** U10: one viewer for every result: pictures, PDF, HTML (sandboxed), tables, text and office files as text. `onDetails` opens the
 *  file's versions, provenance and comments. */
export function FilePreview({
  files,
  index,
  onIndex,
  onClose,
  onDetails,
  conversationId,
  inline = false,
}: {
  files: Artifact[];
  index: number;
  conversationId?: string;
  onIndex: (i: number) => void;
  onClose: () => void;
  onDetails?: (a: Artifact) => void;
  /** Drawn inside a tab of the side panel: no overlay over the page, no previous/next, and no close button (the tab closes it). */
  inline?: boolean;
}) {
  const { t } = useI18n();
  const file = files[index];
  const [fit, setFit] = useState(true);
  const [raw, setRaw] = useState(false);  // the native view or the raw text of a notebook, alignment or structure
  const [editing, setEditing] = useState(false);  // the manuscript editor of a .md or .txt result
  const canEdit = Boolean(conversationId) && !!files[index] && EDITABLE_EXTS.includes(extOf(files[index].name));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // keys typed into a field (the editor, a coordinate) are not shortcuts for the preview
      const target = e.target as HTMLElement | null;
      if (target && ["TEXTAREA", "INPUT", "SELECT"].includes(target.tagName)) return;
      if (e.key === "Escape") onClose();
      else if ((e.key === "ArrowRight" || e.key === "ArrowDown") && index < files.length - 1) {
        e.preventDefault();
        onIndex(index + 1);
      } else if ((e.key === "ArrowLeft" || e.key === "ArrowUp") && index > 0) {
        e.preventDefault();
        onIndex(index - 1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, files.length, onIndex, onClose]);

  if (!file) return null;
  return (
    <div className={inline ? "flex h-full min-h-0 flex-col" : "fixed inset-0 z-50 flex flex-col bg-black/60 p-4 md:p-8"} onClick={inline ? undefined : onClose} role={inline ? undefined : "presentation"}>
      <div
        role={inline ? undefined : "dialog"}
        aria-label={t("Preview {name}", { name: file.name })}
        className={inline ? "flex min-h-0 flex-1 flex-col overflow-hidden bg-panel" : "mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col overflow-hidden rounded-xl border border-line bg-panel shadow-2xl"}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-4 py-2 text-sm">
          <span className="min-w-0 flex-1 truncate font-medium" title={file.name}>
            {file.name}
          </span>
          {!inline && (
            <>
              <span className="shrink-0 text-xs text-soft">
                {index + 1} / {files.length}
              </span>
              <button type="button" disabled={index === 0} onClick={() => onIndex(index - 1)} aria-label={t("Previous")} className="text-soft hover:text-accent disabled:opacity-30">
                ←
              </button>
              <button
                type="button"
                disabled={index >= files.length - 1}
                onClick={() => onIndex(index + 1)}
                aria-label={t("Next")}
                className="text-soft hover:text-accent disabled:opacity-30"
              >
                →
              </button>
            </>
          )}
          {canEdit && (
            <button type="button" onClick={() => setEditing((e) => !e)} className="text-xs text-soft hover:text-accent">
              {editing ? t("Close editor") : t("Edit")}
            </button>
          )}
          {viewerKind(file) && (
            <button type="button" onClick={() => setRaw((r) => !r)} className="text-xs text-soft hover:text-accent">
              {raw ? t("View") : t("Raw text")}
            </button>
          )}
          {file.kind === "image" && (
            <button type="button" onClick={() => setFit((f) => !f)} className="text-xs text-soft hover:text-accent">
              {fit ? t("Actual size") : t("Fit to window")}
            </button>
          )}
          {onDetails && (
            <button type="button" onClick={() => onDetails(file)} className="text-xs text-soft hover:text-accent">
              {t("Details and versions")}
            </button>
          )}
          <FileActions path={file.path} compact />
          {!inline && (
            <button type="button" onClick={onClose} aria-label={t("Close")} className="text-soft hover:text-accent">
              ✕
            </button>
          )}
        </div>
        <div className="min-h-0 flex-1 overflow-auto bg-card">
          {file.kind === "image" ? (
            <ImageWithSpots file={file} conversationId={conversationId} fit={fit} />
          ) : file.kind === "video" ? (
            // a video from make_video (or any MP4 the task wrote): the subtitles are burned in; the .srt file is linked beside the player
            <div className="flex h-full min-h-[60vh] flex-col items-center justify-center gap-3 bg-black p-4">
              {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
              <video controls preload="metadata" src={fileUrl(file.path)} className="max-h-[75vh] w-full max-w-5xl bg-black" />
              <a href={downloadUrl(file.path)} className="text-xs text-white/70 hover:text-white">{t("Download")}</a>
            </div>
          ) : file.kind === "pdf" ? (
            <div className="h-full min-h-[70vh] overflow-hidden p-2">
              <PdfPane key={file.path} source={{ path: file.path }} viewerUrl={fileUrl(file.path)} title={file.name} fill />
            </div>
          ) : isMcpUiArtifact(file) ? (
            raw ? <TextBody file={file} /> : <McpAppFileView key={file.path} file={file} />
          ) : file.kind === "html" ? (
            <iframe src={fileUrl(file.path)} title={file.name} sandbox="" className="h-full min-h-[70vh] w-full bg-white" />
          ) : isSpreadsheet(file.name) || /\.(docx|docm)$/i.test(file.name) ? (
            <div className="h-full min-h-[60vh] p-3">
              <OfficeView key={file.path} path={file.path} name={file.name} fill />
            </div>
          ) : previewKind(file.name) === "office" ? (
            <div className="p-3">
              <OfficeView key={file.path} path={file.path} name={file.name} />
            </div>
          ) : canEdit && editing && conversationId ? (
            <ManuscriptEditor key={file.path} file={file} conversationId={conversationId} />
          ) : viewerKind(file) && !raw ? (
            <NativeView kind={viewerKind(file) as ViewerKind} file={file} />
          ) : (
            <TextBody file={file} />
          )}
        </div>
      </div>
    </div>
  );
}
