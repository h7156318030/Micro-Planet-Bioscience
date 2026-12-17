"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/ui/icon";
import { useI18n } from "@/lib/i18n";

/**
 * The home's top bar, laid out as in AIPOCH Open-Science: the name on the left; icon buttons for the library and the
 * resource centre, and "New project" on the right (search, messages and settings are in the menu bar above). Only the home shows it: inside a project the left
 * column carries the navigation.
 */
export function HomeHeader({ onCreateProject }: { onCreateProject: (name: string) => Promise<string | null> }) {
  const { t } = useI18n();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cancel = () => {
    setAdding(false);
    setError(null);
  };

  const submit = async () => {
    const trimmed = name.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    const failure = await onCreateProject(trimmed);
    setBusy(false);
    if (failure) {
      setError(failure);
      return;
    }
    setName("");
    setError(null);
    setAdding(false);
  };

  const iconButton =
    "inline-flex size-9 items-center justify-center rounded-lg text-soft transition-colors hover:bg-card hover:text-ink";

  return (
    <header className="mx-auto w-full max-w-[1080px] px-5 pt-5 pb-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="font-serif text-[26px] font-medium leading-none tracking-[-0.02em]">Micro-Planet Bioscience</span>
        <nav aria-label={t("Home")} className="flex flex-wrap items-center gap-1">
          <Link href="/knowledge" className={iconButton} title={t("Library")} aria-label={t("Library")}>
            <Icon name="papers" size={16} />
          </Link>
          <Link href="/mounts" className={iconButton} title={t("Resource center")} aria-label={t("Resource center")}>
            <Icon name="resources" size={16} />
          </Link>
          {adding ? (
            <form
              className="ml-2 flex items-center gap-1.5"
              onSubmit={(event) => {
                event.preventDefault();
                void submit();
              }}
            >
              <input
                autoFocus
                value={name}
                onChange={(event) => setName(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Escape") {
                    event.preventDefault();
                    cancel();
                  }
                }}
                placeholder={t("Project name")}
                aria-label={t("Project name")}
                className="h-9 w-44 rounded-lg border border-line bg-card px-3 text-sm outline-none focus:border-accent"
              />
              <button
                type="submit"
                disabled={busy || !name.trim()}
                className="h-9 rounded-lg bg-ink px-3 text-sm text-paper hover:opacity-90 disabled:opacity-50"
              >
                {t("Create")}
              </button>
              <button
                type="button"
                onClick={cancel}
                className="h-9 rounded-lg px-2 text-sm text-soft hover:text-ink"
              >
                {t("Cancel")}
              </button>
            </form>
          ) : (
            <button
              type="button"
              onClick={() => setAdding(true)}
              className="ml-2 inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-card px-3 text-sm hover:border-accent"
            >
              <Icon name="plus" size={14} />
              {t("New project")}
            </button>
          )}
        </nav>
      </div>
      {error ? (
        <p role="alert" className="mt-2 text-right text-xs text-warn">
          {error}
        </p>
      ) : null}
    </header>
  );
}
