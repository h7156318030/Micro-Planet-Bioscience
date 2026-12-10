"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { fileUrl, type Artifact } from "@/lib/api";
import { canPreview, previewOf, type CardPreview } from "@/lib/card-preview";
import { useI18n } from "@/lib/i18n";

// A file is read once per version, however often its card is drawn.
const cache = new Map<string, CardPreview | null>();

/**
 * The top of a file card. A small table shows its first rows, a small text file its first lines (AIPOCH's cards do the same);
 * anything else, or a file not read yet, shows `fallback`. The file is only fetched once its card scrolls into view.
 */
export function CardPreviewBox({ file, fallback, tall = false }: { file: Artifact; fallback: ReactNode; tall?: boolean }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  const key = `${file.path}:${file.mtime ?? 0}`;
  const [preview, setPreview] = useState<CardPreview | null | undefined>(() => cache.get(key));
  const eligible = canPreview(file);

  useEffect(() => {
    if (!eligible || cache.has(key)) return;
    const el = ref.current;
    if (!el) return;
    let alive = true;
    const ctl = new AbortController();
    const load = () =>
      fetch(fileUrl(file.path), { signal: ctl.signal })
        .then((r) => (r.ok ? r.text() : null))
        .then((text) => {
          // A failed request (the server is still starting) is not remembered: the card tries again next time.
          if (text === null) return;
          const p = previewOf(file.name, text);
          cache.set(key, p);
          if (alive) setPreview(p);
        })
        .catch(() => {});
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        io.disconnect();
        load();
      }
    });
    io.observe(el);
    return () => {
      alive = false;
      ctl.abort();
      io.disconnect();
    };
  }, [eligible, key, file.path, file.name]);

  const height = tall ? "h-40" : "h-24";
  return (
    <div ref={ref}>
      {preview?.kind === "table" ? (
        <div className={`${height} overflow-hidden bg-card px-2.5 py-1.5`}>
          <table className="w-full table-fixed text-[10px] leading-4">
            <tbody>
              {preview.rows.map((r, i) => (
                <tr key={i} className={i === 0 ? "font-semibold text-ink" : "text-soft"}>
                  {r.map((c, j) => (
                    <td key={j} className="truncate pr-1">
                      {c}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {preview.total !== null && (
            <p className="mt-0.5 text-[10px] text-soft">{t("{rows} rows · {cols} columns", { rows: preview.total, cols: preview.columns })}</p>
          )}
        </div>
      ) : preview?.kind === "html" ? (
        // A page drawn small: the frame is a full-size page scaled down, with scripts and the network switched off.
        <div className={`${height} overflow-hidden bg-white`} aria-hidden="true">
          <iframe
            title={file.name}
            sandbox=""
            srcDoc={preview.doc}
            tabIndex={-1}
            className="pointer-events-none origin-top-left border-0"
            style={{ width: "800px", height: "640px", transform: "scale(0.25)" }}
          />
        </div>
      ) : preview?.kind === "text" ? (
        <div className={`${height} overflow-hidden bg-card px-2.5 py-1.5`}>
          <pre className="whitespace-pre-wrap break-words font-sans text-[10px] leading-4 text-soft">{preview.lines.join("\n")}</pre>
        </div>
      ) : (
        fallback
      )}
    </div>
  );
}
