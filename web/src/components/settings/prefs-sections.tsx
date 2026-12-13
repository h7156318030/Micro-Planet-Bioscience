"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { getPrefs, putPrefs, type Prefs, type Profile } from "@/lib/api";
import { BACKGROUND_EVENT, BACKGROUND_KEY, applyLook, cachedBackground } from "@/lib/theme";
import { useI18n } from "@/lib/i18n";
import { Card, Field, ListEditor, SaveBadge, Segmented, Toggle, useAutosave, useUrlTab, Tabs } from "@/components/settings/ui";

type State = { profile: Profile; prefs: Prefs; areas: string[] };

/** Loads the saved profile and preferences, and saves them again a moment after any change. */
export function usePrefs() {
  const [data, setData] = useState<State | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getPrefs()
      .then((v) => alive && setData(v))
      .catch((e) => alive && setLoadError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, []);

  const value = useMemo(() => (data ? { profile: data.profile, prefs: data.prefs } : null), [data]);
  const save = useCallback(async (v: { profile: Profile; prefs: Prefs }) => {
    const saved = await putPrefs(v);
    applyLook({ style: saved.prefs.style, appearance: saved.prefs.appearance, palette: saved.prefs.palette });
  }, []);
  const status = useAutosave(value, save);
  const setProfile = (p: Partial<Profile>) => setData((d) => (d ? { ...d, profile: { ...d.profile, ...p } } : d));
  const setPrefs = (p: Partial<Prefs>) => {
    setData((d) => (d ? { ...d, prefs: { ...d.prefs, ...p } } : d));
    // the look changes at once, not after the save
    if (p.style || p.appearance || p.palette)
      applyLook({
        style: p.style ?? data?.prefs.style ?? "classic",
        appearance: p.appearance ?? data?.prefs.appearance ?? "auto",
        palette: p.palette ?? data?.prefs.palette ?? "default",
      });
  };
  return { data, loadError, status, setProfile, setPrefs };
}

function Loading({ error }: { error: string | null }) {
  const { t } = useI18n();
  return <p className={`text-sm ${error ? "text-warn" : "text-soft"}`}>{error ? t("Failed to read: {error}", { error }) : t("Loading…")}</p>;
}

export function PersonalizationSection() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["look", "instructions"] as const, "look");
  const { data, loadError, setPrefs } = usePrefs();
  if (!data) return <Loading error={loadError} />;
  const f = data.prefs;
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Personalisation")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "look", label: t("Look and output") },
          { id: "instructions", label: t("Instructions") },
        ]}
      />

      {tab !== "instructions" && (
      <Card hint={t("Each option really changes how the agent works or how pages look.")}>
        {tab === "look" && (<>
        <Field label={t("Preferred language")} hint={t("Which language the agent prefers when it writes code.")}>
          <Segmented
            label={t("Preferred language")}
            value={f.language}
            onChange={(v) => setPrefs({ language: v })}
            options={[
              { id: "python", label: "Python" },
              { id: "r", label: "R" },
              { id: "any", label: t("Any") },
            ]}
          />
        </Field>
        <Field label={t("Image output format")} hint={t("Which format the agent prefers when saving images.")}>
          <Segmented
            label={t("Image output format")}
            value={f.image_format}
            onChange={(v) => setPrefs({ image_format: v })}
            options={[
              { id: "png", label: "PNG" },
              { id: "svg", label: "SVG" },
              { id: "any", label: t("Any") },
            ]}
          />
        </Field>
        {/* Interface style, theme, colour and background moved to the Appearance page (AIPOCH's split). */}
        </>)}
      </Card>
      )}

      {tab === "instructions" && (
      <Card
        title={t("Custom instructions")}
        hint={t("Standing requirements added to every task you start, e.g. “answer in English”, “every citation must include a PMID”.")}
      >
        <ListEditor items={f.instructions} onChange={(v) => setPrefs({ instructions: v })} placeholder={t("Write an instruction and press Enter to add it")} max={20} />
      </Card>
      )}

    </div>
  );
}

/** Permissions → Default mode: how much the agent may do on its own (it was a tab of Personalisation, away from the other permissions). */
export function ActionTierCard() {
  const { t } = useI18n();
  const { data, loadError, status, setPrefs } = usePrefs();
  if (!data) return <Loading error={loadError} />;
  return (
    <Card>
      <Field label={t("Actions the agent takes on its own")} hint={t("Manual: asks first. Auto: works inside the task folder. Full: also uploads, publishing and writes outside it. System Operator: highest OS-level privilege (with full audit log and instant emergency pause).")}>
        <Segmented
          label={t("Actions the agent takes on its own")}
          value={data.prefs.action_tier ?? "auto"}
          onChange={(v) => setPrefs({ action_tier: v as "manual" | "auto" | "full" | "system" })}
          options={[
            { id: "manual", label: t("Manual") },
            { id: "auto", label: t("Auto (recommended)") },
            { id: "full", label: t("Full") },
            { id: "system", label: t("System Operator") },
          ]}
        />
      </Field>
      <SaveBadge state={status.state} error={status.error} />
    </Card>
  );
}

