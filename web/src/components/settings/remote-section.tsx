"use client";

import { useEffect, useState } from "react";
import { getRemote, rotateRemoteToken, setRemote, type RemoteView } from "@/lib/api";
import { Card, alertError, btnPrimary, btnSecondary, btnSmall, panel, useUrlTab, Tabs } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Remote access, in the three modes AIPOCH shows: off, the app (not available here), and the browser with a token (this app). The mode is
 *  one tab; the address, the token and its renewal are the other, so the choice is not buried under the connection details. */
export function RemoteSection() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["mode", "connect"] as const, "mode");
  const [view, setView] = useState<RemoteView | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    getRemote()
      .then(setView)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const run = async (fn: () => Promise<RemoteView>) => {
    setBusy(true);
    setError(null);
    setCopied(false);
    try {
      const v = await fn();
      setView(v);
      setToken(v.token ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!token) return;
    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
    } catch {}
  };

  const mode = view?.enabled ? "browser" : "off";
  const modes: { id: "off" | "app" | "browser"; title: string; text: string; available: boolean }[] = [
    { id: "off", title: t("Off"), text: t("Remote access is paused. Devices you trust keep their saved access for later."), available: true },
    { id: "app", title: t("App access"), text: t("Opens Micro-Planet Bioscience from a signed-in phone app. Not available in this version: it needs a separate app service."), available: false },
    { id: "browser", title: t("Browser access"), text: t("Opens Micro-Planet Bioscience in any browser on another device, with an access token."), available: true },
  ];

  return (
    <div className="space-y-4">
      <Tabs
        label={t("Remote browser access")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "mode", label: t("Mode") },
          { id: "connect", label: t("Connect") },
        ]}
      />
      <Card title={t("Remote browser access")} hint={t("Choose who can open the Micro-Planet Bioscience workspace on this computer. Your projects, agents, files and notebooks keep running here.")}>
        {error && <div className={alertError}>{error}</div>}
        {!view && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
        {view && tab === "mode" && (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              {modes.map((m) => {
                const selected = mode === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    disabled={!m.available || busy}
                    onClick={() => {
                      if (m.id === "off" && view.enabled) run(() => setRemote(false));
                      if (m.id === "browser" && !view.enabled) run(() => setRemote(true));
                    }}
                    aria-pressed={selected}
                    className={`rounded-xl border p-4 text-left transition ${
                      selected ? "border-accent bg-accent-soft" : "border-line bg-card hover:border-accent"
                    } disabled:cursor-not-allowed disabled:opacity-50`}
                  >
                    <div className="text-sm font-medium">{m.title}</div>
                    <p className="mt-1 text-xs text-ink-2">{m.text}</p>
                    {!m.available && <p className="mt-2 text-xs text-warn">{t("Not available here")}</p>}
                  </button>
                );
              })}
            </div>

            <div className="rounded-md bg-paper-2 px-3 py-2 text-sm">
              {view.enabled ? t("Remote browser access is on.") : t("Remote browser access is off.")}{" "}
              <span className="text-ink-2">{t("Changes to this setting are made on this computer only.")}</span>
            </div>

            {view.needs_restart && <div className={`${alertError.replace("bg-red-50", "bg-amber-50").replace("text-red-700", "text-amber-800")}`}>{t("Restart Micro-Planet Bioscience to apply this change: run stop.bat, then start.bat.")}</div>}
          </div>
        )}

        {view && tab === "connect" && (
          <div className="space-y-4">
            {!view.enabled && <p className="text-sm text-ink-2">{t("Turn on browser access under Mode to see the address and the token.")}</p>}

            {view.enabled && (
              <div className={panel}>
                <div className="text-sm font-medium">{t("On another device, open")}</div>
                {view.addresses.length === 0 ? (
                  <p className="mt-1 text-sm text-ink-2">{t("No network address was found on this computer.")}</p>
                ) : (
                  <ul className="mt-2 space-y-1">
                    {view.addresses.map((a) => (
                      <li key={a} className="font-mono text-sm">
                        http://{a}:{view.web_port}
                      </li>
                    ))}
                  </ul>
                )}
                <p className="mt-2 text-xs text-ink-2">{t("Windows may ask to allow access through the firewall the first time: allow it on private networks.")}</p>
              </div>
            )}

            {token && (
              <div className={panel}>
                <div className="text-xs text-ink-2">{t("Access token. Copy it now: it is shown only once.")}</div>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <code className="break-all rounded bg-card px-2 py-1 text-sm">{token}</code>
                  <button type="button" onClick={copy} className={btnSmall}>
                    {copied ? t("Copied") : t("Copy")}
                  </button>
                </div>
              </div>
            )}

            {view.enabled && (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
                <p className="text-xs text-ink-2">
                  {view.token_masked
                    ? t("The current token starts with {t}. A new token stops the old one at once.", { t: view.token_masked.slice(0, 4) })
                    : t("No token yet. One is made when you turn remote access on.")}
                </p>
                <button type="button" disabled={busy} onClick={() => run(rotateRemoteToken)} className={btnSecondary}>
                  {t("Make a new token")}
                </button>
              </div>
            )}

            <p className="text-xs text-soft">
              {t("Anyone with the token can use Micro-Planet Bioscience on this computer, including running code here. Keep it private, and turn remote access off when you are not using it.")}
            </p>
          </div>
        )}
      </Card>
    </div>
  );
}
