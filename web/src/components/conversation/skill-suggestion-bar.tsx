"use client";

import { useEffect, useState } from "react";
import { getTaskSkillSuggestion, type SkillSuggestion } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Non-intrusive post-task banner suggesting skill capture when error recovery, steering, or a multi-step workflow occurred. */
export function SkillSuggestionBar({
  taskId,
  onOpenDraft,
}: {
  taskId: string;
  onOpenDraft: () => void;
}) {
  const { t } = useI18n();
  const [info, setInfo] = useState<SkillSuggestion | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    let alive = true;
    getTaskSkillSuggestion(taskId)
      .then((res) => {
        if (alive) setInfo(res);
      })
      .catch(() => {
        /* ignore if task not yet finalized */
      });
    return () => {
      alive = false;
    };
  }, [taskId]);

  if (dismissed || !info || !info.should_suggest) return null;

  const reasonText = info.reasons.includes("error_recovery")
    ? t("This task recovered from execution errors and found a working fix.")
    : info.reasons.includes("user_steered")
      ? t("This task incorporated your mid-run steering rules.")
      : t("This multi-step workflow can be captured as a reusable skill.");

  return (
    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-paper-2 px-3 py-2 text-xs">
      <span className="text-soft">
        ✦ {reasonText}{" "}
        {info.action === "revise" && info.target_skill_title
          ? t("Update “{name}”?", { name: info.target_skill_title })
          : t("Save as a reusable skill?")}
      </span>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={onOpenDraft}
          className="rounded-md bg-accent px-2.5 py-1 text-xs text-white dark:text-black"
        >
          {info.action === "revise" ? t("Review skill diff") : t("Draft skill")}
        </button>
        <button
          type="button"
          onClick={() => setDismissed(true)}
          className="rounded-md px-2 py-1 text-soft hover:text-ink"
        >
          {t("Dismiss")}
        </button>
      </div>
    </div>
  );
}
