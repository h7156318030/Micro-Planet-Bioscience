"use client";

import { useEffect, useRef, useState } from "react";
import {
  forgetLearned,
  getBrief,
  getKeptCv,
  getPrefs,
  getProfile,
  importNameSearch,
  importOrcid,
  importWebsite,
  keptCvFileUrl,
  learnNow,
  readKeptCv,
  readResume,
  readResumeFile,
  removeKeptCv,
  saveProfile,
  type CustomSection,
  type FocusTopic,
  type KeptCv,
  type ResumeProposal,
  type UserProfile,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, btnSmall, inputCls, btnSecondaryHover, panelStack, useUrlTab, Tabs } from "@/components/settings/ui";

/** Lists merged without repeats (a publication found twice is kept once). */
const mergeLists = (a: string[], b: string[]) => {
  const out = [...a];
  for (const x of b) if (!out.some((y) => y.toLowerCase() === x.toLowerCase())) out.push(x);
  return out;
};
/** The longest the page waits for a CV file: a little more than the server's own limit (CV_MODEL_SECONDS in core/profile.py). */
const CV_WAIT_MS = 150_000;

/** A text box that grows with its content, so a long entry (a publication) can be read and edited without scrolling inside a box. */
function GrowText({ value, onChange, label, placeholder, minRows = 2 }: { value: string; onChange: (v: string) => void; label: string; placeholder?: string; minRows?: number }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight + 2}px`;
  }, [value]);
  return (
    <textarea
      ref={ref}
      value={value}
      rows={minRows}
      aria-label={label}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      className={`${inputCls} resize-none overflow-hidden`}
    />
  );
}

/**
 * A list the user grows one entry at a time: each entry has its own box and a remove button, and "+ Add" appends an empty one. Empty
 * entries are dropped when the profile is saved.
 */
function RowList({ items, onChange, label, placeholder, addLabel, multiline = false }: {
  items: string[];
  onChange: (v: string[]) => void;
  label: string;
  placeholder?: string;
  addLabel: string;
  multiline?: boolean;
}) {
  const { t } = useI18n();
  return (
    <div className="space-y-2">
      {items.map((x, i) => (
        <div key={i} className="flex items-start gap-2">
          {multiline ? (
            <div className="min-w-0 flex-1">
              <GrowText label={`${label} ${i + 1}`} value={x} placeholder={placeholder} minRows={2} onChange={(v) => onChange(items.map((y, j) => (j === i ? v : y)))} />
            </div>
          ) : (
            <input
              className={`${inputCls} min-w-0 flex-1`}
              value={x}
              aria-label={`${label} ${i + 1}`}
              placeholder={placeholder}
              onChange={(e) => onChange(items.map((y, j) => (j === i ? e.target.value : y)))}
            />
          )}
          <button
            type="button"
            onClick={() => onChange(items.filter((_, j) => j !== i))}
            aria-label={t("Remove")}
            title={t("Remove")}
            className="mt-1.5 shrink-0 rounded-md px-2 py-1 text-xs text-soft hover:text-warn"
          >
            ✕
          </button>
        </div>
      ))}
      <button type="button" onClick={() => onChange([...items, ""])} className={btnSmall}>
        ＋ {addLabel}
      </button>
    </div>
  );
}

/**
 * About you: the one profile the app has, in three tabs. The basics (account fields, research areas, goals, the lists, the publications and
 * the modules the user adds), the recognition of information (from a CV, a personal web page, an ORCID record or a web search), and what the
 * app has learned from your own work. Dates and the morning brief are under Proactive agent. Nothing from a source is kept until you press Save.
 */
export function ProfileCard() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["basics", "recognise", "learned"] as const, "basics");
  const [draft, setDraft] = useState<UserProfile | null>(null);
  const [areas, setAreas] = useState<string[]>([]);
  const [newArea, setNewArea] = useState("");
  const [newModule, setNewModule] = useState("");
  const [focus, setFocus] = useState<FocusTopic[]>([]);
  const [cv, setCv] = useState("");
  const [autoSave, setAutoSave] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [reading, setReading] = useState<{ file: string; since: number } | null>(null);
  const [keepCv, setKeepCv] = useState(true); // keep the CV for the agent (the default; untick to read it without keeping it)
  const [kept, setKept] = useState<KeptCv | null>(null);
  const [now, setNow] = useState(0);
  const [orcid, setOrcid] = useState("");
  const [site, setSite] = useState("");
  const [search, setSearch] = useState({ name: "", institution: "" });
  const cvAbort = useRef<AbortController | null>(null);

  // while a CV is being read, show how long it has taken (the model can take a minute on a long CV)
  useEffect(() => {
    if (!reading) return;
    const i = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(i);
  }, [reading]);

  const load = async () => {
    try {
      const [p, b, pr] = await Promise.all([getProfile(), getBrief(), getPrefs()]);
      setDraft({ ...p, publications: p.publications ?? [], custom_sections: p.custom_sections ?? [] });
      setFocus(b.focus);
      setAreas(pr.areas);
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };

  useEffect(() => {
    load();
  }, []);

  // Every hook runs before the early return below: a hook after it would change the hook order between renders (React error #310).
  useEffect(() => {
    getKeptCv()
      .then((r) => setKept(r.cv))
      .catch(() => {});
  }, []);

  if (!draft) return <Card title={t("About you")}>{msg && <p className="text-sm text-warn">{msg.text}</p>}</Card>;

  const set = <K extends keyof UserProfile>(key: K, value: UserProfile[K]) => setDraft({ ...draft, [key]: value });
  const toggleArea = (a: string) => set("areas", draft.areas.includes(a) ? draft.areas.filter((x) => x !== a) : [...draft.areas, a]);
  const sections = draft.custom_sections ?? [];
  const setSection = (i: number, value: CustomSection) => set("custom_sections", sections.map((s, j) => (j === i ? value : s)));

  const save = async () => {
    setBusy(true);
    setSaving(true);
    setMsg(null);
    try {
      const saved = await saveProfile({
        first_name: draft.first_name,
        last_name: draft.last_name,
        institution: draft.institution,
        position: draft.position,
        scholar: draft.scholar,
        website: draft.website,
        orcid: draft.orcid,
        areas: draft.areas,
        goals: draft.goals,
        languages: draft.languages,
        interests: draft.interests,
        projects: draft.projects,
        skills: draft.skills,
        background: draft.background,
        publications: draft.publications,
        custom_sections: sections,
      });
      setDraft((d) => (d ? { ...d, ...saved, publications: saved.publications ?? [], custom_sections: saved.custom_sections ?? [] } : d));
      setMsg({ ok: true, text: t("Saved. The agent uses these facts in every task.") });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
      setSaving(false);
    }
  };

  /** Fill the fields a source has; the rest of the form stays as it is. Nothing is saved here. Returns which fields were found and which not. */
  const fillFrom = (p: ResumeProposal): { found: string[]; missing: string[] } => {
    const found: string[] = [];
    const missing: string[] = [];
    const note = (label: string, ok: boolean) => (ok ? found : missing).push(t(label));
    note("First name", !!p.first_name);
    note("Last name", !!p.last_name);
    note("Position", !!p.position);
    note("Institution", !!p.institution);
    note("Working languages", !!p.languages);
    note("Google Scholar", !!p.scholar);
    note("ORCID", !!p.orcid);
    note("Website", !!p.website);
    note("Research interests", p.interests.length > 0);
    note("Current projects", p.projects.length > 0);
    note("Skills and methods", p.skills.length > 0);
    note("Background", p.background.length > 0);
    note("Publications", (p.publications ?? []).length > 0);
    setDraft({
      ...draft,
      first_name: p.first_name || draft.first_name,
      last_name: p.last_name || draft.last_name,
      position: p.position || draft.position,
      institution: p.institution || draft.institution,
      languages: p.languages || draft.languages,
      scholar: p.scholar || draft.scholar,
      orcid: p.orcid || draft.orcid,
      website: p.website || draft.website,
      interests: p.interests.length ? p.interests : draft.interests,
      projects: p.projects.length ? p.projects : draft.projects,
      skills: p.skills.length ? p.skills : draft.skills,
      background: p.background.length ? p.background : draft.background,
      publications: mergeLists(draft.publications, p.publications ?? []),
    });
    return { found, missing };
  };

  /** What was filled and what was not, then the reminder that nothing is saved until Save. */
  const readMsg = (p: ResumeProposal, first: string, s: { found: string[]; missing: string[] }) =>
    [
      first,
      s.found.length ? t("Filled: {fields}.", { fields: s.found.join(", ") }) : t("No fields were found in the text."),
      s.missing.length ? t("Not found in the text: {fields}.", { fields: s.missing.join(", ") }) : "",
      t("Check the fields below, change what is wrong, then press Save. Nothing was saved yet."),
      p.name ? `${t("The name found")}: ${p.name}.` : "",
    ]
      .filter(Boolean)
      .join(" ");

  /** Runs one source: its proposal fills the form, and optionally auto-saves straight into prefs.json. */
  const fromSource = async (fetch: () => Promise<ResumeProposal>, first: string) => {
    setBusy(true);
    setMsg(null);
    try {
      const p = await fetch();
      const s = fillFrom(p);
      if (p.auto_saved && p.profile) {
        setDraft((d) => (d ? { ...d, ...p.profile, publications: p.profile?.publications ?? [], custom_sections: p.profile?.custom_sections ?? [] } : d));
        setMsg({ ok: true, text: `${first} ${s.found.length ? t("Filled: {fields}.", { fields: s.found.join(", ") }) : ""} ${t("Saved. The agent uses these facts in every task.")}`.trim() });
      } else {
        setMsg({ ok: true, text: readMsg(p, first, s) });
      }
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  const readCv = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const p = await readResume(cv, autoSave);
      const s = fillFrom(p);
      if (p.auto_saved && p.profile) {
        setDraft((d) => (d ? { ...d, ...p.profile, publications: p.profile?.publications ?? [], custom_sections: p.profile?.custom_sections ?? [] } : d));
        setMsg({ ok: true, text: `${t("Read.")} ${s.found.length ? t("Filled: {fields}.", { fields: s.found.join(", ") }) : ""} ${t("Saved. The agent uses these facts in every task.")}`.trim() });
      } else {
        setMsg({ ok: true, text: readMsg(p, t("Read."), s) });
      }
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  /** A CV file: read on the server, its text shown in the box below, and the same fields filled. The file itself is not kept unless ticked.
   *  The page shows the file name and the seconds so far, can be cancelled, and gives up after CV_WAIT_MS. */
  const readFile = async (f: File) => {
    const ac = new AbortController();
    cvAbort.current = ac;
    const limit = setTimeout(() => ac.abort(), CV_WAIT_MS);
    setBusy(true);
    setMsg(null);
    setNow(Date.now());
    setReading({ file: f.name, since: Date.now() });
    try {
      const r = await readResumeFile(f, ac.signal, keepCv, autoSave);
      setCv(r.text);
      const s = fillFrom(r);
      if (r.saved) setKept(r.saved);
      if (r.auto_saved && r.profile) {
        setDraft((d) => (d ? { ...d, ...r.profile, publications: r.profile?.publications ?? [], custom_sections: r.profile?.custom_sections ?? [] } : d));
        setMsg({ ok: true, text: `${t("Read {file} ({n} characters).", { file: r.file, n: r.chars })} ${s.found.length ? t("Filled: {fields}.", { fields: s.found.join(", ") }) : ""} ${t("Saved. The agent uses these facts in every task.")}`.trim() });
      } else {
        setMsg({ ok: true, text: readMsg(r, t("Read {file} ({n} characters).", { file: r.file, n: r.chars }), s) });
      }
    } catch (e) {
      const stopped = ac.signal.aborted;
      setMsg({
        ok: false,
        text: stopped ? t("Stopped before the file was read. Nothing was saved.") : e instanceof Error ? e.message : String(e),
      });
    } finally {
      clearTimeout(limit);
      cvAbort.current = null;
      setReading(null);
      setBusy(false);
    }
  };

  /** Fill the fields again from the CV kept for the agent: after a reload the form is empty, but the kept file is not. */
  const readKept = () => fromSource(() => readKeptCv(), t("Read the kept CV."));

  const learnAgain = async () => {
    setBusy(true);
    try {
      const r = await learnNow();
      setFocus(r.focus);
      await load();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  const forget = async (topic: string) => {
    try {
      const p = await forgetLearned(topic);
      setDraft({ ...draft, learned: p.learned, dismissed: p.dismissed });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };

  const addArea = () => {
    const a = newArea.trim();
    if (!a) return;
    if (!draft.areas.some((x) => x.toLowerCase() === a.toLowerCase())) set("areas", [...draft.areas, a.slice(0, 40)]);
    setNewArea("");
  };

  const addModule = () => {
    const title = newModule.trim();
    if (!title) return;
    set("custom_sections", [...sections, { title: title.slice(0, 40), items: [""] }]);
    setNewModule("");
  };

  const text = (label: string, key: "first_name" | "last_name" | "institution" | "position" | "scholar" | "website" | "orcid" | "languages", placeholder = "") => (
    <label className="block space-y-1">
      <span className="text-xs text-soft">{t(label)}</span>
      <input className={inputCls} value={draft[key]} placeholder={placeholder} onChange={(e) => set(key, e.target.value)} />
    </label>
  );
  const list = (label: string, key: "interests" | "projects" | "skills" | "background", placeholder: string) => (
    <div className="space-y-2">
      <div className="text-xs text-soft">{t(label)}</div>
      <RowList items={draft[key]} label={t(label)} placeholder={placeholder} addLabel={t("Add")} onChange={(v) => set(key, v)} />
    </div>
  );

  // the areas on the list, then any the user added; a chip for each, selected or not
  const customAreas = draft.areas.filter((a) => !areas.includes(a));

  return (
    <Card
      title={t("About you")}
      hint={t("What the app is told about you, in your own words. You can change or remove any of it. Nothing from a CV, a web page, an ORCID record or a search is saved until you press Save.")}
    >
      {msg && <p className={`text-sm ${msg.ok ? "text-accent" : "text-warn"}`}>{msg.text}</p>}

      <Tabs
        label={t("About you")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "basics", label: t("Basics") },
          { id: "recognise", label: t("Recognise information") },
          { id: "learned", label: t("Learned") },
        ]}
      />

      {tab === "basics" && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            {text("First name", "first_name")}
            {text("Last name", "last_name")}
            {text("Institution", "institution")}
            {text("Position", "position", t("e.g. postdoctoral fellow"))}
            {text("Google Scholar", "scholar")}
            {text("Website", "website")}
            {text("ORCID", "orcid")}
            {text("Working languages", "languages", t("e.g. Chinese, English"))}
          </div>

          <div className="space-y-2">
            <div className="text-xs text-soft">{t("Research areas")}</div>
            <div className="flex flex-wrap gap-2">
              {areas.map((a) => (
                <button
                  key={a}
                  type="button"
                  onClick={() => toggleArea(a)}
                  className={`rounded-full border px-2.5 py-0.5 text-xs ${draft.areas.includes(a) ? "border-accent bg-accent-soft text-accent" : "border-line text-soft"}`}
                >
                  {t(a)}
                </button>
              ))}
              {customAreas.map((a) => (
                <span key={a} className="inline-flex items-center gap-1 rounded-full border border-accent bg-accent-soft px-2.5 py-0.5 text-xs text-accent">
                  {a}
                  <button type="button" onClick={() => toggleArea(a)} aria-label={t("Remove {name}", { name: a })} className="text-accent/70 hover:text-warn">
                    ✕
                  </button>
                </span>
              ))}
            </div>
            <div className="flex gap-2">
              <input
                className={`${inputCls} max-w-xs`}
                value={newArea}
                placeholder={t("Another research area")}
                aria-label={t("Another research area")}
                onChange={(e) => setNewArea(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    addArea();
                  }
                }}
              />
              <button type="button" onClick={addArea} disabled={!newArea.trim()} className={btnSmall}>
                ＋ {t("Add")}
              </button>
            </div>
          </div>

          <label className="block space-y-1">
            <span className="text-xs text-soft">{t("Goals")}</span>
            <GrowText label={t("Goals")} value={draft.goals} minRows={2} onChange={(v) => set("goals", v)} />
          </label>

          <div className="grid gap-4 sm:grid-cols-2">
            {list("Research interests", "interests", t("CAR-T therapy"))}
            {list("Current projects", "projects", t("Ovarian cancer atlas"))}
            {list("Skills and methods", "skills", t("flow cytometry"))}
            {list("Background", "background", t("PhD in immunology, 2019"))}
          </div>

          <div className="space-y-2">
            <div className="text-xs text-soft">{t("Publications")}</div>
            <p className="text-xs text-soft">{t("Each entry: title, journal and year. The box grows with a long entry.")}</p>
            <RowList
              items={draft.publications}
              label={t("Publication")}
              placeholder={t("Title. Journal, 2024.")}
              addLabel={t("Add a publication")}
              multiline
              onChange={(v) => set("publications", v)}
            />
          </div>

          <div className="space-y-3 border-t border-line pt-4">
            <div className="text-sm font-medium">{t("Your modules")}</div>
            <p className="text-xs text-soft">
              {t("Add a module for anything the sections above do not cover, such as awards, teaching or grants. Each module has its own title and entries.")}
            </p>
            {sections.map((s, i) => (
              <div key={i} className={panelStack}>
                <div className="flex items-center gap-2">
                  <input
                    className={`${inputCls} max-w-xs`}
                    value={s.title}
                    aria-label={t("Module title")}
                    onChange={(e) => setSection(i, { ...s, title: e.target.value })}
                  />
                  <button type="button" onClick={() => set("custom_sections", sections.filter((_, j) => j !== i))} className="text-xs text-soft hover:text-warn">
                    {t("Delete module")}
                  </button>
                </div>
                <RowList
                  items={s.items}
                  label={s.title || t("Module entry")}
                  placeholder={t("Write an entry")}
                  addLabel={t("Add an entry")}
                  multiline
                  onChange={(items) => setSection(i, { ...s, items })}
                />
              </div>
            ))}
            <div className="flex gap-2">
              <input
                className={`${inputCls} max-w-xs`}
                value={newModule}
                placeholder={t("Module title, e.g. Awards")}
                aria-label={t("Module title")}
                onChange={(e) => setNewModule(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    addModule();
                  }
                }}
              />
              <button type="button" onClick={addModule} disabled={!newModule.trim()} className={btnSmall}>
                ＋ {t("Add a module")}
              </button>
            </div>
          </div>
        </>
      )}

      {tab === "recognise" && (
        <>
          <div className={panelStack}>
            <div className="text-sm font-medium">{t("Recognise from a CV")}</div>
            <div className="flex flex-wrap items-center gap-3">
              <label className={`cursor-pointer rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent ${busy ? "pointer-events-none opacity-50" : ""}`}>
                {t("Choose a file")}
                <input
                  type="file"
                  accept=".pdf,.docx,.pptx,.txt,.md"
                  className="sr-only"
                  disabled={busy}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    e.target.value = "";
                    if (f) readFile(f);
                  }}
                />
              </label>
              <label className="flex items-center gap-2 text-xs text-soft">
                <input type="checkbox" checked={keepCv} onChange={(e) => setKeepCv(e.target.checked)} className="accent-[var(--accent)]" />
                {t("Keep this CV for the agent")}
              </label>
              <label className="flex items-center gap-2 text-xs text-soft">
                <input type="checkbox" checked={autoSave} onChange={(e) => setAutoSave(e.target.checked)} className="accent-[var(--accent)]" />
                {t("Auto-save after recognition or search")}
              </label>
              <span className="text-xs text-soft">
                {t("PDF, Word, PowerPoint or text, up to 10 MB. The app reads the file here; it keeps the file and its text only when “Keep this CV” is ticked; its text goes once to the model you chose in Settings → Models.")}
              </span>
            </div>
            {kept && (
              <div className="flex flex-wrap items-center gap-3 rounded-md bg-paper-2 px-3 py-2 text-sm">
                <span className="min-w-0 break-all">
                  {t("Kept for the agent")}: <span className="font-medium">{kept.name}</span>
                  <span className="text-soft"> · {t("{n} characters", { n: kept.chars })} · {new Date(kept.saved_at * 1000).toLocaleDateString()}</span>
                </span>
                <a href={keptCvFileUrl()} className="text-xs text-accent underline underline-offset-2">
                  {t("Download")}
                </a>
                <button type="button" onClick={readKept} disabled={busy} className="text-xs text-accent underline underline-offset-2 disabled:opacity-50">
                  {t("Fill from it again")}
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await removeKeptCv().catch(() => {});
                    setKept(null);
                  }}
                  className="text-xs text-soft underline underline-offset-2 hover:text-warn"
                >
                  {t("Remove")}
                </button>
              </div>
            )}
            {reading && (
              <div role="status" aria-live="polite" className="flex flex-wrap items-center gap-3 text-sm text-soft">
                <span>{t("Reading {file}… {s} s", { file: reading.file, s: Math.max(0, Math.round((now - reading.since) / 1000)) })}</span>
                <button type="button" onClick={() => cvAbort.current?.abort()} className="text-xs underline hover:text-warn">
                  {t("Cancel")}
                </button>
              </div>
            )}
            <textarea
              className={`${inputCls} min-h-[6rem]`}
              value={cv}
              onChange={(e) => setCv(e.target.value)}
              placeholder={t("Or paste the text of your CV here. It is sent to the model you chose in Settings → Models, once, when you press the button.")}
            />
            <button type="button" onClick={readCv} disabled={busy || cv.trim().length < 40} className={btnSecondaryHover}>
              {t("Read it and fill the fields")}
            </button>
          </div>

          <div className={panelStack}>
            <div className="text-sm font-medium">{t("Update from an ORCID record")}</div>
            <p className="text-xs text-soft">{t("Reads the public record of your ORCID iD: name, current job, web address and publications. Only the iD is sent.")}</p>
            <div className="flex flex-wrap gap-2">
              <input className={`${inputCls} max-w-xs flex-1`} value={orcid} placeholder="0000-0002-1825-0097" aria-label={t("ORCID")} onChange={(e) => setOrcid(e.target.value)} />
              <button
                type="button"
                disabled={busy || !orcid.trim()}
                onClick={() => fromSource(() => importOrcid(orcid, autoSave), t("Read the ORCID record."))}
                className={btnSecondaryHover}
              >
                {t("Read the ORCID record")}
              </button>
            </div>
          </div>

          <div className={panelStack}>
            <div className="text-sm font-medium">{t("Update from a web page")}</div>
            <p className="text-xs text-soft">{t("A personal or lab page. The text of the page goes once to the model you chose in Settings → Models.")}</p>
            <div className="flex flex-wrap gap-2">
              <input className={`${inputCls} max-w-md flex-1`} value={site} placeholder="https://" aria-label={t("Website")} onChange={(e) => setSite(e.target.value)} />
              <button
                type="button"
                disabled={busy || !site.trim()}
                onClick={() => fromSource(() => importWebsite(site, autoSave), t("Read the web page."))}
                className={btnSecondaryHover}
              >
                {t("Read the web page")}
              </button>
            </div>
          </div>

          <div className={panelStack}>
            <div className="text-sm font-medium">{t("Search the web by name")}</div>
            <p className="text-xs text-soft">
              {t("Looks for the name and institution on the web and reads the results with the model you chose. The results may be another person with the same name: check them before you press Save.")}
            </p>
            <div className="flex flex-wrap gap-2">
              <input
                className={`${inputCls} max-w-[12rem]`}
                value={search.name}
                placeholder={t("Name")}
                aria-label={t("Name")}
                onChange={(e) => setSearch({ ...search, name: e.target.value })}
              />
              <input
                className={`${inputCls} max-w-xs flex-1`}
                value={search.institution}
                placeholder={t("Institution")}
                aria-label={t("Institution")}
                onChange={(e) => setSearch({ ...search, institution: e.target.value })}
              />
              <button
                type="button"
                disabled={busy || search.name.trim().length < 2}
                onClick={() => fromSource(() => importNameSearch(search.name.trim(), search.institution.trim(), autoSave), t("Searched the web."))}
                className={btnSecondaryHover}
              >
                {t("Search")}
              </button>
            </div>
          </div>
        </>
      )}

      {tab === "learned" && (
        <div className={panelStack}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm font-medium">{t("What the app has learned")}</div>
            <button type="button" onClick={learnAgain} disabled={busy} className="text-xs text-soft hover:text-ink disabled:opacity-50">
              {t("Learn again now")}
            </button>
          </div>
          <p className="text-xs text-soft">
            {t("From your task questions, your library's titles and your watches, on this computer only. Remove any topic that is wrong; it will not come back.")}
          </p>
          {draft.learned.length === 0 && <p className="text-xs text-soft">{t("Nothing learned yet. Ask a few questions or save some papers first.")}</p>}
          <div className="flex flex-wrap gap-2">
            {draft.learned.map((l) => (
              <span key={l.topic} className="inline-flex items-center gap-1 rounded-full border border-line px-2.5 py-0.5 text-xs">
                {l.topic}
                <span className="text-soft">×{l.count}</span>
                <button type="button" className="text-soft hover:text-warn" onClick={() => forget(l.topic)} aria-label={t("Forget {topic}", { topic: l.topic })}>
                  ×
                </button>
              </span>
            ))}
          </div>
          {focus.length > 0 && (
            <p className="text-xs text-soft">
              {t("Preparing for")}: {focus.map((f) => f.topic).join(", ")}
            </p>
          )}
        </div>
      )}

      <div className="flex justify-end">
        <button type="button" onClick={save} disabled={busy} className="rounded-md bg-accent px-4 py-1.5 text-sm text-white disabled:opacity-50 dark:text-black">
          {saving ? t("Saving…") : t("Save")}
        </button>
      </div>
    </Card>
  );
}
