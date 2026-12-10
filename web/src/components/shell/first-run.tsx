"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { getDoctor } from "@/lib/api";
import { FINISHED_KEY, SKIPPED_KEY, setupIsFinished, shouldOpenSetup } from "@/lib/first-run";
import { buildSetupSteps } from "@/lib/setup-steps";

function flag(key: string): boolean {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function setFlag(key: string): void {
  try {
    localStorage.setItem(key, "1");
  } catch {}
}

/** On the first visit to the home page, open the setup while a required step is still open (U1-1). Runs once per visit. */
export function FirstRun() {
  const path = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (path !== "/") return;
    let alive = true;
    const flags = { finished: flag(FINISHED_KEY), skipped: flag(SKIPPED_KEY) };
    if (flags.finished || flags.skipped) return;
    getDoctor()
      .then((r) => {
        if (!alive) return;
        const steps = buildSetupSteps(r.checks);
        if (shouldOpenSetup(flags, steps)) router.replace("/setup");
        else if (setupIsFinished(steps)) setFlag(FINISHED_KEY);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [path, router]);

  return null;
}

/** Remember the user's choice on the setup page: finished, or skipped for now. */
export const rememberSetup = {
  finished: () => setFlag(FINISHED_KEY),
  skipped: () => setFlag(SKIPPED_KEY),
};