/** Archived: how long tasks stay in the list before they are moved here (it was in Personalisation, away from the archive). */
export function HistoryKeepCard() {
  const { t } = useI18n();
  const { data, loadError, status, setPrefs } = usePrefs();
  if (!data) return <Loading error={loadError} />;
  return (
    <Card>
      <Field label={t("Keep tasks in the list")} hint={t("Older tasks are moved to the archive, not deleted. A running task is never moved.")}>
        <Segmented
          label={t("Keep tasks in the list")}
          value={data.prefs.history_keep ?? "forever"}
          onChange={(v) => setPrefs({ history_keep: v })}
          options={[
            { id: "forever", label: t("Forever") },
            { id: "90", label: t("90 days") },
            { id: "60", label: t("60 days") },
            { id: "30", label: t("30 days") },
          ]}
        />
      </Field>
      <SaveBadge state={status.state} error={status.error} />
    </Card>
  );
}

/** Memory: whether a task may read the files that earlier results in the same project produced. */
export function UseLastResultsCard() {
  const { t } = useI18n();
  const { data, loadError, status, setPrefs } = usePrefs();
  if (!data) return <Loading error={loadError} />;
  return (
    <Card title={t("Earlier results")}>
      <Toggle
        checked={data.prefs.use_last_results}
        onChange={(v) => setPrefs({ use_last_results: v })}
        label={t("Use results from the last session")}
        hint={t("When on, the agent knows which files were produced earlier in the same project and can read them when needed. When off, each task starts from scratch.")}
      />
      <Toggle
        checked={data.prefs.remove_failed_downloads ?? false}
        onChange={(v) => setPrefs({ remove_failed_downloads: v })}
        label={t("Remove failed downloads")}
        hint={t("Files the agent downloads are always kept. The one exception you can switch on: a download that saved only an error message (for example “Not found”) under a PDF's name is deleted when the task ends. Off by default: it is kept and the task notes it.")}
      />
      <SaveBadge {...status} />
    </Card>
  );
}

/** The picture behind the page. It is kept in this browser only (a per-screen choice, not a setting of the work): a small picture, read once. */
const MAX_BACKGROUND_BYTES = 1_500_000;
export function BackgroundPicker() {
  const { t } = useI18n();
  const [has, setHas] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    setHas(!!cachedBackground());
  }, []);
  const choose = (file: File) => {
    setMsg(null);
    if (!file.type.startsWith("image/")) return setMsg(t("Choose a picture file (PNG, JPG or WebP)."));
    if (file.size > MAX_BACKGROUND_BYTES) return setMsg(t("The picture is larger than 1.5 MB. Choose a smaller one."));
    const reader = new FileReader();
    reader.onload = () => {
      try {
        localStorage.setItem(BACKGROUND_KEY, String(reader.result));
        setHas(true);
        window.dispatchEvent(new Event(BACKGROUND_EVENT));
      } catch {
        setMsg(t("The browser could not keep the picture. Choose a smaller one."));
      }
    };
    reader.readAsDataURL(file);
  };
  const remove = () => {
    try {
      localStorage.removeItem(BACKGROUND_KEY);
    } catch {}
    setHas(false);
    window.dispatchEvent(new Event(BACKGROUND_EVENT));
  };
  return (
    <Field label={t("Background picture")} hint={t("A picture behind the page, kept in this browser only. The text is laid over a veil of the paper colour, so it stays easy to read.")}>
      <div className="flex flex-wrap items-center gap-3">
        <label className="cursor-pointer rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent">
          {t("Choose a picture")}
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="sr-only"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) choose(f);
            }}
          />
        </label>
        {has && (
          <button type="button" onClick={remove} className="text-xs text-soft underline underline-offset-2 hover:text-warn">
            {t("Remove the picture")}
          </button>
        )}
        {msg && <span className="text-xs text-warn">{msg}</span>}
      </div>
    </Field>
  );
}

/** Agent: an extra model check of each finished answer (experimental, one more model call). */
export function AutomaticReviewCard() {
  const { t } = useI18n();
  const { data, loadError, status, setPrefs } = usePrefs();
  if (!data) return <Loading error={loadError} />;
  return (
    <Card >
      <Toggle
        checked={data.prefs.auto_review}
        onChange={(v) => setPrefs({ auto_review: v })}
        label={t("Automatic review")}
        badge={t("Experimental")}
        hint={t("After each answer, the model checks it again against a checklist and the result appears under the answer (one extra model call).")}
      />
      <Toggle
        checked={data.prefs.verify_answers ?? true}
        onChange={(v) => setPrefs({ verify_answers: v })}
        label={t("Check citations, statistics and methods")}
        hint={t(
          "After each answer, the app looks up the DOIs and PMIDs it cites, recomputes the p-values it reports from their own numbers, and checks that the statistical methods used are disclosed, including a package that was missing and what replaced it. A problem sends the task back once; one still open is listed under the answer. No model call. The lookups use the internet (doi.org, Crossref, PubMed); an identifier that could not be reached is not counted as wrong. If the environment variable BIOMNI_UI_VERIFY is set, it overrides this switch.",
        )}
      />
      <SaveBadge {...status} />
    </Card>
  );
}
