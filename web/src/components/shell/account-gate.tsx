"use client";

import { useEffect, useState, type FormEvent } from "react";
import { getAccountStatus, registerAccount, type AccountStatus } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { alertError, btnPrimary, inputCls } from "@/components/settings/ui";

const ROLES = [
  { id: "pi", label: "PI / Professor" },
  { id: "postdoc", label: "Postdoc / Researcher" },
  { id: "phd", label: "PhD / Graduate Student" },
  { id: "biotech_rd", label: "Biotech / Pharma R&D" },
  { id: "clinician", label: "Clinician / MD" },
  { id: "student", label: "Undergraduate / Student" },
  { id: "other", label: "Other" },
] as const;

/** First-time Researcher Registration Gate (v0.2.0): captures user profile before accessing OS-level proactive features. */
export function AccountGate() {
  const { lang, setLang, t } = useI18n();
  const [status, setStatus] = useState<AccountStatus | null>(null);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<string>("phd");
  const [institution, setInstitution] = useState("");
  const [field, setField] = useState("");
  const [consent, setConsent] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getAccountStatus()
      .then(setStatus)
      .catch(() => setStatus(null));
  }, []);

  if (!status || status.registered || status.dev_skip) return null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const next = await registerAccount({
        email,
        name,
        role,
        institution,
        research_field: field,
        consent_privacy: consent,
      });
      setStatus(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-line bg-panel p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h1 className="font-serif text-2xl font-semibold">{t("Sign in to Micro-Planet Bioscience")}</h1>
            <p className="mt-1 text-xs text-soft">
              {t("Create your free researcher account to unlock the OS-level Proactive Agent, Desktop Floating Orb, and Live Voice.")}
            </p>
          </div>
          <div className="inline-flex shrink-0 rounded-lg border border-line bg-card p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setLang("en")}
              className={`rounded-md px-2.5 py-1 font-medium ${lang === "en" ? "bg-accent text-white" : "text-soft hover:text-ink"}`}
            >
              EN
            </button>
            <button
              type="button"
              onClick={() => setLang("zh")}
              className={`rounded-md px-2.5 py-1 font-medium ${lang === "zh" ? "bg-accent text-white" : "text-soft hover:text-ink"}`}
            >
              中文
            </button>
          </div>
        </div>

        <form onSubmit={submit} className="mt-5 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block space-y-1 text-xs">
              <span className="font-medium text-ink">{t("Work or academic email")} *</span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@university.edu"
                className={inputCls}
              />
            </label>
            <label className="block space-y-1 text-xs">
              <span className="font-medium text-ink">{t("Your name")} *</span>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t("e.g. Dr. Lin")}
                className={inputCls}
              />
            </label>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block space-y-1 text-xs">
              <span className="font-medium text-ink">{t("Role")}</span>
              <select value={role} onChange={(e) => setRole(e.target.value)} className={inputCls}>
                {ROLES.map((r) => (
                  <option key={r.id} value={r.id}>
                    {t(r.label)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1 text-xs">
              <span className="font-medium text-ink">{t("Institution / Company")}</span>
              <input
                type="text"
                value={institution}
                onChange={(e) => setInstitution(e.target.value)}
                placeholder={t("University, hospital or biotech")}
                className={inputCls}
              />
            </label>
          </div>

          <label className="block space-y-1 text-xs">
            <span className="font-medium text-ink">{t("Primary research field")}</span>
            <input
              type="text"
              value={field}
              onChange={(e) => setField(e.target.value)}
              placeholder={t("e.g. Oncology, Immunology, Bioinformatics, Drug Discovery")}
              className={inputCls}
            />
          </label>

          <label className="flex cursor-pointer items-start gap-2 rounded-xl border border-line bg-paper-2/50 p-3 text-xs text-ink-2">
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
              className="mt-0.5 shrink-0 accent-accent"
            />
            <span>
              {t("I agree to register my account profile. Your local PDFs, experimental datasets, and personal API keys stay strictly on this computer and are never uploaded.")}
            </span>
          </label>

          {error && <div className={alertError}>{error}</div>}

          <div className="flex items-center justify-between pt-1">
            <span className="text-[11px] text-soft">
              {t("Includes {days}-day offline grace for lab networks.", { days: status.offline_grace_days })}
            </span>
            <button type="submit" disabled={busy} className={btnPrimary}>
              {busy ? t("Registering…") : t("Continue to workspace →")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
