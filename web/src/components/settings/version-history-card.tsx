"use client";

import { useState } from "react";
import { adoptAllVersions } from "@/lib/api";
import { Card } from "@/components/settings/ui";
import { adoptSummary } from "@/lib/version-check";
import { useI18n } from "@/lib/i18n";

/** Version history of the result files. Files from before versions were kept have no history; this brings them in as version 1,
 *  dated by the file's own modification time. It only reads the folders: no file is moved, changed or deleted, and running it again
 *  adds nothing that is already there. */
export function VersionHistoryCard() {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ files: number; folders: number; errors: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setResult(adoptSummary(await adoptAllVersions()));
    } catch (e) {
      setResult(null);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={t("Version history")}
      hint={t(
        "Result files keep every version the app has seen. Older files, from before versions were kept, have no history yet. This brings them in as version 1, dated by the file's own time. It only reads your folders: no file is moved, changed or deleted, and running it again adds nothing that is already there.",
      )}
    >
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={run} disabled={busy} className="rounded-md border border-line px-3 py-1.5 text-sm hover:border-accent disabled:opacity-50">
          {busy ? t("Working…") : t("Bring older files into version history")}
        </button>
        {result && (
          <span role="status" className={`text-sm ${result.errors ? "text-warn" : "text-soft"}`}>
            {result.files === 0 && result.errors === 0
              ? t("Nothing to bring in: every file already has a history.")
              : t("{files} files in {folders} folders were brought in.", { files: result.files, folders: result.folders }) +
                (result.errors ? " " + t("{n} folders could not be read.", { n: result.errors }) : "")}
          </span>
        )}
        {error && <span className="text-sm text-warn">{error}</span>}
      </div>
    </Card>
  );
}
