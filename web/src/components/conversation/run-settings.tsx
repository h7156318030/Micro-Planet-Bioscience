"use client";

import { useEffect, useState } from "react";
import { getTaskRecipe, type TaskRecipe } from "@/lib/api";
import { endRows, packageLines, summaryRows, type SettingRow } from "@/lib/run-settings";
import { useI18n } from "@/lib/i18n";

/** The settings and environment a task ran under, as they were when it started (they are written once and never changed), the facts
 *  known at its end, and what is different now. A task from before recipes were kept says so. Holds no key or password. */
export function RunSettings({ taskId }: { taskId: string }) {
  const { t } = useI18n();
  const [data, setData] = useState<TaskRecipe | "none" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getTaskRecipe(taskId)
      .then((r) => alive && setData(r))
      .catch((e) => {
        if (!alive) return;
        const message = e instanceof Error ? e.message : String(e);
        if (/no recipe/i.test(message)) setData("none");
        else setError(message);
      });
    return () => {
      alive = false;
    };
  }, [taskId]);

  if (error) return <p className="text-xs text-warn">{error}</p>;
  if (data === null) return <p className="text-xs text-soft">{t("Loading…")}</p>;
  if (data === "none") return <p className="text-xs text-soft">{t("No settings were recorded for this task: it ran before run settings were kept.")}</p>;

  const line = (r: SettingRow) => (
    <div key={r.label} className="contents">
      <dt className="text-soft">{t(r.label)}</dt>
      <dd className="min-w-0 break-words">{r.translate ? t(r.value) : r.value}</dd>
    </div>
  );
  const packages = packageLines(data.recipe);
  const end = endRows(data.end);
  return (
    <div className="space-y-3 text-xs">
      <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-1">{summaryRows(data.recipe).map(line)}</dl>
      {end.length > 0 && <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 border-t border-line pt-2">{end.map(line)}</dl>}
      {packages.length > 0 && (
        <details>
          <summary className="cursor-pointer text-soft hover:text-ink">{t("Package versions ({n})", { n: packages.length })}</summary>
          <p className="mt-1 break-words font-mono text-micro">{packages.join(" · ")}</p>
        </details>
      )}
      {data.differs_now.length > 0 ? (
        <div className="rounded-md border border-line bg-paper p-2">
          <p className="font-medium">{t("Different now")}</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-soft">
            {data.differs_now.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="text-soft">{t("The settings in force now are the same as these.")}</p>
      )}
      <p className="text-soft">{t("A recipe is written when the task starts and never changed afterwards. It holds no key or password, and the instructions are kept only as a fingerprint.")}</p>
    </div>
  );
}
