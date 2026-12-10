"use client";

import type { Prefs } from "@/lib/api";
import { BackgroundPicker, usePrefs } from "@/components/settings/prefs-sections";
import { Card, Field, SaveBadge, Segmented } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Appearance (AIPOCH's own page): light, dark or the system's choice, the colour, the interface style, the background and the
 *  language. These were part of Personalisation; the changes apply at once and are saved with the other preferences. */
export function AppearanceSection() {
  const { t, lang, setLang } = useI18n();
  const { data, loadError, status, setPrefs } = usePrefs();
  if (!data) {
    return <p className={`text-sm ${loadError ? "text-warn" : "text-soft"}`}>{loadError ? t("Failed to read: {error}", { error: loadError }) : t("Loading…")}</p>;
  }
  const f = data.prefs;
  return (
    <div className="space-y-4">
      <Card hint={t("Each option changes how the pages look. The layout and the agent stay the same.")}>
        <Field label={t("Theme")} hint={t("Light, dark, or follow the system.")}>
          <Segmented
            label={t("Theme")}
            value={f.appearance}
            onChange={(v) => setPrefs({ appearance: v })}
            options={[
              { id: "auto", label: t("Follow system") },
              { id: "light", label: t("Light") },
              { id: "dark", label: t("Dark") },
            ]}
          />
        </Field>
        <Field label={t("Colour")} hint={t("The accent and the paper tones of the page. The layout stays the same.")}>
          <Segmented
            label={t("Colour")}
            value={f.palette ?? "default"}
            onChange={(v) => setPrefs({ palette: v as Prefs["palette"] })}
            options={[
              { id: "default", label: t("Default") },
              { id: "white", label: t("White") },
              { id: "sage", label: t("Sage") },
              { id: "sea", label: t("Sea") },
              { id: "rose", label: t("Rose") },
              { id: "sand", label: t("Sand") },
              { id: "slate", label: t("Slate") },
              { id: "teal", label: t("Teal") },
              { id: "plum", label: t("Plum") },
              { id: "indigo", label: t("Indigo") },
            ]}
          />
        </Field>
        <Field label={t("Interface style")} hint={t("Choose the look of borders and dividers.")}>
          <Segmented
            label={t("Interface style")}
            value={f.style}
            onChange={(v) => setPrefs({ style: v })}
            options={[
              { id: "classic", label: t("Classic"), hint: t("Clear borders, accent colour emphasised") },
              { id: "modern", label: t("Modern"), hint: t("Soft borders, lighter") },
            ]}
          />
        </Field>
        <Field label={t("Language")} hint={t("The language of the buttons and labels. Your tasks keep the language they were written in.")}>
          <Segmented
            label={t("Language")}
            value={lang}
            onChange={(v) => setLang(v === "zh" ? "zh" : "en")}
            options={[
              { id: "en", label: "English" },
              { id: "zh", label: "中文" },
            ]}
          />
        </Field>
        <BackgroundPicker />
        <SaveBadge state={status.state} error={status.error} />
      </Card>
    </div>
  );
}
