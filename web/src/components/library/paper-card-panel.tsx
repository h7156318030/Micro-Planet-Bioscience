"use client";

import { useEffect, useState } from "react";
import { deletePaperCard, editPaperCard, getPaperCard, makePaperCard, type CardFacts, type PaperCard, type SavedPaper } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { inputCls } from "@/components/settings/ui";

const FIELDS: { key: keyof CardFacts; label: string }[] = [
  { key: "question", label: "Question" },
  { key: "method", label: "Method" },
  { key: "data", label: "Data and sample" },
  { key: "results", label: "Main results" },
  { key: "limitations", label: "Limitations" },
  { key: "takeaway", label: "Why it matters" },
];

/**
 * The key-facts card of one paper: the points it is read for, written once by the model from the full text the app has saved, and
 * correctable by the user. The full text is sent to the model chosen in Settings → Models, and only when the user asks for the card.
 */
export function PaperCardPanel({ paper, onChanged }: { paper: SavedPaper; onChanged: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [card, setCard] = useState<PaperCard | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<CardFacts>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const hasFullText = paper.has_text || paper.has_pdf;

  useEffect(() => {
    if (!open) return;
    getPaperCard(paper.id)
      .then((r) => setCard(r.card))
      .catch(() => setCard(null));
  }, [open, paper.id]);

  const fail = (e: unknown) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });

  const write = () => {
    setBusy(true);
    setMsg(null);
    makePaperCard(paper.id)
      .then((r) => {
        setCard(r.card);
        setMsg({ ok: true, text: t("Key facts written from the full text. Check them against the paper.") });
        onChanged();
      })
      .catch(fail)
      .finally(() => setBusy(false));
  };

  const save = () => {
    setBusy(true);
    setMsg(null);
    editPaperCard(paper.id, draft)
      .then((r) => {
        setCard(r.card);
        setEditing(false);
        setMsg({ ok: true, text: t("Saved. The card now says it was edited by you.") });
        onChanged();
      })
      .catch(fail)
      .finally(() => setBusy(false));
  };

  const remove = () => {
    if (!window.confirm(t("Delete the key facts of this paper? The paper and its text stay."))) return;
    setBusy(true);
    deletePaperCard(paper.id)
      .then(() => {
        setCard(null);
        setEditing(false);
        onChanged();
      })
      .catch(fail)
      .finally(() => setBusy(false));
  };

  return (
    <div className="mt-3 text-xs">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="text-soft hover:text-accent">
        {open ? "▾ " : "▸ "}
        {t("Key facts")}
      </button>
      {open && (
        <div className="mt-2 space-y-2 rounded-lg border border-line bg-codebg p-3">
          {msg && <p className={msg.ok ? "text-accent" : "text-warn"}>{msg.text}</p>}
          {card === undefined && <p className="text-soft">{t("Loading…")}</p>}

          {card === null && (
            <div className="space-y-2">
              <p className="text-soft">{t("No key facts yet.")}</p>
              {!hasFullText && <p className="text-soft">{t("Get the full text first (Find full text, or upload the PDF). The abstract alone is not enough.")}</p>}
              <button type="button" disabled={busy || !hasFullText} onClick={write} className="rounded-md bg-accent px-3 py-1 text-white disabled:opacity-40 dark:text-black">
                {busy ? t("Reading the full text…") : t("Write key facts")}
              </button>
              <p className="text-soft">{t("The full text is sent to the model chosen in Settings → Models.")}</p>
            </div>
          )}

          {card && !editing && (
            <div className="space-y-2">
              <p className="text-soft">
                {card.source === "edited" ? t("Edited by you.") : t("Written by the assistant from the full text. Check it against the paper.")}
              </p>
              <dl className="space-y-1.5">
                {FIELDS.filter((f) => card.facts[f.key]).map((f) => (
                  <div key={f.key}>
                    <dt className="font-medium text-soft">{t(f.label)}</dt>
                    <dd className="whitespace-pre-wrap">{card.facts[f.key]}</dd>
                  </div>
                ))}
              </dl>
              <div className="flex flex-wrap gap-3 pt-1">
                <button type="button" disabled={busy} onClick={() => { setDraft({ ...card.facts }); setEditing(true); }} className="text-accent hover:underline disabled:opacity-40">
                  {t("Edit")}
                </button>
                <button type="button" disabled={busy || !hasFullText} onClick={write} className="text-soft hover:text-ink disabled:opacity-40">
                  {t("Write again")}
                </button>
                <button type="button" disabled={busy} onClick={remove} className="text-soft hover:text-warn disabled:opacity-40">
                  {t("Delete card")}
                </button>
              </div>
            </div>
          )}

          {card && editing && (
            <div className="space-y-2">
              {FIELDS.map((f) => (
                <label key={f.key} className="block">
                  <span className="text-soft">{t(f.label)}</span>
                  <textarea
                    rows={2}
                    className={`${inputCls} mt-1`}
                    value={draft[f.key] ?? ""}
                    onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })}
                  />
                </label>
              ))}
              <div className="flex gap-3">
                <button type="button" disabled={busy} onClick={save} className="rounded-md bg-accent px-3 py-1 text-white disabled:opacity-40 dark:text-black">
                  {t("Save")}
                </button>
                <button type="button" onClick={() => setEditing(false)} className="text-soft hover:text-ink">
                  {t("Cancel")}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
