"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Card, Segmented, alertError, btnDanger, btnPrimary, btnSecondary, btnSmall, inputCls } from "@/components/settings/ui";
import {
  createLibraryTemplate,
  deleteLibraryTemplate,
  listLibraryTemplates,
  updateLibraryTemplate,
  type LibraryTemplate,
  type LibraryTemplateInput,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { setPrefill } from "@/lib/prefill";
import { TEMPLATES, TEMPLATE_GROUPS, templateText, type TemplateGroup } from "@/lib/templates";

const GROUP_LABEL: Record<TemplateGroup, string> = {
  review: "Literature",
  design: "Study design",
  analysis: "Analysis and figures",
  writing: "Writing",
};

type Filter = "all" | "mine" | TemplateGroup;

/** One template as the list shows it: the user's own, or a built-in one. */
type Row = { key: string; mine: boolean; id: string; title: string; yields: string; group: TemplateGroup; prompt: string };

/** The form for a new template, or for editing one of the user's (id set). */
type Editing = { id: string | null; title: string; group: TemplateGroup; yields: string; prompt: string };

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Library → Templates: ready-made research tasks, and the user's own. Each starts a new task with its text filled in. */
export function TemplatesView() {
  const { t, lang } = useI18n();
  const router = useRouter();
  const [mine, setMine] = useState<LibraryTemplate[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [copied, setCopied] = useState<string | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const load = () =>
    listLibraryTemplates()
      .then((r) => {
        setMine(r.templates);
        setLoadError(null);
      })
      .catch((e) => setLoadError(message(e)));

  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, []);

  const rows: Row[] = [
    ...(mine ?? []).map((m) => ({
      key: `mine-${m.id}`,
      mine: true,
      id: m.id,
      title: m.title,
      yields: m.yields,
      group: m.group as TemplateGroup,
      prompt: m.prompt,
    })),
    ...TEMPLATES.map((x) => ({
      key: `built-${x.id}`,
      mine: false,
      id: x.id,
      title: lang === "zh" ? x.title.zh : x.title.en,
      yields: lang === "zh" ? x.yields.zh : x.yields.en,
      group: x.group,
      prompt: templateText(x, lang),
    })),
  ];
  const shown = rows.filter((r) => filter === "all" || (filter === "mine" ? r.mine : r.group === filter));

  const use = (prompt: string) => {
    setPrefill(prompt);
    router.push("/");
  };

  const copy = async (key: string, prompt: string) => {
    try {
      await navigator.clipboard.writeText(prompt);
      setCopied(key);
      setTimeout(() => setCopied((c) => (c === key ? null : c)), 1500);
    } catch {
      // The clipboard is not available here; the text stays on screen to copy by hand.
    }
  };

  const openNew = (from?: Row) => {
    setFormError(null);
    setEditing(
      from
        ? { id: null, title: from.title, group: from.group, yields: from.yields, prompt: from.prompt }
        : { id: null, title: "", group: "analysis", yields: "", prompt: "" },
    );
  };

  const openEdit = (r: Row) => {
    setFormError(null);
    setEditing({ id: r.id, title: r.title, group: r.group, yields: r.yields, prompt: r.prompt });
  };

  const save = async () => {
    if (!editing) return;
    const body: LibraryTemplateInput = {
      title: editing.title.trim(),
      group: editing.group,
      yields: editing.yields.trim(),
      prompt: editing.prompt.trim(),
    };
    if (!body.title || !body.prompt) {
      setFormError(t("A template needs a title and a prompt."));
      return;
    }
    setSaving(true);
    setFormError(null);
    try {
      if (editing.id) await updateLibraryTemplate(editing.id, body);
      else await createLibraryTemplate(body);
      setEditing(null);
      await load();
    } catch (e) {
      setFormError(message(e));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (r: Row) => {
    if (!window.confirm(t("Move “{title}” to the trash? You can bring it back from there.", { title: r.title }))) return;
    try {
      await deleteLibraryTemplate(r.id);
      await load();
    } catch (e) {
      setLoadError(message(e));
    }
  };

  return (
    <div className="space-y-6">
      {loadError && <p className={alertError}>{loadError}</p>}

      {editing && (
        <Card title={editing.id ? t("Edit template") : t("New template")}>
          <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
            <label className="space-y-1 text-sm">
              <span className="text-soft">{t("Title")}</span>
              <input className={inputCls} value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} maxLength={80} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-soft">{t("Group")}</span>
              <select
                className={inputCls}
                value={editing.group}
                onChange={(e) => setEditing({ ...editing, group: e.target.value as TemplateGroup })}
              >
                {TEMPLATE_GROUPS.map((g) => (
                  <option key={g} value={g}>
                    {t(GROUP_LABEL[g])}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="block space-y-1 text-sm">
            <span className="text-soft">{t("What it gives you")}</span>
            <input className={inputCls} value={editing.yields} onChange={(e) => setEditing({ ...editing, yields: e.target.value })} maxLength={200} />
          </label>
          <label className="block space-y-1 text-sm">
            <span className="text-soft">{t("Prompt")}</span>
            <textarea
              className={`${inputCls} min-h-28`}
              rows={5}
              value={editing.prompt}
              onChange={(e) => setEditing({ ...editing, prompt: e.target.value })}
              maxLength={4000}
              placeholder={t("Put the parts to fill in inside [brackets].")}
            />
          </label>
          {formError && <p className={alertError}>{formError}</p>}
          <div className="flex gap-2">
            <button type="button" onClick={save} disabled={saving} className={btnPrimary}>
              {saving ? t("Saving…") : t("Save")}
            </button>
            <button type="button" onClick={() => setEditing(null)} className={btnSecondary}>
              {t("Cancel")}
            </button>
          </div>
        </Card>
      )}

      <Card hint={t("Ready-made research tasks, and your own. Each one starts a new task with its text filled in; change the parts in [brackets] before you send it.")}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segmented
            label={t("Template group")}
            value={filter}
            onChange={setFilter}
            options={[
              { id: "all" as Filter, label: t("All") },
              { id: "mine" as Filter, label: t("Mine") },
              ...TEMPLATE_GROUPS.map((g) => ({ id: g as Filter, label: t(GROUP_LABEL[g]) })),
            ]}
          />
          <button type="button" onClick={() => openNew()} className={btnPrimary}>
            {t("New template")}
          </button>
        </div>

        {mine === null && !loadError && <p className="text-sm text-soft">{t("Loading…")}</p>}
        {shown.length === 0 && mine !== null && <p className="text-sm text-soft">{t("You have no templates in this group yet.")}</p>}

        <ul className="divide-y divide-line">
          {shown.map((r) => (
            <li key={r.key} className="space-y-3 py-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium">{r.title}</p>
                  <p className="text-xs text-soft">
                    {t(GROUP_LABEL[r.group])}
                    {r.yields ? ` · ${r.yields}` : ""}
                    {r.mine ? ` · ${t("Your template")}` : ` · ${t("Built in")}`}
                  </p>
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                  {r.mine ? (
                    <>
                      <button type="button" onClick={() => openEdit(r)} className={btnSmall}>
                        {t("Edit")}
                      </button>
                      <button type="button" onClick={() => remove(r)} className={btnDanger}>
                        {t("Delete")}
                      </button>
                    </>
                  ) : (
                    <button type="button" onClick={() => openNew(r)} className={btnSmall}>
                      {t("Save a copy")}
                    </button>
                  )}
                  <button type="button" onClick={() => copy(r.key, r.prompt)} className={btnSmall}>
                    {copied === r.key ? t("Copied") : t("Copy prompt")}
                  </button>
                  <button type="button" onClick={() => use(r.prompt)} className={btnSecondary}>
                    {t("Use in a new task")}
                  </button>
                </div>
              </div>
              <p className="whitespace-pre-wrap rounded-md bg-card p-3 text-sm leading-relaxed text-ink-2">{r.prompt}</p>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
