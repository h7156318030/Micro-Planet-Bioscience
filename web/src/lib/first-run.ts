// When the first-run setup opens by itself (U1-1). It opens on the first visit to the home page while a required step is
// still open, and stays closed once the user finishes it or skips it. The flags are kept in this browser.
import { setupSummary, type SetupStep } from "./setup-steps.ts";

export const FINISHED_KEY = "setupFinished";
export const SKIPPED_KEY = "setupSkipped";

export type Flags = { finished: boolean; skipped: boolean };

/** True when the setup should open now: the user has not finished or skipped it, and a required step is still open. */
export function shouldOpenSetup(flags: Flags, steps: SetupStep[]): boolean {
  if (flags.finished || flags.skipped) return false;
  return setupSummary(steps).required > 0;
}

/** True when every required step is done, so the setup can be marked finished. */
export function setupIsFinished(steps: SetupStep[]): boolean {
  return setupSummary(steps).ready;
}
