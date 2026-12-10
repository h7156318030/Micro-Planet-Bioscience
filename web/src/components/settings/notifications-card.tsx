"use client";

import { useEffect, useState } from "react";
import { usePrefs } from "@/components/settings/prefs-sections";
import { Card, SaveBadge, Toggle, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

type Permission = "unsupported" | NotificationPermission;

function currentPermission(): Permission {
  if (typeof window === "undefined" || !("Notification" in window)) return "unsupported";
  return Notification.permission;
}

/** Settings → Notifications: which finished and failed tasks give a desktop notice, and a test that asks the browser for permission. */
export function NotificationsCard() {
  const { t } = useI18n();
  const { data, loadError, status, setPrefs } = usePrefs();
  const [permission, setPermission] = useState<Permission>("default");
  const [note, setNote] = useState<string | null>(null);

  // Read after mount, so the server and the browser render the same first page.
  useEffect(() => {
    const timer = setTimeout(() => setPermission(currentPermission()), 0);
    return () => clearTimeout(timer);
  }, []);

  const sendTest = async () => {
    setNote(null);
    if (currentPermission() === "unsupported") return;
    const answer = Notification.permission === "default" ? await Notification.requestPermission() : Notification.permission;
    setPermission(answer);
    if (answer === "granted") {
      new Notification(t("Micro-Planet Bioscience"), { body: t("Test notification. Task alerts look like this.") });
      setNote(t("Sent a test notification."));
    } else {
      setNote(t("Notifications are blocked for this site. Allow them in the browser's site settings, then try again."));
    }
  };

  if (!data) return <p className="text-sm text-soft">{loadError ?? t("Loading…")}</p>;
  const notify = data.prefs.notify ?? { done: true, failed: true };
  const change = (patch: Partial<typeof notify>) => setPrefs({ notify: { ...notify, ...patch } });

  return (
    <Card
      hint={t("Desktop alerts for the tasks you started. They appear when Micro-Planet Bioscience is in the background or the finished task is not the one open.")}
    >
      <Toggle checked={notify.done} onChange={(v) => change({ done: v })} label={t("Task finished")} hint={t("Show a notice when an answer is ready.")} />
      <Toggle checked={notify.failed} onChange={(v) => change({ failed: v })} label={t("Task failed")} hint={t("Show a notice when a task stops with an error.")} />
      <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
        <button type="button" onClick={sendTest} disabled={permission === "unsupported"} className={btnSecondary}>
          {t("Send a test notification")}
        </button>
        {permission === "unsupported" && <p className="text-sm text-soft">{t("This browser does not support notifications.")}</p>}
        {permission === "denied" && !note && (
          <p className="text-sm text-warn">{t("Notifications are blocked for this site. Allow them in the browser's site settings, then try again.")}</p>
        )}
        {note && (
          <p role="status" className="text-sm text-soft">
            {note}
          </p>
        )}
      </div>
      <SaveBadge {...status} />
    </Card>
  );
}
