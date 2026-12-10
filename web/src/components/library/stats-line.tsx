"use client";

import { useI18n } from "@/lib/i18n";

export type ItemStats = { calls: number; failed: number; success_rate: number; avg_seconds: number; tasks: number; score: number; last_used: number; rated_avg: number | null; enough: boolean };

/** "12 calls · 100% worked · 0.4 s · score 88": the track record of a resource, or "not used yet". */
export function StatsLine({ stats }: { stats?: ItemStats | null }) {
  const { t } = useI18n();
  if (!stats) return <span>{t("Not used yet")}</span>;
  const secs = stats.avg_seconds >= 10 ? Math.round(stats.avg_seconds) : Math.round(stats.avg_seconds * 10) / 10;
  return (
    <span title={t("Score 0 to 100: how often it worked (60%), what the tasks that used it were rated (25%), how often those tasks finished (15%). Needs about 6 calls to mean much.")}>
      {t("{n} calls", { n: stats.calls })} · {t("{p}% worked", { p: Math.round(stats.success_rate * 100) })} · {secs} s · {t("score {s}", { s: stats.score })}
      {!stats.enough && <span className="text-soft"> ({t("too few calls")})</span>}
    </span>
  );
}
