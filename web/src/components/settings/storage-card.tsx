"use client";

import { useEffect, useState } from "react";
import { getStorage, type StorageUsage } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";
import { formatBytes } from "@/lib/format-bytes";

/** How much disk the app's data folder uses, by group, largest first. Read-only: nothing is deleted from here. */
export function StorageCard() {
  const { t } = useI18n();
  const [usage, setUsage] = useState<StorageUsage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getStorage()
      .then(setUsage)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const max = usage?.items[0]?.bytes ?? 0;

  return (
    <Card hint={t("How much disk the app's data uses. Nothing is deleted from this page.")}>
      {error && <div className={alertError}>{error}</div>}
      {!usage && !error && <p className="text-sm text-ink-2">{t("Measuring…")}</p>}
      {usage && (
        <div className="space-y-3">
          <p className="text-sm">
            {t("Total")}: <span className="font-medium">{formatBytes(usage.total_bytes)}</span>
          </p>
          {usage.paths && usage.paths.length > 0 && (
            <div className="space-y-1">
              <p className="text-sm font-medium">{t("Where files go")}</p>
              <ul className="space-y-1 text-xs text-ink-2">
                {usage.paths.map((p) => (
                  <li key={p.key} className="flex flex-wrap gap-x-2">
                    <span>{t(p.label)}:</span>
                    <code className="break-all">{p.path}</code>
                  </li>
                ))}
              </ul>
              <p className="text-xs text-soft">{t("The folder each library imports into is set on its page (Library → the library → Import folder).")}</p>
            </div>
          )}
          <ul className="space-y-2">
            {usage.items.map((i) => (
              <li key={i.key}>
                <div className="flex justify-between text-sm">
                  <span>{t(i.label)}</span>
                  <span className="text-ink-2">
                    {formatBytes(i.bytes)} · {i.files} {t("files")}
                  </span>
                </div>
                <div className="mt-1 h-1.5 rounded bg-paper-2">
                  <div
                    className="h-1.5 rounded bg-accent"
                    style={{ width: max > 0 ? `${Math.max(2, (i.bytes / max) * 100)}%` : "0%" }}
                    aria-hidden
                  />
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
