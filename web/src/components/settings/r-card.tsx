"use client";

import { useCallback, useEffect, useState } from "react";
import { getDoctor, getHealth, type DoctorCheck } from "@/lib/api";
import { RInstaller } from "@/components/settings/r-installer";
import { Card, alertError } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** The R the agent can run: whether R was found, and which R packages the check found. R runs in its own session beside Python, and
 *  the app installs nothing into your R library. */
export function RCard() {
  const { t } = useI18n();
  const [available, setAvailable] = useState<boolean | null>(null);
  const [row, setRow] = useState<DoctorCheck | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    getHealth()
      .then((h) => setAvailable(Boolean(h.r_available)))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
    getDoctor()
      .then((d) => setRow(d.checks.find((c) => c.id === "r") ?? null))
      .catch(() => setRow(null));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const missingR =
    available === false ||
    (row?.id === "r" &&
      row.status !== "ok" &&
      row.key === "Rscript is not installed, so R packages such as Seurat or DESeq2 are unavailable.");

  return (
    <Card >
      {error && <div className={alertError}>{error}</div>}
      {available === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {available !== null && (
        <p role="status" className={`text-sm font-medium ${available ? "" : "text-warn"}`}>
          {available ? t("R was found on this computer: the agent can run R code.") : t("R was not found on this computer, so the agent cannot run R code.")}
        </p>
      )}
      {row && <p className="text-sm text-soft">{row.key ? t(row.key, row.vars) : row.detail}</p>}
      {missingR && (
        <div className="mt-2">
          <RInstaller onDone={load} />
        </div>
      )}
      <ul className="list-disc space-y-1 pl-5 text-xs text-soft">
        <li>{t("R runs in its own session beside Python. A step that times out or is stopped in one leaves the other, and its variables, alone.")}</li>
        <li>{t("Only R packages that are already installed can be loaded. The app installs nothing into your R library.")}</li>
        <li>{t("R code that reaches the internet is refused while Python network access is limited (Connections → Network): fetch the data with Python and read the saved file in R.")}</li>
        <li>{t("The variables each session holds are listed under Variables in the conversation's tools.")}</li>
      </ul>
    </Card>
  );
}
