"use client";

import { useEffect, useState } from "react";
import { autoSetupKilo, listProviders, setProviderConsent, type Provider } from "@/lib/api";
import { modelsChanged } from "@/lib/models-bus";
import { useI18n } from "@/lib/i18n";

/** Asks once whether to use free Kilo models; clicking accept runs live Auto-Best selection so beginners get the fastest working free model immediately. */
export function KiloConsent({ onAnswered }: { onAnswered: () => void }) {
  const { t } = useI18n();
  const [kilo, setKilo] = useState<Provider | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listProviders()
      .then((r) => setKilo(r.providers.find((p) => p.id === "kilo" && p.keyless && p.consent === "") ?? null))
      .catch(() => setKilo(null));
  }, []);

  if (!kilo) return null;

  async function acceptBest() {
    setBusy(true);
    try {
      await autoSetupKilo();
      modelsChanged();
      setKilo(null);
      onAnswered();
    } catch {
      await setProviderConsent("kilo", "yes").catch(() => {});
      setKilo(null);
      onAnswered();
    } finally {
      setBusy(false);
    }
  }

  async function decline() {
    setBusy(true);
    try {
      await setProviderConsent("kilo", "no");
      setKilo(null);
      onAnswered();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto mb-3 max-w-3xl rounded-xl border border-line bg-card p-3 text-sm">
      <div className="font-medium">{t("Use free models from Kilo?")}</div>
      <p className="mt-1 text-soft">
        {t("Kilo Gateway gives free models with no account. Click below to auto-detect and activate the fastest free tool-capable model. Use it for everyday questions, not for unpublished research or patient data.")}
      </p>
      <div className="mt-2 flex gap-2">
        <button type="button" disabled={busy} onClick={acceptBest} className="rounded-lg bg-accent px-3 py-1.5 text-white disabled:opacity-60">
          {busy ? t("Testing free models…") : t("Auto-connect best free model")}
        </button>
        <button type="button" disabled={busy} onClick={decline} className="rounded-lg border border-line px-3 py-1.5 disabled:opacity-60">
          {t("Not now")}
        </button>
      </div>
    </div>
  );
}
