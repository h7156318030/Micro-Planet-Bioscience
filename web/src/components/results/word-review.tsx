"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { changeWordDoc, getWordDoc, type WordBlock, type WordChange, type WordDoc, type WordRun } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { picked, type Picked } from "@/lib/word-selection";

const small = "rounded-md border border-line bg-card px-2 py-1 text-xs hover:border-accent disabled:opacity-40";
const HEADING = ["text-2xl font-bold", "text-xl font-bold", "text-lg font-semibold", "text-base font-semibold"];

function Run({ run, active, onComment }: { run: WordRun; active: string | null; onComment: (id: string) => void }) {
  const { t } = useI18n();
  const del = run.change === "del" ? { "data-del": "" } : {};
  if (run.img)
    return run.img.src ? (
      // eslint-disable-next-line @next/next/no-img-element
      <img {...del} src={run.img.src} alt="" className="my-1 inline-block max-w-full" />
    ) : (
      <span {...del} data-del="" className="rounded bg-neutral-100 px-1 text-xs text-neutral-500">
        {t("[picture: see the printed pages]")}
      </span>
    );
  const commented = run.c?.length ? run.c : null;
  const mark = run.change === "ins" ? "text-emerald-700 underline decoration-emerald-600" : run.change === "del" ? "text-rose-700 line-through decoration-rose-600" : "";
  const style = [run.b && "font-bold", run.i && "italic", run.u && "underline", run.s && "line-through", mark, commented && (commented.includes(active ?? "") ? "bg-amber-300" : "cursor-pointer bg-amber-100")].filter(Boolean).join(" ");
  const body: ReactNode = run.v === "sup" ? <sup>{run.t}</sup> : run.v === "sub" ? <sub>{run.t}</sub> : run.t;
  return (
    <span {...del} className={style || undefined} title={run.change ? `${run.change === "ins" ? t("Inserted") : t("Deleted")}${run.by ? ` · ${run.by}` : ""}` : undefined} onClick={commented ? () => onComment(commented[commented.length - 1]) : undefined}>
      {body}
    </span>
  );
}

