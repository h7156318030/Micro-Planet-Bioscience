"use client";

import { useI18n } from "@/lib/i18n";

/**
 * The language, as its own control in the top bar: both names are always visible and the current one is filled, so the switch
 * is noticed and one click changes the language (it used to be an unlabeled globe icon in a corner of the sidebar).
 */
export function LanguageSwitch() {
  const { t, lang, setLang } = useI18n();
  const option = (id: "en" | "zh", label: string) => (
    <button
      type="button"
      onClick={() => setLang(id)}
      aria-pressed={lang === id}
      className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs sm:px-2.5 ${lang === id ? "bg-accent font-medium text-white dark:text-black" : "text-soft hover:text-ink"}`}
    >
      {label}
    </button>
  );
  return (
    <div role="group" aria-label={t("Language")} title={t("Language")} className="mr-1 flex items-center gap-0.5 rounded-full border border-accent/50 bg-accent-soft p-0.5">
      {option("zh", "中文")}
      {option("en", "English")}
    </div>
  );
}
