"use client";

import { useEffect, useState } from "react";
import {
  accountRegistryCsvUrl,
  getAccountStatus,
  refreshAccountSession,
  signOutAccount,
  type AccountStatus,
} from "@/lib/api";
import { Card } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

export function AccountCard() {
  const { t } = useI18n();
  const [status, setStatus] = useState<AccountStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    getAccountStatus()
      .then(setStatus)
      .catch(() => undefined);
  }, []);

  if (!status) return null;

  const user = status.user;
  const tierLabel =
    status.tier === "team" ? "Team" : status.tier === "pro" ? "Pro" : "Free";

  const onSync = async () => {
    setSyncing(true);
    setNote(null);
    try {
      const next = await refreshAccountSession();
      setStatus(next);
      setNote(t("Cloud account & plan synced."));
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setSyncing(false);
    }
  };

  const onSignOut = async () => {
    setBusy(true);
    try {
      const next = await signOutAccount();
      setStatus(next);
      window.location.reload();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={t("Account & plan")}
      hint={t("Your verified cloud researcher account, authoritative plan tier, and offline grace window.")}
    >
      {user ? (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-ink">{user.name}</span>
                <span className="rounded-full bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent">
                  {tierLabel}
                </span>
                {status.email_verified && (
                  <span className="rounded-full border border-accent/30 bg-accent-soft/50 px-2 py-0.5 text-[11px] text-accent">
                    ✓ {t("Email verified")}
                  </span>
                )}
              </div>
              <div className="mt-0.5 text-xs text-soft">
                {user.email}
                {user.institution ? ` · ${user.institution}` : ""}
                {user.research_field ? ` · ${user.research_field}` : ""}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={syncing}
                onClick={onSync}
                className="rounded-md border border-line px-2.5 py-1 text-xs text-ink hover:border-accent disabled:opacity-40"
              >
                {syncing ? t("Syncing…") : t("Sync cloud plan")}
              </button>
              <a
                href={accountRegistryCsvUrl()}
                download="microplanet_registered_users.csv"
                className="rounded-md border border-line px-2.5 py-1 text-xs text-ink hover:border-accent"
              >
                {t("Export registry CSV")}
              </a>
              <button
                type="button"
                disabled={busy}
                onClick={onSignOut}
                className="rounded-md border border-line px-2.5 py-1 text-xs text-soft hover:border-warn hover:text-warn disabled:opacity-40"
              >
                {t("Sign out")}
              </button>
            </div>
          </div>
          {note && <p className="text-xs text-accent">{note}</p>}
          <div className="flex flex-wrap items-center gap-2 text-xs text-soft">
            <span className="rounded bg-codebg px-2 py-0.5">
              {t("Supabase Cloud Auth active")}
            </span>
            <span className="rounded bg-codebg px-2 py-0.5">
              {t("Offline grace: {days}d remaining", { days: status.offline_remaining_days ?? status.offline_grace_days })}
            </span>
          </div>
        </div>
      ) : (
        <p className="text-xs text-soft">{t("Not signed in yet.")}</p>
      )}
    </Card>
  );
}