function Blocks({ blocks, active, onComment }: { blocks: WordBlock[]; active: string | null; onComment: (id: string) => void }) {
  return (
    <>
      {blocks.map((b, i) =>
        b.type === "table" ? (
          <div key={i} className="my-3 overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <tbody>
                {b.rows.map((row, r) => (
                  <tr key={r}>
                    {row.map((cell, c) => (
                      <td key={c} colSpan={cell.span > 1 ? cell.span : undefined} className="border border-neutral-300 px-2 py-1 align-top">
                        {!cell.continued && <Blocks blocks={cell.blocks} active={active} onComment={onComment} />}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div key={b.n} id={`word-p-${b.n}`} className="flex gap-2">
            {b.list !== undefined && (
              <span aria-hidden="true" className="select-none text-neutral-500" style={{ paddingLeft: `${b.list * 1.2}rem` }}>
                •
              </span>
            )}
            <p
              data-p={b.n}
              className={`min-h-[1.2em] min-w-0 flex-1 whitespace-pre-wrap break-words ${b.heading !== undefined ? `mt-3 ${HEADING[Math.min(b.heading, 3)]}` : "my-1"} ${b.align === "center" ? "text-center" : b.align === "right" ? "text-right" : ""}`}
            >
              {b.runs.map((run, k) => (
                <Run key={k} run={run} active={active} onComment={onComment} />
              ))}
            </p>
          </div>
        ),
      )}
    </>
  );
}

/**
 * A Word file read and reviewed in the page: comments and tracked changes shown; select words to comment on them or change them (as a tracked change); accept or
 * reject changes. The file stays a Word file, and a copy of it as it was is kept beside it.
 */
export function WordReview({ path, fill = false }: { path: string; fill?: boolean }) {
  const { t } = useI18n();
  const [state, setState] = useState<{ path: string; doc?: WordDoc; error?: string } | null>(null);
  const [selection, setSelection] = useState<Picked | null>(null);
  const [draft, setDraft] = useState<{ op: "comment" | "replace"; text: string } | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const load = useCallback(
    () =>
      getWordDoc(path)
        .then((doc) => setState({ path, doc }))
        .catch((e) => setState({ path, error: e instanceof Error ? e.message : String(e) })),
    [path],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const doc = state?.path === path ? state.doc : undefined;
  if (state?.path === path && state.error) return <p className="p-4 text-sm text-warn">{state.error}</p>;
  if (!doc) return <p className="p-6 text-sm text-soft">{t("Loading…")}</p>;

  const select = () => {
    if (draft) return;
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0) return;
    const found = picked(sel.getRangeAt(0));
    if (found === "several") {
      setSelection(null);
      setNote(t("Select words within one paragraph."));
    } else {
      setSelection(found);
      if (found) setNote("");
    }
  };

  const apply = async (change: Omit<WordChange, "version">) => {
    setBusy(true);
    setNote("");
    try {
      const next = await changeWordDoc(path, { ...change, version: doc.version });
      setState({ path, doc: next });
      setDraft(null);
      setSelection(null);
      window.getSelection()?.removeAllRanges();
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
      void load();
    } finally {
      setBusy(false);
    }
  };

  const goTo = (para: number) => document.getElementById(`word-p-${para}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
  const showComment = (id: string) => {
    setActive(id);
    document.getElementById(`word-c-${id}`)?.scrollIntoView({ block: "nearest" });
  };

  return (
    <div className={`flex min-h-0 flex-col gap-2 ${fill ? "h-full" : "h-[78vh]"}`}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {selection ? (
          <>
            <span className="max-w-[16rem] truncate text-soft" title={selection.quote}>
              {t("Selected: {text}", { text: selection.quote })}
            </span>
            <button type="button" className={small} onClick={() => setDraft({ op: "comment", text: "" })}>
              {t("Comment")}
            </button>
            <button type="button" className={small} onClick={() => setDraft({ op: "replace", text: selection.quote })}>
              {t("Suggest a change")}
            </button>
            <button type="button" className={small} disabled={busy} onClick={() => apply({ op: "replace", ...selection, text: "" })}>
              {t("Suggest deleting")}
            </button>
          </>
        ) : (
          <span className="text-soft">{t("Select words in the text to comment on them or suggest a change.")}</span>
        )}
        {doc.changes.length > 0 && (
          <span className="ml-auto flex gap-2">
            <button type="button" className={small} disabled={busy} onClick={() => window.confirm(t("Accept all {n} changes?", { n: doc.changes.length })) && apply({ op: "accept_all" })}>
              {t("Accept all")}
            </button>
            <button type="button" className={small} disabled={busy} onClick={() => window.confirm(t("Reject all {n} changes?", { n: doc.changes.length })) && apply({ op: "reject_all" })}>
              {t("Reject all")}
            </button>
          </span>
        )}
      </div>
      {draft && selection && (
        <form
          className="space-y-1 rounded-lg border border-accent bg-card p-2"
          onSubmit={(e) => {
            e.preventDefault();
            void apply({ op: draft.op, ...selection, text: draft.text });
          }}
        >
          <textarea autoFocus rows={2} value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} aria-label={draft.op === "comment" ? t("Comment") : t("Replacement text")} placeholder={draft.op === "comment" ? t("Write the comment") : t("Replacement text")} className="w-full rounded-md border border-line bg-paper px-2 py-1 text-sm outline-none focus:border-accent" />
          <div className="flex gap-2">
            <button type="submit" disabled={busy || (draft.op === "comment" ? !draft.text.trim() : draft.text === selection.quote)} className={small}>
              {busy ? t("Saving…") : t("Save")}
            </button>
            <button type="button" className={small} onClick={() => setDraft(null)}>
              {t("Cancel")}
            </button>
          </div>
        </form>
      )}
      {note && <p role="status" className="text-xs text-warn">{note}</p>}
      <div className="flex min-h-0 flex-1 gap-2">
        <div onMouseUp={select} onKeyUp={select} className="min-h-0 min-w-0 flex-1 overflow-auto rounded-md border border-line bg-white px-6 py-4 text-[15px] leading-relaxed text-neutral-900">
          <div className="mx-auto max-w-[760px]">
            <Blocks blocks={doc.blocks} active={active} onComment={showComment} />
          </div>
        </div>
        {(doc.comments.length > 0 || doc.changes.length > 0) && (
          <aside aria-label={t("Comments and changes")} className="w-56 shrink-0 space-y-3 overflow-y-auto text-xs">
            {doc.comments.length > 0 && (
              <div className="space-y-1.5">
                <p className="font-medium">{t("Comments ({n})", { n: doc.comments.length })}</p>
                {doc.comments.map((c) => (
                  <div key={c.id} id={`word-c-${c.id}`} className={`rounded-md border p-2 ${active === c.id ? "border-amber-500 bg-amber-50 dark:bg-card" : "border-line"}`}>
                    <button
                      type="button"
                      className="block w-full text-left"
                      onClick={() => {
                        setActive(c.id);
                        document.querySelector(`.bg-amber-300`)?.scrollIntoView({ block: "center" });
                      }}
                    >
                      <span className="block text-soft">{c.author}</span>
                      <span className="block whitespace-pre-wrap break-words">{c.text}</span>
                    </button>
                    <button type="button" disabled={busy} className="mt-1 text-soft hover:text-warn" onClick={() => window.confirm(t("Delete this comment?")) && apply({ op: "delete_comment", id: c.id })}>
                      {t("Delete")}
                    </button>
                  </div>
                ))}
              </div>
            )}
            {doc.changes.length > 0 && (
              <div className="space-y-1.5">
                <p className="font-medium">{t("Tracked changes ({n})", { n: doc.changes.length })}</p>
                {doc.changes.map((c) => (
                  <div key={`${c.type}-${c.id}`} className="rounded-md border border-line p-2">
                    <button type="button" className="block w-full text-left" onClick={() => goTo(c.para)}>
                      <span className="block text-soft">
                        {c.type === "ins" ? t("Inserted") : c.type === "del" ? t("Deleted") : t("Formatting")}
                        {c.author ? ` · ${c.author}` : ""}
                      </span>
                      <span className={`line-clamp-3 break-words ${c.type === "del" ? "line-through" : ""}`}>{c.text}</span>
                    </button>
                    <span className="mt-1 flex gap-2">
                      <button type="button" disabled={busy} className="text-accent hover:underline" onClick={() => apply({ op: "accept", id: c.id })}>
                        {t("Accept change")}
                      </button>
                      <button type="button" disabled={busy} className="text-soft hover:text-warn" onClick={() => apply({ op: "reject", id: c.id })}>
                        {t("Reject change")}
                      </button>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </aside>
        )}
      </div>
    </div>
  );
}
