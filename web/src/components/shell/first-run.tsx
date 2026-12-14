"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { getHealth } from "@/lib/api";
import { FINISHED_KEY, SKIPPED_KEY } from "@/lib/first-run";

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

/** On the very first visit, open the 60-second Quick Start Wizard ONLY when no AI model is ready yet.
 *  Never interrupts newcomers for optional warnings (R, PDF, Scanpy, etc.). */
export function FirstRun() {
  const path = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (path !== "/") return;
    let alive = true;
    if (flag(FINISHED_KEY) || flag(SKIPPED_KEY)) return;
    getHealth()
      .then((h) => {
        if (!alive) return;
        if (h.setup && !h.agent_ready) router.replace("/setup");
        else if (h.agent_ready) setFlag(FINISHED_KEY);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [path, router]);

  return null;
}

export const rememberSetup = {
  finished: () => setFlag(FINISHED_KEY),
  skipped: () => setFlag(SKIPPED_KEY),
};
