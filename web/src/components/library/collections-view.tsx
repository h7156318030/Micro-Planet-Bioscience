"use client";

import { useEffect, useState } from "react";
import {
  DOC_TYPES,
  collectionPapers,
  createCollection,
  deleteCollection,
  listCollections,
  listPapers,
  updateCollection,
  type Collection,
  type CollectionRule,
  type DocType,
  type PaperStatus,
  type SavedPaper,
} from "@/lib/api";
import { STATUS_LABEL } from "@/components/library/paper-detail";
import { Card, alertError, btnPrimary, btnSecondary, btnSmall, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** The conditions as the form holds them (text), and as the server takes them. */
type RuleDraft = { words: string; tags: string; status: PaperStatus | ""; year_from: string; year_to: string; journal: string; doc_type: DocType | ""; min_rating: number; has_pdf: boolean };
const EMPTY_RULE: RuleDraft = { words: "", tags: "", status: "", year_from: "", year_to: "", journal: "", doc_type: "", min_rating: 0, has_pdf: false };

const draftOf = (r: CollectionRule | null): RuleDraft => ({
  words: r?.words ?? "",
  tags: (r?.tags ?? []).join(", "),
  status: r?.status ?? "",
  year_from: r?.year_from ?? "",
  year_to: r?.year_to ?? "",
  journal: r?.journal ?? "",
  doc_type: r?.doc_type ?? "",
  min_rating: r?.min_rating ?? 0,
  has_pdf: Boolean(r?.has_pdf),
});
const ruleOf = (d: RuleDraft): CollectionRule => ({
  words: d.words.trim(),
  tags: d.tags.split(",").map((x) => x.trim()).filter(Boolean),
  status: d.status,
  year_from: d.year_from.trim(),
  year_to: d.year_to.trim(),
  journal: d.journal.trim(),
  doc_type: d.doc_type,
  min_rating: d.min_rating,
  has_pdf: d.has_pdf,
});

/** What a rule asks for, in words, as small chips. */
export function RuleChips({ rule }: { rule: CollectionRule | null }) {
  const { t } = useI18n();
  if (!rule) return null;
  const chips: string[] = [];
  if (rule.words) chips.push(`“${rule.words}”`);
  if (rule.tags?.length) chips.push(`${t("Tag")}: ${rule.tags.join(" / ")}`);
  if (rule.status) chips.push(t(STATUS_LABEL[rule.status]));
  if (rule.year_from || rule.year_to) chips.push(`${rule.year_from || "…"}–${rule.year_to || "…"}`);
  if (rule.journal) chips.push(`${t("Journal")}: ${rule.journal}`);
  if (rule.doc_type) chips.push(t(DOC_TYPES.find((d) => d.id === rule.doc_type)?.label ?? rule.doc_type));
  if (rule.min_rating) chips.push(`${"★".repeat(rule.min_rating)} ${t("and up")}`);
  if (rule.has_pdf) chips.push(t("With full text"));
  return (
    <p className="flex flex-wrap gap-1">
      {chips.map((c) => (
        <span key={c} className="rounded-full bg-codebg px-2 py-0.5 text-xs text-soft">
          {c}
        </span>
      ))}
    </p>
  );
}

function RuleForm({ draft, onChange }: { draft: RuleDraft; onChange: (d: RuleDraft) => void }) {
  const { t } = useI18n();
  const set = <K extends keyof RuleDraft>(k: K, v: RuleDraft[K]) => onChange({ ...draft, [k]: v });
  const label = "block text-xs text-soft";
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <label className={`${label} sm:col-span-2`}>
        {t("Words in the title, authors, journal or abstract")}
        <input className={`${inputCls} mt-1 text-ink`} value={draft.words} onChange={(e) => set("words", e.target.value)} placeholder={t("for example: potency assay")} />
      </label>
      <label className={label}>
        {t("Tags (any of these)")}
        <input className={`${inputCls} mt-1 text-ink`} value={draft.tags} onChange={(e) => set("tags", e.target.value)} placeholder="car-t, cmc" />
      </label>
      <label className={label}>
        {t("Journal contains")}
        <input className={`${inputCls} mt-1 text-ink`} value={draft.journal} onChange={(e) => set("journal", e.target.value)} />
      </label>
      <div className="grid grid-cols-2 gap-2">
        <label className={label}>
          {t("From year")}
          <input className={`${inputCls} mt-1 text-ink`} inputMode="numeric" maxLength={4} value={draft.year_from} onChange={(e) => set("year_from", e.target.value)} placeholder="2020" />
        </label>
        <label className={label}>
          {t("To year")}
          <input className={`${inputCls} mt-1 text-ink`} inputMode="numeric" maxLength={4} value={draft.year_to} onChange={(e) => set("year_to", e.target.value)} placeholder="2026" />
        </label>
      </div>
      <label className={label}>
        {t("Reading status")}
        <select className={`${inputCls} mt-1 text-ink`} value={draft.status} onChange={(e) => set("status", e.target.value as PaperStatus | "")}>
          <option value="">{t("Any")}</option>
          {(Object.keys(STATUS_LABEL) as PaperStatus[]).map((s) => (
            <option key={s} value={s}>
              {t(STATUS_LABEL[s])}
            </option>
          ))}
        </select>
      </label>
      <label className={label}>
        {t("Type")}
        <select className={`${inputCls} mt-1 text-ink`} value={draft.doc_type} onChange={(e) => set("doc_type", e.target.value as DocType | "")}>
          <option value="">{t("Any")}</option>
          {DOC_TYPES.map((d) => (
            <option key={d.id} value={d.id}>
              {t(d.label)}
            </option>
          ))}
        </select>
      </label>
      <label className={label}>
        {t("Rating")}
        <select className={`${inputCls} mt-1 text-ink`} value={draft.min_rating} onChange={(e) => set("min_rating", Number(e.target.value))}>
          <option value={0}>{t("Any rating")}</option>
          {[5, 4, 3, 2, 1].map((n) => (
            <option key={n} value={n}>
              {"★".repeat(n)} {t("and up")}
            </option>
          ))}
        </select>
      </label>
      <label className="flex items-center gap-2 self-end pb-2 text-sm">
        <input type="checkbox" checked={draft.has_pdf} onChange={(e) => set("has_pdf", e.target.checked)} />
        {t("Only papers with full text")}
      </label>
    </div>
  );
}

