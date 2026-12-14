"use client";

import { useEffect, useState } from "react";
import { accountRegistryCsvUrl, getAccountStatus, signOutAccount, type AccountStatus } from "@/lib/api";
import { Card, btnDanger, btnSecondary } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Account & License card under Settings → Profile. */
export function AccountCard() {
  const { t } = useI18n();
  const [status, setStatus] = useState<AccountStatus | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    getAccountStatus()
      .then(setStatus)
      .catch(() => setStatus(null));
  };

  useEffect(() => {
    load();
  }, []);

  if (!status) return null;

  const signOut = async () => {
    setBusy(true);
    try {
      setStatus(await signOutAccount());
      window.location.reload();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={t("Account & plan")}
      hint={t("Your registered researcher account, plan tier, offline grace token, and registration export.")}
    >
      {status.registered && status.user ? (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-medium">
                {status.user.name} <span className="text-xs text-soft">({status.user.email})</span>
              </div>
              <div className="text-xs text-soft">
                {[status.user.institution, status.user.research_field].filter(Boolean).join(" · ") || status.user.role}
              </div>
            </div>
            <span className="rounded-full bg-accent-soft px-2.5 py-0.5 text-xs font-semibold uppercase text-accent">
              {status.tier}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <a href={accountRegistryCsvUrl()} download="registered_users.csv" className={btnSecondary}>
              {t("Export registry CSV")}
            </a>
            <button type="button" disabled={busy} onClick={signOut} className={btnDanger}>
              {t("Sign out")}
            </button>
            <span className="ml-auto text-xs text-soft">
              {status.webhook_configured ? t("Cloud webhook sync active") : t("Local signed session ({days}d offline grace)", { days: status.offline_grace_days })}
            </span>
          </div>
        </div>
      ) : (
        <p className="text-sm text-soft">{t("Not signed in yet.")}</p>
      )}
    </Card>
  );
}
