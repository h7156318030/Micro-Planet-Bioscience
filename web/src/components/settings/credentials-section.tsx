"use client";

import { useEffect, useState } from "react";
import { getLiteratureAccess, saveLiteratureAccess, type LiteratureAccess } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { InstitutionalAccessCard } from "@/components/settings/institutional-card";
import { useI18n } from "@/lib/i18n";

/** Credentials: the contact email, NCBI key, and institutional library access (EZproxy / OpenURL). */
export function CredentialsSection() {
  return (
    <div className="space-y-4">
      <LiteratureAccessCard />
      <InstitutionalAccessCard />
    </div>
  );
}

/** The contact email and the optional NCBI key for the literature services. Saved encrypted on this computer. */
function LiteratureAccessCard() {
  const { t } = useI18n();
  const [state, setState] = useState<LiteratureAccess | null>(null);
  const [email, setEmail] = useState("");
  const [key, setKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getLiteratureAccess()
      .then((s) => {
        setState(s);
        setEmail(s.contact_email);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const save = async (ncbi?: string) => {
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const s = await saveLiteratureAccess({ contact_email: email.trim(), ...(ncbi !== undefined ? { ncbi_api_key: ncbi } : {}) });
      setState(s);
      setKey("");
      setMessage(t("Saved."));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setMessage(t("Could not save."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      hint={t("Optional. A contact email and an NCBI key let PubMed, OpenAlex and Crossref accept more requests. Stored encrypted on this computer and sent only to those services.")}
    >
      {error && <div className={alertError}>{error}</div>}
      <label className="block space-y-1">
        <span className="text-sm font-medium">{t("Contact email")}</span>
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@lab.org"
          className="w-full rounded-md border border-line bg-card px-3 py-2 text-sm"
        />
        <span className="block text-xs text-ink-2">{t("Used in the OpenAlex and Crossref requests, so they treat you as a polite client.")}</span>
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">
          {t("NCBI API key")} <span className="font-normal text-ink-2">{state?.ncbi_key_saved ? t("(saved)") : t("(not set)")}</span>
        </span>
        <input
          type="password"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          placeholder={state?.ncbi_key_saved ? t("Leave empty to keep the saved key") : ""}
          className="w-full rounded-md border border-line bg-card px-3 py-2 text-sm"
        />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => save(key.trim() ? key.trim() : undefined)}
          disabled={saving || !state}
          className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
        >
          {saving ? t("Saving…") : t("Save")}
        </button>
        {state?.ncbi_key_saved && (
          <button
            type="button"
            onClick={() => save("")}
            disabled={saving}
            className="rounded-md border border-line px-3 py-1.5 text-sm hover:bg-paper-2 disabled:opacity-50"
          >
            {t("Remove NCBI key")}
          </button>
        )}
        {message && <span className="text-xs text-ink-2">{message}</span>}
      </div>
    </Card>
  );
}