/** 合集: groups of papers. A manual collection holds the papers you put in it; a smart one holds whatever matches its conditions now, so a paper
 *  saved tomorrow joins it by itself. Deleting a collection keeps its papers. */
export function CollectionsView({ onChanged }: { onChanged?: () => void } = {}) {
  const { t } = useI18n();
  const [items, setItems] = useState<Collection[] | null>(null);
  const [name, setName] = useState("");
  const [smart, setSmart] = useState(false);
  const [rule, setRule] = useState<RuleDraft>(EMPTY_RULE);
  const [editing, setEditing] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [papers, setPapers] = useState<SavedPaper[]>([]);
  const [all, setAll] = useState<SavedPaper[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e));
  const load = () =>
    listCollections()
      .then((r) => setItems(r.collections))
      .catch(fail);

  useEffect(() => {
    load();
  }, []);

  const open = (id: string) => {
    setOpenId(id);
    setAdding(false);
    setEditing(false);
    setRenaming(null);
    collectionPapers(id)
      .then((r) => setPapers(r.papers))
      .catch(fail);
  };

  const create = async () => {
    if (!name.trim()) return;
    setError(null);
    try {
      const c = await createCollection(name, smart ? ruleOf(rule) : undefined);
      setName("");
      setSmart(false);
      setRule(EMPTY_RULE);
      await load();
      onChanged?.();
      open(c.id);
    } catch (e) {
      fail(e);
    }
  };

  const startAdding = async (c: Collection) => {
    setAdding(true);
    setPicked(new Set(c.paper_ids));
    if (!all) {
      const r = await listPapers().catch(() => null);
      setAll(r ? (r.papers as SavedPaper[]) : []);
    }
  };

  const saveAdding = async (id: string) => {
    setError(null);
    try {
      await updateCollection(id, { paper_ids: [...picked] });
      setAdding(false);
      await load();
      onChanged?.();
      open(id);
    } catch (e) {
      fail(e);
    }
  };

  const saveRule = async (c: Collection) => {
    setError(null);
    try {
      await updateCollection(c.id, { rule: ruleOf(rule) });
      setEditing(false);
      await load();
      onChanged?.();
      open(c.id);
    } catch (e) {
      fail(e);
    }
  };

  const saveRename = async (c: Collection) => {
    const trimmed = (renaming ?? "").trim();
    if (!trimmed) return;
    setError(null);
    try {
      await updateCollection(c.id, { name: trimmed });
      setRenaming(null);
      await load();
      onChanged?.();
    } catch (e) {
      fail(e);
    }
  };

  const remove = async (id: string) => {
    if (!window.confirm(t("Move this collection to the trash? Its papers stay in the library, and you can bring it back from the trash."))) return;
    try {
      await deleteCollection(id);
      setOpenId(null);
      await load();
      onChanged?.();
    } catch (e) {
      fail(e);
    }
  };

  const current = items?.find((c) => c.id === openId) ?? null;

  return (
    <div className="space-y-6">
      {error && <div className={alertError}>{error}</div>}
      <Card title={t("Collections")} hint={t("Group papers yourself, or let a smart collection gather the papers that match your conditions. Deleting a collection keeps its papers.")}>
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <input className={`${inputCls} max-w-xs`} value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Collection name")} onKeyDown={(e) => e.key === "Enter" && create()} />
            <label className="flex items-center gap-1.5 text-sm">
              <input type="checkbox" checked={smart} onChange={(e) => setSmart(e.target.checked)} />
              {t("Smart collection")}
            </label>
            <button type="button" onClick={create} disabled={!name.trim()} className={btnPrimary}>
              {t("Create")}
            </button>
          </div>
          {smart && (
            <div className="rounded-xl border border-line bg-panel p-3">
              <p className="mb-2 text-xs text-soft">{t("A paper joins when it meets every condition you fill in. Tags match when any one of them is on the paper.")}</p>
              <RuleForm draft={rule} onChange={setRule} />
            </div>
          )}
        </div>
        {items === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
        {items && items.length === 0 && <p className="text-sm text-ink-2">{t("No collections yet.")}</p>}
        {items && items.length > 0 && (
          <ul className="divide-y divide-line">
            {items.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => open(c.id)} className={`flex w-full items-center justify-between gap-3 py-2.5 text-left text-sm ${openId === c.id ? "font-medium" : ""}`}>
                  <span className="flex min-w-0 items-center gap-2">
                    {c.smart && (
                      <span title={t("Smart collection")} className="shrink-0 rounded bg-accent-soft px-1.5 py-px text-[11px] text-accent">
                        {t("Smart")}
                      </span>
                    )}
                    <span className="truncate">{c.name}</span>
                  </span>
                  <span className="text-xs text-ink-2">{c.count}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {current && (
        <Card title={current.name} hint={current.smart ? t("Papers that meet the conditions now") : t("Papers in this collection")}>
          {current.smart && !editing && <RuleChips rule={current.rule} />}
          <div className="flex flex-wrap items-center gap-2">
            {current.smart ? (
              !editing ? (
                <button
                  type="button"
                  onClick={() => {
                    setRule(draftOf(current.rule));
                    setEditing(true);
                  }}
                  className={btnSecondary}
                >
                  {t("Change the conditions")}
                </button>
              ) : (
                <>
                  <button type="button" onClick={() => saveRule(current)} className={btnPrimary}>
                    {t("Save")}
                  </button>
                  <button type="button" onClick={() => setEditing(false)} className={btnSmall}>
                    {t("Cancel")}
                  </button>
                </>
              )
            ) : !adding ? (
              <button type="button" onClick={() => startAdding(current)} className={btnSecondary}>
                {t("Add papers")}
              </button>
            ) : (
              <button type="button" onClick={() => saveAdding(current.id)} className={btnPrimary}>
                {t("Done adding")}
              </button>
            )}
            <button type="button" onClick={() => setRenaming(current.name)} className={btnSmall}>
              {t("Rename")}
            </button>
            <button type="button" onClick={() => remove(current.id)} className={btnSmall}>
              {t("Delete collection")}
            </button>
          </div>

          {renaming !== null && (
            <form
              className="mt-3 flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void saveRename(current);
              }}
            >
              <input
                className={`${inputCls} max-w-xs`}
                value={renaming}
                onChange={(e) => setRenaming(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setRenaming(null)}
                aria-label={t("Collection name")}
                autoFocus
              />
              <button type="submit" disabled={!renaming.trim()} className={btnPrimary}>
                {t("Save")}
              </button>
              <button type="button" onClick={() => setRenaming(null)} className={btnSmall}>
                {t("Cancel")}
              </button>
            </form>
          )}

          {current.smart && editing && (
            <div className="mt-3 rounded-xl border border-line bg-panel p-3">
              <RuleForm draft={rule} onChange={setRule} />
            </div>
          )}

          {adding && (
            <div className="mt-4">
              <p className="mb-2 text-xs text-ink-2">{t("Choose the papers to put in this collection.")}</p>
              {all === null ? (
                <p className="text-sm text-ink-2">{t("Loading…")}</p>
              ) : (
                <ul className="max-h-80 divide-y divide-line overflow-y-auto">
                  {all.map((p) => (
                    <li key={p.id}>
                      <label className="flex cursor-pointer items-start gap-3 py-2 text-sm">
                        <input
                          type="checkbox"
                          className="mt-1 accent-[var(--accent)]"
                          checked={picked.has(p.id)}
                          onChange={(e) =>
                            setPicked((prev) => {
                              const n = new Set(prev);
                              if (e.target.checked) n.add(p.id);
                              else n.delete(p.id);
                              return n;
                            })
                          }
                        />
                        <span className="min-w-0">
                          <span className="block truncate">{p.title}</span>
                          <span className="block truncate text-xs text-ink-2">{[p.journal, p.year].filter(Boolean).join(" · ")}</span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {!adding && !editing && (
            <div className="mt-4">
              {papers.length === 0 ? (
                <p className="text-sm text-ink-2">{current.smart ? t("No paper meets these conditions yet.") : t("This collection is empty. Use Add papers to choose papers from your library.")}</p>
              ) : (
                <ul className="divide-y divide-line">
                  {papers.map((p) => (
                    <li key={p.id} className="py-2 text-sm">
                      <div className="truncate">{p.title}</div>
                      <div className="truncate text-xs text-ink-2">{[p.journal, p.year].filter(Boolean).join(" · ")}</div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
