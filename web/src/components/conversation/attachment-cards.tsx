"use client";

import { fileUrl, type Artifact, type Mention } from "@/lib/api";
import { usePreview } from "@/components/results/file-preview";
import { useState } from "react";
import { useI18n } from "@/lib/i18n";

/** A file that is still being uploaded, or whose upload failed. */
export type UploadingFile = { id: string; name: string; size: number; status: "uploading" | "failed"; error?: string; previewUrl?: string };

/** A long paste kept as an attachment: sent with the question, not shown in the box. */
export type PastedText = { id: string; label: string; text: string };

const IMAGE = /\.(png|jpe?g|gif|webp|bmp|svg)$/i;
const TABLE = /\.(csv|tsv|xlsx|xlsm|xls)$/i;
const VIDEO = /\.(mp4|webm|mov|m4v)$/i;

function artifactKindOf(name: string): Artifact["kind"] {
  if (IMAGE.test(name)) return "image";
  if (/\.pdf$/i.test(name)) return "pdf";
  if (/\.(html?|htm)$/i.test(name)) return "html";
  if (VIDEO.test(name)) return "video";
  if (TABLE.test(name)) return "table";
  return "text";
}

/** The picture of an image attachment, or its type badge when the picture cannot be shown. */
function Thumb({ src, name, tone }: { src: string | undefined; name: string; tone: string }) {
  const [broken, setBroken] = useState(false);
  if (src && IMAGE.test(name) && !broken) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img src={src} alt="" onError={() => setBroken(true)} className="h-9 w-9 shrink-0 rounded-lg object-cover" />
    );
  }
  return <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg text-[10px] font-semibold ${tone}`}>{badgeOf(name)}</span>;
}

function badgeOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 && dot < name.length - 1 ? name.slice(dot + 1, dot + 5).toUpperCase() : "FILE";
}

function sizeOf(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * The files attached to the question, as cards above the text box (as in AIPOCH): a type badge, the name, the state or size,
 * and a remove button. A file still uploading shows a spinner; a failed one shows why and can be dismissed.
 */
export function AttachmentCards({
  files,
  uploads,
  texts = [],
  onRemove,
  onDismissUpload,
  onRemoveText,
}: {
  files: Mention[];
  uploads: UploadingFile[];
  texts?: PastedText[];
  onRemove: (m: Mention) => void;
  onDismissUpload: (id: string) => void;
  onRemoveText?: (id: string) => void;
}) {
  const { t } = useI18n();
  const openPreview = usePreview();
  if (files.length === 0 && uploads.length === 0 && texts.length === 0) return null;

  const card = "group flex max-w-full items-center gap-2.5 rounded-xl border border-line bg-paper px-2.5 py-2";
  const removeClass = "ml-1 grid size-6 shrink-0 place-items-center rounded-md text-soft hover:bg-card hover:text-ink";

  return (
    <ul className="mb-2 flex flex-wrap gap-2" aria-label={t("Attached files")}>
      {uploads.map((u) => (
        <li key={u.id} className={`${card} ${u.status === "failed" ? "border-warn/50" : ""}`}>
          <Thumb src={u.previewUrl} name={u.name} tone="bg-card text-soft" />
          <span className="min-w-0">
            <span className="block max-w-[14rem] truncate text-sm">{u.name}</span>
            {u.status === "uploading" ? (
              <span className="flex items-center gap-1.5 text-xs text-soft">
                <span className="size-2 animate-pulse rounded-full bg-accent" aria-hidden="true" />
                {t("Uploading…")} · {sizeOf(u.size)}
              </span>
            ) : (
              <span className="block max-w-[14rem] truncate text-xs text-warn" title={u.error}>
                {u.error ?? t("Upload failed")}
              </span>
            )}
          </span>
          <button type="button" onClick={() => onDismissUpload(u.id)} title={t("Remove")} aria-label={t("Remove")} className={removeClass}>
            ✕
          </button>
        </li>
      ))}
      {files.map((m) => (
        <li key={`${m.kind}:${m.id}`} className={card}>
          <a
            href={fileUrl(m.id)}
            target="_blank"
            rel="noreferrer"
            title={m.label}
            onClick={(e) => {
              if (openPreview) {
                e.preventDefault();
                openPreview({ name: m.label, path: m.id, kind: artifactKindOf(m.label) });
              }
            }}
            className="flex min-w-0 flex-1 items-center gap-2.5 hover:opacity-85"
          >
            <Thumb src={fileUrl(m.id)} name={m.label} tone="bg-accent-soft text-accent" />
            <span className="min-w-0">
              <span className="block max-w-[14rem] truncate text-sm text-ink underline-offset-2 hover:underline">
                {m.label}
              </span>
              <span className="block text-xs text-soft">{t("In your files")}</span>
            </span>
          </a>
          <button type="button" onClick={() => onRemove(m)} title={t("Remove")} aria-label={t("Remove")} className={removeClass}>
            ✕
          </button>
        </li>
      ))}
      {texts.map((x) => (
        <li key={x.id} className={card}>
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-card text-[10px] font-semibold text-soft">TXT</span>
          <span className="min-w-0">
            <span className="block max-w-[14rem] truncate text-sm">{x.label}</span>
            <span className="block text-xs text-soft">{t("{n} characters", { n: x.text.length })}</span>
          </span>
          {onRemoveText && (
            <button type="button" onClick={() => onRemoveText(x.id)} title={t("Remove")} aria-label={t("Remove")} className={removeClass}>
              ✕
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

