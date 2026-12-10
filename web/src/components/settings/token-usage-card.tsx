"use client";

import { useEffect, useState } from "react";
import { getTokenUsage, type TokenUsage } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Tokens of the model calls recorded on this computer in the last 30 days. Providers that report no counts add nothing. */
export function TokenUsageCard() {
  const { t } = useI18n();
  const [u, setU] = useState<TokenUsage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getTokenUsage(30)
      .then(setU)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const stat = (label: string, value: string) => (
    <div className="rounded-xl border border-line bg-paper-2 px-4 py-3">
      <div className="text-xs text-ink-2">{label}</div>
      <div className="mt-0.5 font-serif text-2xl font-semibold">{value}</div>
    </div>
  );

  return (
    <Card
      title={t("Tokens, last 30 days")}
      hint={t("Counted from the model calls recorded on this computer. A provider that reports no token counts adds nothing here.")}
    >
      {error && <div className={alertError}>{error}</div>}
      {!u && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
      {u && (
        <>
          <div className="grid gap-3 sm:grid-cols-4">
            {stat(t("Input tokens"), u.input_tokens.toLocaleString())}
            {stat(t("Output tokens"), u.output_tokens.toLocaleString())}
            {stat(t("Cached share of input"), u.cached_share === null ? "—" : `${Math.round(u.cached_share * 100)}%`)}
            {stat(t("Model calls"), String(u.model_calls))}
          </div>
          {!u.tokens_known && <p className="text-xs text-ink-2">{t("None of the recorded model calls reported token counts.")}</p>}
        </>
      )}
    </Card>
  );
}
