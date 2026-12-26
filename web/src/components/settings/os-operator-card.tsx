"use client";

import { useEffect, useState } from "react";
import { getOsOperator, putOsOperator, type OsOperatorState } from "@/lib/api";
import { Card, Toggle, alertError, btnDanger, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Control card for optional advanced system-level automation (kept behind collapsible disclosure in Permissions). */
export function OsOperatorCard() {
  const { t } = useI18n();
  const [state, setState] = useState<OsOperatorState | null>(null);
  const [busy, setBusy] = useState(false);
  const [showAudit, setShowAudit] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    getOsOperator()
      .then((r) => {
        setState(r);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  useEffect(() => {
    load();
  }, []);

  const toggleEnabled = async (enabled: boolean) => {
    setBusy(true);
    setError(null);
    try {
      setState(await putOsOperator({ enabled }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const togglePause = async () => {
    if (!state) return;
    setBusy(true);
    setError(null);
    try {
      setState(await putOsOperator({ paused: !state.paused }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={t("System-level automation")}
      hint={t("Optional advanced permission for cross-folder operations and local scripts. Public database and web searches are already allowed automatically.")}
    >
      <div className="space-y-3">
        {error && <div className={alertError}>{error}</div>}
        {state && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Toggle
                checked={state.enabled}
                onChange={(v) => void toggleEnabled(v)}
                label={t("Enable OS-level highest-privilege agent")}
                hint={t("Allows cross-folder file operations and local system scripts without mid-task confirmation.")}
              />
              <div className="flex items-center gap-2">
                {state.enabled && (
                  <button type="button" disabled={busy} onClick={togglePause} className={state.paused ? btnSecondary : btnDanger}>
                    {state.paused ? t("Resume agent") : t("Emergency pause")}
                  </button>
                )}
              </div>
            </div>

            <div className="flex items-center justify-between pt-1">
              <button
                type="button"
                onClick={() => {
                  setShowAudit((v) => !v);
                  load();
                }}
                className="text-xs text-soft underline underline-offset-2 hover:text-ink"
              >
                {showAudit ? t("Hide OS audit log") : t("Recent OS action audit ({n})", { n: state.recent_audit.length })}
              </button>
              <a href="/agent" target="_blank" rel="noreferrer" className="text-xs font-medium text-accent hover:underline">
                {t("Open Proactive Agent & Live Voice →")}
              </a>
            </div>

            {showAudit && (
              <div className="max-h-48 overflow-y-auto rounded-lg border border-line bg-paper-2/60 p-2 text-xs">
                {state.recent_audit.length === 0 ? (
                  <p className="text-soft">{t("No OS actions recorded yet.")}</p>
                ) : (
                  <ul className="space-y-1 font-mono">
                    {state.recent_audit.map((row, idx) => (
                      <li key={idx} className="truncate">
                        <span className={row.decision === "allow" ? "text-emerald-600" : "text-warn"}>[{row.decision ?? "?"}]</span>{" "}
                        <span className="text-soft">({row.tier ?? "?"})</span> {row.command ?? ""}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </Card>
  );
}
