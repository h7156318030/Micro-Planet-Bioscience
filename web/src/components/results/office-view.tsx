"use client";

import { useEffect, useState } from "react";
import { apiBase, getOfficeText, withToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { SheetView } from "@/components/results/sheet-view";
import { WordReview } from "@/components/results/word-review";
import { isSpreadsheet } from "@/lib/sheet-grid";

/** An office file. A spreadsheet opens as a grid (sheet-view.tsx) and a Word file as text that can be reviewed (word-review.tsx), both at once; the printed pages
 *  are one click away. Other files (PowerPoint, old formats) are shown as pages. */
export function OfficeView({ path, name, fill = false }: { path: string; name: string; fill?: boolean }) {
  const { t } = useI18n();
  const [asPages, setAsPages] = useState(false);
  const word = /\.(docx|docm)$/i.test(name);
  if (!word && !isSpreadsheet(name)) return <OfficePages path={path} name={name} fill={fill} />;
  return (
    <div className={fill ? "flex h-full min-h-0 flex-col gap-1" : "space-y-1"}>
      <button type="button" aria-pressed={asPages} onClick={() => setAsPages((v) => !v)} className="self-start text-xs text-soft underline-offset-2 hover:text-accent hover:underline">
        {asPages ? (word ? t("Read and review") : t("Show as a table")) : t("Show as printed pages")}
      </button>
      <div className={fill ? "min-h-0 flex-1" : ""}>
        {asPages ? <OfficePages path={path} name={name} fill={fill} /> : word ? <WordReview key={path} path={path} fill={fill} /> : <SheetView key={path} path={path} fill={fill} />}
      </div>
    </div>
  );
}

function parseSlides(text: string): { title: string; body: string }[] {
  const start = text.search(/^#{1,3}\s*Slide\s+\d+\b/im);
  if (start < 0) return [];
  const trimmed = text.slice(start);
  const parts = trimmed.split(/(?=^#{1,3}\s*Slide\s+\d+\b)/im).map((s) => s.trim()).filter(Boolean);
  return parts.map((chunk) => {
    const lines = chunk.split(/\r?\n/);
    const title = lines[0].replace(/^#{1,3}\s*/, "").trim();
    const body = lines.slice(1).join("\n").trim();
    return { title, body };
  });
}

/** A file as its pages: the server draws it to a PDF (LibreOffice; the first time takes ten seconds or so, then it is kept) and the page shows the PDF in its own
 *  viewer. Where LibreOffice is not installed the text of the file is shown instead (or crisp slide cards for .pptx), with a localized note. */
function OfficePages({ path, name, fill = false }: { path: string; name: string; fill?: boolean }) {
  const { t } = useI18n();
  const [state, setState] = useState<{ path: string; pdf?: string; text?: string; why?: string } | null>(null);

  useEffect(() => {
    let alive = true;
    let blobUrl = "";
    fetch(withToken(`${apiBase()}/api/files/pdf?p=${encodeURIComponent(path)}`))
      .then(async (r) => {
        const ctype = (r.headers.get("content-type") || "").toLowerCase();
        if (r.ok && ctype.includes("pdf")) {
          blobUrl = URL.createObjectURL(await r.blob());
          if (alive) setState({ path, pdf: blobUrl });
          return;
        }
        let why = r.ok ? "" : `HTTP ${r.status}`;
        try {
          const j = await r.json();
          why = j.detail ?? why;
        } catch {}
        const text = await getOfficeText(path)
          .then((x) => x.text)
          .catch(() => "");
        if (alive) setState({ path, text, why });
      })
      .catch((e) => alive && setState({ path, why: e instanceof Error ? e.message : String(e), text: "" }));
    return () => {
      alive = false;
      if (blobUrl) URL.revokeObjectURL(blobUrl);
    };
  }, [path]);

  if (!state || state.path !== path) return <p className="p-6 text-sm text-soft">{t("Drawing the pages… the first time takes about ten seconds.")}</p>;
  if (state.pdf) return <iframe src={state.pdf} title={name} className={`w-full rounded-md border border-line bg-white ${fill ? "h-full min-h-[12rem]" : "h-[75vh] min-h-[60vh]"}`} />;
  const isPptx = /\.pptx?$/i.test(name);
  const slides = state.text && isPptx ? parseSlides(state.text) : [];
  const hint =
    state.why && /libreoffice/i.test(state.why)
      ? isPptx
        ? t("LibreOffice is not installed on this computer — showing structured slide preview. Download to view full PowerPoint layout.")
        : t("LibreOffice is not installed on this computer — showing structured text preview. Download to view full page layout.")
      : state.why;
  return (
    <div className={fill ? "flex h-full min-h-0 flex-col gap-2" : "space-y-2"}>
      {hint && <p className="rounded-lg border border-line/80 bg-panel/60 px-3 py-2 text-xs text-soft">{hint}</p>}
      {slides.length > 0 ? (
        <div className={`space-y-3 overflow-auto pr-1 ${fill ? "min-h-0 flex-1" : "max-h-[70vh]"}`}>
          {slides.map((sl, idx) => (
            <article key={idx} className="rounded-xl border border-line bg-card p-3.5 shadow-xs">
              <header className="mb-2 flex items-center gap-2 border-b border-line/70 pb-1.5">
                <span className="inline-flex shrink-0 items-center rounded border border-orange-500/25 bg-orange-500/12 px-1.5 py-0.5 text-[10px] font-semibold tracking-wider text-orange-700 dark:text-orange-300">
                  {`P${idx + 1}`}
                </span>
                <h4 className="truncate text-[13px] font-semibold text-ink">{sl.title}</h4>
              </header>
              <div className="whitespace-pre-wrap break-words text-[12.5px] leading-relaxed text-ink/90">{sl.body || "—"}</div>
            </article>
          ))}
        </div>
      ) : state.text ? (
        <pre className={`overflow-auto whitespace-pre-wrap break-words ${fill ? "min-h-0 flex-1" : "max-h-[70vh]"} rounded-md border border-line bg-card p-3 font-mono text-xs`}>{state.text}</pre>
      ) : (
        <p className="p-6 text-sm text-soft">{t("This file cannot be shown here. Download it to open it.")}</p>
      )}
    </div>
  );
}
