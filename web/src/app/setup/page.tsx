"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getDoctor } from "@/lib/api";
import { buildSetupSteps, setupSummary, type SetupStep } from "@/lib/setup-steps";
import { useI18n } from "@/lib/i18n";
import { rememberSetup } from "@/components/shell/first-run";

import { cardBox } from "@/components/settings/ui";
const PILL: Record<SetupStep["state"], string> = {
  done: "bg-emerald-50 text-emerald-700",
  todo: "bg-red-50 text-red-700",
  optional: "bg-paper-2 text-ink-2",
};
const PILL_LABEL: Record<SetupStep["state"], string> = { done: "Done", todo: "To do", optional: "Optional" };

/** First-time setup (U1-1): each requirement in order, with its reason, the fix, and a link to the settings that change it. */
export default function SetupPage() {
  const { t } = useI18n();
  const [steps, setSteps] = useState<SetupStep[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    setBusy(true);
    setError(null);
    getDoctor()
      .then((r) => setSteps(buildSetupSteps(r.checks)))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };

  useEffect(() => {
    load();
  }, []);

  const sum = steps ? setupSummary(steps) : null;

  // Once every required step is done, the setup will not open by itself again (first-run.ts).
  useEffect(() => {
    if (sum?.ready) rememberSetup.finished();
  }, [sum?.ready]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-2xl px-6 py-8">
        <h1 className="font-serif text-3xl font-semibold">{t("Set up Micro-Planet Bioscience")}</h1>
        <p className="mt-1 text-sm text-soft">{t("Each step checks one thing this computer needs. Open a step to fix it; the checks run again each time you come back.")}</p>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <button type="button" onClick={load} disabled={busy} className="rounded-md border border-line px-3 py-1.5 text-sm hover:bg-paper-2 disabled:opacity-50">
            {busy ? t("Checking…") : t("Check again")}
          </button>
          {sum && (
            <span className="text-sm">
              {sum.ready
                ? t("Everything needed is ready.")
                : t("{n} required step(s) still to do.", { n: sum.required })}
            </span>
          )}
          {sum?.ready && (
            <Link href="/" className="rounded-md bg-accent px-3 py-1.5 text-sm text-white">
              {t("Start a task")}
            </Link>
          )}
          {sum && !sum.ready && (
            <Link href="/" onClick={rememberSetup.skipped} className="text-sm text-soft underline underline-offset-2">
              {t("Skip for now")}
            </Link>
          )}
        </div>

        {error && <div className="mt-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}

        {steps && (
          <ol className="mt-6 space-y-3">
            {steps.map((s, i) => (
              <li key={s.id} className={`${cardBox}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-soft">{i + 1}.</span>
                  <span className="font-medium">{t(s.label)}</span>
                  <span className={`rounded-full px-2 py-0.5 text-xs ${PILL[s.state]}`}>{t(PILL_LABEL[s.state])}</span>
                  <Link href={s.href} className="ml-auto rounded-md border border-line px-2.5 py-1 text-xs hover:bg-paper-2">
                    {t("Open")}
                  </Link>
                </div>
                <p className="mt-2 text-sm text-ink-2 break-words">{s.detail}</p>
                {s.state !== "done" && s.fix && <p className="mt-1 text-sm break-words">{t("Fix")}: {s.fix}</p>}
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}
