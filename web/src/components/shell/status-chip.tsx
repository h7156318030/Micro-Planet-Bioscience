"use client";

import Link from "next/link";
import { Icon } from "@/components/ui/icon";
import { useI18n } from "@/lib/i18n";

/** The agent's state in the top bar (it was an icon at the bottom of the sidebar): green and "Ready", or red with what is wrong, linking to the setup. */
export function StatusChip({
  ready,
  text,
  health,
  onOpenRuntime,
}: {
  ready: boolean;
  /** The one-line state: "Ready", "Connecting…", the setup problem. */
  text: string;
  health?: { model?: string; commercial_mode?: boolean } | null;
  /** Opens the runtime settings over the workspace; without it the chip links to the settings page. */
  onOpenRuntime?: () => void;
}) {
  const { t } = useI18n();
  const title = [
    text,
    health?.model ? t("Model: {model}", { model: health.model }) : "",
    health ? (health.commercial_mode ? t("Commercial mode") : t("Academic mode (all datasets)")) : "",
  ]
    .filter(Boolean)
    .join("\n");
  const cls = `mr-1 inline-flex h-8 max-w-[14rem] items-center gap-1.5 rounded-lg px-2 text-xs hover:bg-card ${ready ? "text-emerald-600" : "text-red-600"}`;
  const body = (
    <>
      <Icon name={ready ? "ready" : "attention"} size={16} />
      <span className="hidden min-w-0 truncate lg:inline">{text}</span>
    </>
  );
  // Ready: the runtime settings (over the workspace when it can). Not ready: the setup guide.
  if (ready && onOpenRuntime) {
    return (
      <button type="button" onClick={onOpenRuntime} title={title} aria-label={text} className={cls}>
        {body}
      </button>
    );
  }
  return (
    <Link href={ready ? "/settings?section=runtime" : "/setup"} title={title} aria-label={text} className={cls}>
      {body}
    </Link>
  );
}
