"use client";

import { useEffect, useState } from "react";
import { getOsOperator, putOsOperator, type OsOperatorState } from "@/lib/api";
import { Card, Toggle, alertError, btnDanger, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

const CAP_LABELS: Record<string, string> = {
  os_system_info: "System Telemetry",
  os_windows: "Window Control",
  os_processes: "Process & App Launch",
  os_clipboard: "Clipboard",
  os_notify: "Desktop Alerts",
  os_shell: "OS Shell",
  uia_desktop_automation: "Windows UIA",
  vision_computer_control: "Vision Control",
  browser_automation: "Browser",
  rust_ripgrep_search: "Rust Search",
};

/** Control card for the v0.2.0 OS-Level Proactive System Operator (highest privilege + instant emergency pause + audit trail). */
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
      title={t("OS System Operator (highest privilege)")}
      hint={t("Grants the proactive agent direct system-level control over windows, processes, apps, clipboard, OS shell, Windows UI Automation, and browser automation. Every action is recorded in the audit log.")}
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
                hint={t("Unlocks full OS shell, cross-folder file operations, window/process management, and autonomous desktop & browser control without mid-task blocks.")}
              />
              <div className="flex items-center gap-2">
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                    state.paused
                      ? "bg-red-500/15 text-red-700 dark:text-red-300"
                      : state.enabled
                        ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                        : "bg-paper-2 text-ink-2"
                  }`}
                >
                  {state.paused ? t("Paused") : state.enabled ? t("System Operator active") : t("Standard tier ({tier})", { tier: state.tier })}
                </span>
                {state.enabled && (
                  <button type="button" disabled={busy} onClick={togglePause} className={state.paused ? btnSecondary : btnDanger}>
                    {state.paused ? t("Resume agent") : t("Emergency pause")}
                  </button>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {state.capabilities.map((cap) => (
                <span
                  key={cap}
                  className={`rounded-full border px-2 py-0.5 text-[11px] ${
                    state.enabled && !state.paused
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                      : "border-line bg-paper-2 text-ink-2"
                  }`}
                >
                  {t(CAP_LABELS[cap] ?? cap)}
                </span>
              ))}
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
