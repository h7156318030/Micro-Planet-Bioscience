"use client";

import { SettingsShell } from "@/components/settings/settings-shell";

/** The settings as a page of their own (/settings). Inside the workspace the same sheet opens over the task: see SettingsShell. */
export default function SettingsPage() {
  return <SettingsShell />;
}
