"use client";

import { useEffect, useState } from "react";
import { Card, Segmented } from "@/components/settings/ui";
import { TASK_MODES, type TaskMode } from "@/lib/workspace";
import { useI18n } from "@/lib/i18n";

/** The task mode a new session starts in. The question box shows and changes the same choice, for one session. Kept in this browser. */
export function DefaultModeCard() {
  const { t } = useI18n();
  const [mode, setMode] = useState<TaskMode>("plan");

  useEffect(() => {
    try {
      const saved = localStorage.getItem("taskMode");
      if (saved === "plan" || saved === "auto") setMode(saved);
    } catch {}
  }, []);

  const choose = (m: TaskMode) => {
    setMode(m);
    try {
      localStorage.setItem("taskMode", m);
    } catch {}
  };

  const current = TASK_MODES.find((m) => m.id === mode);
  return (
    <Card
      title={t("Default task mode")}
      hint={t("New sessions start in this mode. The box above a question can still change it for that session. Kept in this browser.")}
    >
      <Segmented label={t("Default task mode")} value={mode} onChange={choose} options={TASK_MODES.map((m) => ({ id: m.id, label: t(m.label) }))} />
      {current && <p className="text-sm text-ink-2">{t(current.hint)}</p>}
    </Card>
  );
}
