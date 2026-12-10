"use client";

import { useEffect, useState } from "react";
import { getNetwork, type NetworkReport } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { NetworkPolicyCard } from "@/components/settings/network-policy-card";
import { useI18n } from "@/lib/i18n";

/** The proxy settings Biomni sees, read-only. Credentials in a proxy address are hidden. Remote access is not part of this page. */
export function NetworkSection() {
  const { t } = useI18n();
  const [report, setReport] = useState<NetworkReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getNetwork()
      .then(setReport)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  return (
    <div className="space-y-4">
      <Card hint={t("The proxy settings Micro-Planet Bioscience uses for web and model requests. Read-only: change them in your computer's or your shell's environment, then restart Micro-Planet Bioscience.")}>
        {error && <div className={alertError}>{error}</div>}
        {!report && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
        {report && (
          <>
            <p className="mb-3 text-sm">
              {report.in_use ? t("A proxy is in use.") : t("No proxy is set: requests go directly to the internet.")}
            </p>
            <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
              {report.proxies.map((p) => (
                <div key={p.name} className="contents">
                  <dt className="font-mono text-xs text-ink-2">{p.name}</dt>
                  <dd className="break-all">{p.value ?? <span className="text-ink-2">{t("not set")}</span>}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </Card>
      <NetworkPolicyCard />
    </div>
  );
}
