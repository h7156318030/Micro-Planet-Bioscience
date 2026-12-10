"use client";

import { useEffect, useRef } from "react";
import { getPrefs, type ConversationSummary } from "@/lib/api";
import { finishedSince, snapshot } from "@/lib/task-notify";
import { useI18n } from "@/lib/i18n";

/**
 * Shows a desktop notice when a task you started finishes or fails, if Settings → Notifications allows it and the app is in the
 * background or the task is not the one open. It only fires after the browser has been given permission (the test button in
 * Settings asks for it). Renders nothing.
 */
export function TaskNotifier({ convs, activeId }: { convs: ConversationSummary[]; activeId: string | null }) {
  const { t } = useI18n();
  const previous = useRef<Map<string, string> | null>(null);
  const wanted = useRef({ done: true, failed: true });

  useEffect(() => {
    let alive = true;
    getPrefs()
      .then((v) => {
        if (alive && v.prefs.notify) wanted.current = v.prefs.notify;
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const list = convs.map((c) => ({ id: c.id, title: c.title, status: c.status }));
    const before = previous.current;
    previous.current = snapshot(list);
    if (!before || typeof window === "undefined" || !("Notification" in window) || Notification.permission !== "granted") return;
    const away = document.visibilityState !== "visible";
    for (const n of finishedSince(before, list)) {
      if (!wanted.current[n.kind]) continue;
      if (!away && n.id === activeId) continue;
      new Notification(n.kind === "done" ? t("Task finished") : t("Task failed"), { body: n.title });
    }
  }, [convs, activeId, t]);

  return null;
}
