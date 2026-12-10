"use client";

import { useEffect, useState } from "react";
import { getCapabilityStats, getFileUsage, type CapabilityRow, type FileUsage } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

// One read of the record for every badge on a page (the server also caches it for a minute).
let rowsOnce: Promise<CapabilityRow[]> | null = null;
let filesOnce: Promise<FileUsage> | null = null;

function useRows(): CapabilityRow[] | null {
  const [rows, setRows] = useState<CapabilityRow[] | null>(null);
  useEffect(() => {
    rowsOnce ??= getCapabilityStats(365).then((r) => r.rows);
    let live = true;
    rowsOnce.then((r) => live && setRows(r)).catch(() => {
      rowsOnce = null;
      if (live) setRows([]);
    });
    return () => {
      live = false;
    };
  }, []);
  return rows;
}

export function useFileUsage(): FileUsage | null {
  const [use, setUse] = useState<FileUsage | null>(null);
  useEffect(() => {
    filesOnce ??= getFileUsage();
    let live = true;
    filesOnce.then((r) => live && setUse(r)).catch(() => {
      filesOnce = null;
      if (live) setUse({ files: {}, levels: [] });
    });
    return () => {
      live = false;
    };
  }, []);
  return use;
}

/** How well something the agent can use has worked here: how often it was used, how often it worked, and its 0 to 100 score. Shown on the resource itself (a skill, a
 *  connector, a tool). Nothing is shown until the record has loaded. */
export function UseBadge({ kind, name, prefix, names }: { kind: string | string[]; name?: string; prefix?: string; names?: string[] }) {
  const { t } = useI18n();
  const rows = useRows();
  if (!rows) return null;
  const kinds = Array.isArray(kind) ? kind : [kind];
  const mine = rows.filter(
    (r) => kinds.includes(r.kind) && (name !== undefined ? r.name === name : prefix !== undefined ? r.name.startsWith(prefix) : names ? names.includes(r.name) : false),
  );
  const calls = mine.reduce((n, r) => n + r.calls, 0);
  if (!calls) return <span className="text-xs text-soft">{t("Not used yet")}</span>;
  const failed = mine.reduce((n, r) => n + r.failed, 0);
  const rate = Math.round(((calls - failed) / calls) * 100);
  const score = Math.round(mine.reduce((n, r) => n + r.score * r.calls, 0) / calls);
  const rated = mine.reduce((n, r) => n + r.rated_n, 0);
  const ratedAvg = rated ? mine.reduce((n, r) => n + (r.rated_avg ?? 0) * r.rated_n, 0) / rated : null;
  return (
    <span
      className="inline-flex flex-wrap items-center gap-x-2 text-xs text-soft"
      title={t("Used {calls} times; {rate}% worked; score {score} out of 100 (60% how often it worked, 25% how the tasks that used it were rated, 15% how often those tasks finished).", { calls, rate, score })}
    >
      <span>{t("Used {calls}×", { calls })}</span>
      <span className={rate < 70 ? "text-red-600" : ""}>{t("{rate}% worked", { rate })}</span>
      {ratedAvg !== null && <span>{t("rated {avg}", { avg: ratedAvg.toFixed(1) })}</span>}
      <span className="font-medium text-ink-2">{t("score {score}", { score })}</span>
    </span>
  );
}

/** How much a paper, a library file or a Notion page is used: read by the agent in a task, opened by the user. The more it is used, the more it matters: it ranks
 *  higher when the agent searches, and the badge says how much. `id` is the knowledge base's item id (paper:…, file:<library>:<path>, page:…). */
export function FileUseBadge({ id }: { id: string }) {
  const { t } = useI18n();
  const use = useFileUsage();
  const u = use?.files[id];
  if (!u) return null;
  const level = u.level;
  const label = level >= 4 ? t("Key document") : level >= 2 ? t("Often used") : t("Used");
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-px text-[11px] ${level >= 4 ? "border-accent text-accent" : "border-line text-soft"}`}
      title={t("Read by the agent {agent} times in {tasks} tasks; opened by you {user} times. Files that are used more rank higher when the agent searches.", { agent: u.agent, tasks: u.tasks, user: u.user })}
    >
      {"★".repeat(Math.max(1, Math.min(3, Math.ceil(level / 2))))} {label} · {u.agent + u.user}
    </span>
  );
}
