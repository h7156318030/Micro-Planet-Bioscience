"use client";

import { useCallback, useEffect, useRef, useState, type MouseEvent } from "react";
import { changePdf, getPdfDoc, getPdfWords, pdfPageUrl, type PdfChange, type PdfDoc, type PdfSource } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { lineBoxes, nearestWord, wordsText, type Word } from "@/lib/pdf-select";

const small = "rounded-md border border-line bg-card px-2 py-1 text-xs hover:border-accent disabled:opacity-40";
const ZOOMS = [0.75, 1, 1.25, 1.5, 2, 3];
const KIND: Record<string, string> = { Highlight: "Highlight", Underline: "Underline", StrikeOut: "Strike out", Text: "Sticky note" };
type Selection = { page: number; a: number; b: number; text: string };
type Note = { page: number; point: [number, number] };

/**
 * A PDF read and annotated in the page: drag over words to highlight, underline or strike them with a comment, or add a note at a point; the annotations are
 * saved into the PDF itself (any reader shows them) and listed at the side. A copy of the file as it was is kept.
 */
export function PdfReview({ source, fill = false, readonly = false }: { source: PdfSource; fill?: boolean; readonly?: boolean }) {
  const { t } = useI18n();
  const key = source.paper ? `paper:${source.paper}` : `file:${source.path}`;
  const [state, setState] = useState<{ key: string; doc?: PdfDoc; error?: string } | null>(null);
  const [zoom, setZoom] = useState(0); // 0: as wide as the space
  const [width, setWidth] = useState(700);
  const [words, setWords] = useState<Record<number, Word[]>>({});
  const [drag, setDrag] = useState<{ page: number; a: number } | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [comment, setComment] = useState("");
  const [placing, setPlacing] = useState(false);
  const [note, setNote] = useState<Note | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const area = useRef<HTMLDivElement>(null);
  const asked = useRef(new Set<number>());

  const load = useCallback(
    () =>
      getPdfDoc(source)
        .then((doc) => setState({ key, doc }))
        .catch((e) => setState({ key, error: e instanceof Error ? e.message : String(e) })),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` stands for the source
    [key],
  );
  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const el = area.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => setWidth(Math.max(240, el.clientWidth - 24)));
    watch.observe(el);
    return () => watch.disconnect();
  }, [state?.doc]);

  // The drag ends wherever the button is let go, also outside the pages.
  useEffect(() => {
    if (!drag) return;
    const end = () => setDrag(null);
    window.addEventListener("mouseup", end);
    return () => window.removeEventListener("mouseup", end);
  }, [drag]);

  const doc = state?.key === key ? state.doc : undefined;
  if (state?.key === key && state.error) return <p className="p-4 text-sm text-warn">{state.error}</p>;
  if (!doc) return <p className="p-6 text-sm text-soft">{t("Loading…")}</p>;

  const scaleOf = (page: number) => (zoom ? zoom * (96 / 72) : Math.min(width / doc.pages[page][0], 3));
  const point = (e: MouseEvent<HTMLDivElement>, page: number): [number, number] => {
    const box = e.currentTarget.getBoundingClientRect();
    const scale = scaleOf(page);
    return [(e.clientX - box.left) / scale, (e.clientY - box.top) / scale];
  };
  const wordsOf = (page: number) => {
    if (words[page] || asked.current.has(page)) return;
    asked.current.add(page);
    getPdfWords(source, page)
      .then((r) => setWords((w) => ({ ...w, [page]: r.words })))
      .catch(() => asked.current.delete(page));
  };

  const down = (e: MouseEvent<HTMLDivElement>, page: number) => {
    if (readonly || e.button !== 0) return;
    e.preventDefault();
    if (placing) {
      setNote({ page, point: point(e, page) });
      setPlacing(false);
      setComment("");
      return;
    }
    const list = words[page];
    if (!list) return wordsOf(page);
    const [x, y] = point(e, page);
    const a = nearestWord(list, x, y);
    if (a < 0) return setMessage(t("This page has no text to select (it may be a scan). Add a note instead."));
    setDrag({ page, a });
    setSelection({ page, a, b: a, text: list[a][4] });
    setNote(null);
    setMessage("");
  };
  const move = (e: MouseEvent<HTMLDivElement>, page: number) => {
    if (readonly || !drag || drag.page !== page || !words[page]) return;
    const [x, y] = point(e, page);
    const b = nearestWord(words[page], x, y);
    setSelection({ page, a: drag.a, b, text: wordsText(words[page], drag.a, b) });
  };

  const apply = async (change: Omit<PdfChange, "version">) => {
    setBusy(true);
    setMessage("");
    try {
      const next = await changePdf(source, { ...change, version: doc.version });
      setState({ key, doc: next });
      setSelection(null);
      setNote(null);
      setComment("");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
      void load();
    } finally {
      setBusy(false);
    }
  };
  const mark = (kind: "highlight" | "underline" | "strikeout") =>
    selection && apply({ op: "add", kind, page: selection.page, first: Math.min(selection.a, selection.b), last: Math.max(selection.a, selection.b), text: comment });
  const goTo = (page: number) => document.getElementById(`pdf-${key}-${page}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
  // The action bar lies over the foot of the page area and waits for the drag to end: a bar that pushed the pages down would move the words under the pointer.
  const bar = !drag && (selection || note);

  return (
    <div className={`flex min-h-0 flex-col gap-2 ${fill ? "h-full" : "h-[78vh]"}`}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <select value={zoom} onChange={(e) => setZoom(Number(e.target.value))} aria-label={t("Zoom")} className="rounded-md border border-line bg-paper px-1.5 py-1">
          <option value={0}>{t("Fit width")}</option>
          {ZOOMS.map((z) => (
            <option key={z} value={z}>
              {Math.round(z * 100)}%
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1">
          {t("Page number")}
          <input
            type="number"
            min={1}
            max={doc.pages.length}
            defaultValue={1}
            onKeyDown={(e) => {
              if (e.key === "Enter") goTo(Math.min(doc.pages.length, Math.max(1, Number(e.currentTarget.value))) - 1);
            }}
            className="w-14 rounded-md border border-line bg-paper px-1.5 py-1"
          />
          / {doc.pages.length}
        </label>
        {!readonly && (
          <>
            <button type="button" aria-pressed={placing} className={`${small} ${placing ? "border-accent bg-accent-soft" : ""}`} onClick={() => setPlacing((v) => !v)}>
              {placing ? t("Click the page to place the note") : t("Add a note")}
            </button>
            <span className={`text-soft ${selection || note ? "invisible" : ""}`}>{t("Drag over words to mark them.")}</span>
          </>
        )}
      </div>
      <div className="flex min-h-0 flex-1 gap-2">
        <div className="relative min-h-0 min-w-0 flex-1">
          <div ref={area} className={`h-full overflow-auto rounded-md border border-line bg-neutral-300 p-3 ${bar ? "pb-28" : ""}`}>
            {doc.pages.map(([w, h], page) => {
              const scale = scaleOf(page);
              return (
                <div
                  key={page}
                  id={`pdf-${key}-${page}`}
                  className={`relative mx-auto mb-3 select-none bg-white shadow ${readonly ? "cursor-default" : placing ? "cursor-crosshair" : "cursor-text"}`}
                  style={{ width: w * scale, height: h * scale }}
                  onMouseEnter={() => { if (!readonly) wordsOf(page); }}
                  onMouseDown={(e) => down(e, page)}
                  onMouseMove={(e) => move(e, page)}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={pdfPageUrl(source, page, Math.min(5, Math.max(0.5, Math.round(scale * (window.devicePixelRatio || 1) * 4) / 4)), doc.version)} alt={t("Page {n}", { n: page + 1 })} loading="lazy" draggable={false} onLoad={() => { if (!readonly) wordsOf(page); }} className="absolute inset-0 h-full w-full" />
                  {selection?.page === page &&
                    words[page] &&
                    lineBoxes(words[page], selection.a, selection.b).map(([x0, y0, x1, y1], i) => (
                      <span key={i} className="pointer-events-none absolute bg-sky-400/35" style={{ left: x0 * scale, top: y0 * scale, width: (x1 - x0) * scale, height: (y1 - y0) * scale }} />
                    ))}
                  {note?.page === page && <span className="pointer-events-none absolute text-lg" style={{ left: note.point[0] * scale, top: note.point[1] * scale }}>📌</span>}
                </div>
              );
            })}
          </div>
          {(bar || message) && (
            <div className="absolute inset-x-2 bottom-2 z-10 space-y-1">
              {message && <p role="status" className="rounded-md border border-line bg-card p-2 text-xs text-warn shadow-lg">{message}</p>}
              {bar && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-accent bg-card p-2 text-xs shadow-lg">
                  {selection && (
                    <span className="max-w-[18rem] truncate text-soft" title={selection.text}>
                      {t("Selected: {text}", { text: selection.text })}
                    </span>
                  )}
                  <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder={note ? t("Write the note") : t("Comment (optional)")} aria-label={note ? t("Write the note") : t("Comment (optional)")} className="min-w-[12rem] flex-1 rounded-md border border-line bg-paper px-2 py-1 outline-none focus:border-accent" />
                  {selection ? (
                    <>
                      <button type="button" className={small} disabled={busy} onClick={() => mark("highlight")}>{t("Highlight")}</button>
                      <button type="button" className={small} disabled={busy} onClick={() => mark("underline")}>{t("Underline")}</button>
                      <button type="button" className={small} disabled={busy} onClick={() => mark("strikeout")}>{t("Strike out")}</button>
                      <button type="button" className={small} onClick={() => navigator.clipboard?.writeText(selection.text)}>{t("Copy text")}</button>
                    </>
                  ) : (
                    <button type="button" className={small} disabled={busy || !comment.trim()} onClick={() => note && apply({ op: "add", kind: "note", page: note.page, point: note.point, text: comment })}>
                      {t("Save")}
                    </button>
                  )}
                  <button type="button" className={small} onClick={() => { setSelection(null); setNote(null); }}>
                    {t("Cancel")}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
        {!readonly && doc.annotations.length > 0 && (
          <aside aria-label={t("Annotations")} className="w-52 shrink-0 space-y-1.5 overflow-y-auto text-xs">
            <p className="font-medium">{t("Annotations ({n})", { n: doc.annotations.length })}</p>
            {doc.annotations.map((a) => (
              <div key={a.xref} className="rounded-md border border-line p-2">
                <button type="button" className="block w-full text-left" onClick={() => goTo(a.page)}>
                  <span className="block text-soft">
                    {t("Page {n}", { n: a.page + 1 })} · {t(KIND[a.type] ?? a.type)}
                    {a.author ? ` · ${a.author}` : ""}
                  </span>
                  {a.quote && <span className="line-clamp-3 break-words italic">{a.quote}</span>}
                  {a.text && <span className="block whitespace-pre-wrap break-words">{a.text}</span>}
                </button>
                <button type="button" disabled={busy} className="mt-1 text-soft hover:text-warn" onClick={() => window.confirm(t("Delete this annotation?")) && apply({ op: "delete", page: a.page, xref: a.xref })}>
                  {t("Delete")}
                </button>
              </div>
            ))}
          </aside>
        )}
      </div>
    </div>
  );
}

/** A PDF rendered as crisp in-app pages with optional annotation mode — avoids Chromium native PDF plugin overflow inside modals. */
export function PdfPane({ source, viewerUrl, title, fill = false }: { source: PdfSource; viewerUrl: string; title: string; fill?: boolean }) {
  const { t } = useI18n();
  const key = source.paper ? `paper:${source.paper}` : `file:${source.path}`;
  const [annotate, setAnnotate] = useState(true);
  return (
    <div className={`flex min-h-0 flex-col gap-1 overflow-hidden ${fill ? "h-full" : "h-[78vh]"}`}>
      <div role="group" aria-label={t("Reading mode")} className="flex shrink-0 items-center gap-1 text-xs">
        <button type="button" aria-pressed={!annotate} onClick={() => setAnnotate(false)} className={`${small} ${annotate ? "" : "border-accent bg-accent-soft"}`}>
          {t("Read")}
        </button>
        <button type="button" aria-pressed={annotate} onClick={() => setAnnotate(true)} className={`${small} ${annotate ? "border-accent bg-accent-soft" : ""}`}>
          {t("Highlight and comment")}
        </button>
        <a href={viewerUrl} target="_blank" rel="noreferrer" title={title} className={`${small} ml-auto`}>
          {t("Open in new tab")}
        </a>
      </div>
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {annotate ? (
          <PdfReview key={`ann-${key}`} source={source} fill />
        ) : (
          <PdfReview key={`read-${key}`} source={source} fill readonly />
        )}
      </div>
    </div>
  );
}
