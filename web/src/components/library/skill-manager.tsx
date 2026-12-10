"use client";

import { useState } from "react";
import { GitHubTokenCard } from "@/components/settings/github-token";
import { applySkillUpdates, checkSkillUpdates, createSkill, importSkill, updateSkill, uploadSkill, type Skill, type SkillInput, type SkillUpdate } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Writing, importing and updating skills. They sit on the Skills tab of the mounts page, the one page of the skills: a project chooses among the skills there and they are managed there. */

export const EMPTY_SKILL: SkillInput = { id: "", title: "", description: "", category: "", when_to_use: "", avoid: "", uses: "", chain: "", body: "" };

const inputCls = "w-full rounded-md border border-line bg-paper px-2.5 py-1.5 outline-none focus:border-accent";

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block text-sm">
      <span className="font-medium">{label}</span>
      {hint && <span className="ml-2 text-xs text-soft">{hint}</span>}
      <div className="mt-1">{children}</div>
    </label>
  );
}

/** Import a skill from a web address or a file, check the imported ones for changes, and keep the GitHub token that private addresses need. */
export function SkillImportPanel({ onChanged }: { onChanged: () => void }) {
  const { t } = useI18n();
  const [url, setUrl] = useState("");
  const [msg, setMsg] = useState("");
  const [updates, setUpdates] = useState<SkillUpdate[] | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [checking, setChecking] = useState(false);
  const [updateMsg, setUpdateMsg] = useState("");

  const done = (skill: Skill) => {
    setMsg(`${t("Imported")}: ${skill.title}. ${t("It is now one of your skills; check it before you rely on it.")}`);
    onChanged();
  };
  const fromFile = async (file: File | undefined) => {
    if (!file) return;
    setMsg("");
    try {
      done(await uploadSkill(file.name, await file.text()));
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };
  const fromUrl = async () => {
    setMsg("");
    try {
      done(await importSkill(url.trim()));
      setUrl("");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };
  const check = async () => {
    setChecking(true);
    setUpdateMsg("");
    try {
      const r = await checkSkillUpdates();
      setUpdates(r.updates);
      setPicked(r.updates.filter((u) => u.changed).map((u) => u.skill_id));
    } catch (e) {
      setUpdates(null);
      setUpdateMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setChecking(false);
    }
  };
  const apply = async () => {
    try {
      const r = await applySkillUpdates(picked);
      setUpdateMsg(t("Updated {n} skill(s).", { n: r.updated.length }));
      setUpdates(null);
      setPicked([]);
      onChanged();
    } catch (e) {
      setUpdateMsg(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-line bg-card p-3">
        <p className="text-xs text-soft">{t("Import a skill from a web address: a raw Markdown file, or a GitHub file page. Only import skills you trust, because the agent follows their text.")}</p>
        <p className="mt-1 text-xs">
          <a href="/library" className="text-accent hover:underline">
            {t("Or browse the community library (curated skills, tools and databases) →")}
          </a>
        </p>
        <div className="mt-2 flex flex-wrap gap-2">
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://github.com/owner/repo/blob/main/skill.md"
            aria-label={t("Skill address")}
            className="min-w-0 flex-1 rounded-lg border border-line bg-paper px-3 py-2 text-sm outline-none focus:border-accent"
          />
          <button type="button" disabled={!url.trim()} onClick={fromUrl} className="rounded-lg border border-line px-4 py-2 text-sm hover:border-accent disabled:opacity-50">
            {t("Import")}
          </button>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-soft">{t("Or upload a skill file from this computer (SKILL.md or any Markdown file with a title in its front matter):")}</span>
          <input
            type="file"
            accept=".md,.markdown,.txt"
            aria-label={t("Upload a skill file")}
            onChange={(e) => {
              void fromFile(e.target.files?.[0]);
              e.target.value = "";
            }}
            className="text-xs"
          />
        </div>
        {msg && <p className="mt-2 text-xs text-soft">{msg}</p>}
        <div className="mt-3 border-t border-line pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-soft">{t("Imported skills from GitHub are checked for changes only when you ask. Changed ones are selected; nothing is replaced until you apply.")}</p>
            <button type="button" onClick={check} disabled={checking} className="rounded-lg border border-line px-3 py-1 text-xs hover:border-accent disabled:opacity-50">
              {checking ? t("Checking…") : t("Check for updates")}
            </button>
          </div>
          {updates !== null && (
            <div className="mt-2 space-y-2">
              {updates.length === 0 ? (
                <p className="text-xs text-soft">{t("All imported skills are up to date.")}</p>
              ) : (
                <>
                  <ul className="space-y-1">
                    {updates.map((u) => (
                      <li key={u.skill_id} className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={picked.includes(u.skill_id)}
                          onChange={(e) => setPicked((p) => (e.target.checked ? [...p, u.skill_id] : p.filter((x) => x !== u.skill_id)))}
                          aria-label={t("Update {name}", { name: u.title })}
                        />
                        <span>{u.title}</span>
                        <span className="text-xs text-soft">{u.changed ? t("changed upstream") : t("newer commit, same content")}</span>
                      </li>
                    ))}
                  </ul>
                  <button type="button" onClick={apply} disabled={picked.length === 0} className="rounded-lg bg-accent px-3 py-1 text-xs text-white disabled:opacity-50">
                    {t("Update selected")}
                  </button>
                </>
              )}
            </div>
          )}
          {updateMsg && <p className="mt-2 text-xs text-soft">{updateMsg}</p>}
        </div>
      </div>
      <GitHubTokenCard />
    </div>
  );
}

/** The form that writes a new skill or edits one of the person's own. `isNew` lets the id be chosen; `onSaved` gets the saved skill. */
export function SkillEditor({ initial, isNew, onSaved, onCancel }: { initial: SkillInput; isNew: boolean; onSaved: (s: Skill) => void; onCancel: () => void }) {
  const { t } = useI18n();
  const [editing, setEditing] = useState<SkillInput>(initial);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof SkillInput) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setEditing((cur) => ({ ...cur, [k]: e.target.value }));
  const save = async () => {
    setError(null);
    try {
      onSaved(isNew ? await createSkill(editing) : await updateSkill(editing.id!, editing));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <form
      className="mx-auto max-w-3xl space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <h2 className="font-serif text-2xl font-semibold">{isNew ? t("New skill") : t("Edit skill")}</h2>
      {error && <p className="rounded-lg border border-warn/50 bg-card p-3 text-sm text-warn">{error}</p>}
      {isNew && (
        <Field label={t("Skill ID")} hint={t("Lowercase letters, digits, underscores and hyphens. Cannot be changed after creation.")}>
          <input className={inputCls} value={editing.id ?? ""} onChange={set("id")} placeholder={t("e.g. {example}", { example: "my-rnaseq-qc" })} />
        </Field>
      )}
      <Field label={t("Title")}>
        <input className={inputCls} value={editing.title ?? ""} onChange={set("title")} />
      </Field>
      <Field label={t("One-line summary")}>
        <input className={inputCls} value={editing.description ?? ""} onChange={set("description")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("Category")}>
          <input className={inputCls} value={editing.category ?? ""} onChange={set("category")} />
        </Field>
        <Field label={t("Main dependencies")} hint={t("Tools or packages, comma-separated")}>
          <input className={inputCls} value={editing.uses ?? ""} onChange={set("uses")} />
        </Field>
      </div>
      <Field label={t("When to use")}>
        <input className={inputCls} value={editing.when_to_use ?? ""} onChange={set("when_to_use")} />
      </Field>
      <Field label={t("Not for / use instead")}>
        <input className={inputCls} value={editing.avoid ?? ""} onChange={set("avoid")} />
      </Field>
      <Field label={t("Upstream / downstream")} hint={t("Upstream skills or outputs it depends on")}>
        <input className={inputCls} value={editing.chain ?? ""} onChange={set("chain")} />
      </Field>
      <Field label={t("Body (Markdown)")} hint={t("Steps, input and output conventions, cautions")}>
        <textarea className={`${inputCls} min-h-[18rem] font-mono text-code`} value={editing.body ?? ""} onChange={set("body")} />
      </Field>
      <div className="flex gap-2">
        <button type="submit" className="rounded-lg bg-accent px-4 py-2 text-sm text-white dark:text-black">
          {t("Save")}
        </button>
        <button type="button" onClick={onCancel} className="rounded-lg border border-line px-4 py-2 text-sm">
          {t("Cancel")}
        </button>
      </div>
    </form>
  );
}
