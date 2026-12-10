"use client";

import { useEffect, useState } from "react";
import { getModels, setModelRoles, type ModelRoles } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, Toggle } from "@/components/settings/ui";

/**
 * The two switches that let the agent act outside the app: the built-in browser, and this computer's screen, mouse and keyboard. Both are
 * off by default. When one is off, its tools are not offered to the agent at all. Every step is shown in the session.
 */
export function DeviceCard() {
  const { t } = useI18n();
  const [roles, setRoles] = useState<ModelRoles | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    getModels()
      .then((m) => setRoles(m.roles))
      .catch((e) => setMsg(e instanceof Error ? e.message : String(e)));
  }, []);

  const save = (patch: Partial<ModelRoles>) =>
    setModelRoles(patch)
      .then((m) => {
        setRoles(m.roles);
        setMsg(t("Saved. Applies from the next task."));
      })
      .catch((e) => setMsg(e instanceof Error ? e.message : String(e)));

  return (
    <Card
      title={t("Browser and computer")}
      hint={t("Let the agent act outside the app. Off by default. While one is on, every step it takes is shown in the session, and you can stop the task at any time.")}
    >
      {roles === null ? (
        <p className="text-sm text-soft">{msg ?? t("Loading…")}</p>
      ) : (
        <div className="space-y-4">
          {msg && <p className="text-sm text-accent">{msg}</p>}
          <Toggle
            checked={roles.browser_control}
            onChange={(v) => save({ browser_control: v })}
            label={t("Let the agent use the built-in browser")}
            hint={t("It works in your own Chromium browser (Edge or Chrome) through its debugging port, so your open tabs and sign-ins are kept. If none is running, it starts Edge with a profile kept in the app. In a chat, each new site asks first. In an automatic task, pages can be opened and read; actions that submit, buy, pay, send or delete are refused there, and asked for each time in a chat.")}
          />
          <Toggle
            checked={roles.computer_control}
            onChange={(v) => save({ computer_control: v })}
            label={t("Let the agent control this computer (screen, mouse, keyboard)")}
            hint={t("It can see the screen and click and type anywhere on it. Move the mouse into a screen corner to stop it at once. Turn this on only for work you are watching.")}
          />
        </div>
      )}
    </Card>
  );
}
