"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import {
  getAccountStatus,
  resendVerificationEmail,
  signinAccount,
  signupAccount,
  verifyAuthOtp,
  type AccountStatus,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const ROLE_OPTIONS = [
  { id: "pi", label: "PI / Professor" },
  { id: "postdoc", label: "Postdoc / Researcher" },
  { id: "phd", label: "PhD / Graduate Student" },
  { id: "biotech_rd", label: "Biotech / Pharma R&D" },
  { id: "clinician", label: "Clinician / MD" },
  { id: "student", label: "Undergraduate / Student" },
  { id: "other", label: "Other" },
] as const;

type Mode = "signup" | "signin" | "verify";

/** Real Cloud Authentication Gate powered by Supabase Auth + Postgres RLS.
 *  Enforces real email verification (blocks fake emails), syncs researcher profiles to cloud Postgres,
 *  and grants a 14-day HMAC-sealed offline grace period for laboratory networks. */
export function AccountGate() {
  const pathname = usePathname();
  const { t, lang, setLang } = useI18n();
  const [status, setStatus] = useState<AccountStatus | null>(null);
  const [mode, setMode] = useState<Mode>("signup");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<string>("phd");
  const [institution, setInstitution] = useState("");
  const [field, setField] = useState("");
  const [consent, setConsent] = useState(true);

  const [otpCode, setOtpCode] = useState("");
  const [showOtpBox, setShowOtpBox] = useState(false);
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshStatus = () => {
    getAccountStatus()
      .then((s) => setStatus(s))
      .catch(() => setStatus(null));
  };

  useEffect(() => {
    refreshStatus();
    const onFocus = () => refreshStatus();
    const onStorage = (e: StorageEvent) => {
      if (e.key === "mpb_auth_verified") refreshStatus();
    };
    window.addEventListener("focus", onFocus);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  // Automatic 3-second silent verification polling while on the "verify" step:
  // As soon as the user clicks the confirmation link on their phone or PC, this desktop window unlocks automatically!
  useEffect(() => {
    if (mode !== "verify" || !email.trim() || !password) return;
    let alive = true;
    const poll = () => {
      signinAccount({ email: email.trim(), password })
        .then((res) => {
          if (alive && res.registered) setStatus(res);
        })
        .catch(() => {
          // Expected while still waiting for email link click
        });
    };
    const timer = setInterval(poll, 3000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [mode, email, password]);

  // Do not cover the email verification callback route.
  if (pathname?.startsWith("/auth/callback")) return null;
  if (!status || status.registered || status.dev_skip) return null;

  // Use the public HTTPS landing page so clicking the link on ANY mobile phone or PC browser always opens cleanly (never a broken localhost page!).
  const callbackUrl = "https://h7156318030.github.io/Micro-Planet-Bioscience/verified.html";

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setBusy(true);
    try {
      const res = await signupAccount({
        email: email.trim(),
        password,
        name: name.trim(),
        role,
        institution: institution.trim(),
        research_field: field.trim(),
        consent_privacy: consent,
        redirect_to: callbackUrl,
      });
      if ("registered" in res && res.registered) {
        setStatus(res);
      } else {
        setMode("verify");
        setInfo(t("Verification email sent to {email}. Click the confirmation link in your inbox (on this computer or your phone), then click Sign In below.", { email: email.trim() }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSignin = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setError(null);
    setInfo(null);
    setBusy(true);
    try {
      const res = await signinAccount({ email: email.trim(), password });
      setStatus(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleResend = async () => {
    setError(null);
    setInfo(null);
    setResending(true);
    try {
      await resendVerificationEmail({ email: email.trim(), redirect_to: callbackUrl });
      setInfo(t("Verification email re-sent. Please check your inbox and spam folder."));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setResending(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setBusy(true);
    try {
      const res = await verifyAuthOtp({ email: email.trim(), token: otpCode.trim() });
      setStatus(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("Sign in to Micro-Planet Bioscience")}
      className="fixed inset-0 z-[100] flex items-center justify-center overflow-y-auto bg-paper/95 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-lg rounded-2xl border border-line bg-card p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full bg-accent-soft px-2.5 py-0.5 text-xs font-medium text-accent">
              <span>Micro-Planet Bioscience</span>
              <span>·</span>
              <span>{t("Cloud Verified Account")}</span>
            </div>
            <h1 className="mt-2 font-serif text-xl font-semibold text-ink">
              {mode === "verify"
                ? t("Verify your email address")
                : mode === "signin"
                  ? t("Sign in to your account")
                  : t("Create your researcher account")}
            </h1>
            <p className="mt-1 text-xs text-soft">
              {mode === "verify"
                ? t("Real email verification protects your account and syncs your plan across devices.")
                : t("Verify your email once to unlock the OS-level Proactive Agent, Desktop Floating Orb, and Live Voice.")}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setLang(lang === "zh" ? "en" : "zh")}
            className="shrink-0 rounded-md border border-line px-2 py-1 text-xs text-soft hover:border-accent hover:text-ink"
          >
            {lang === "zh" ? "EN" : "中文"}
          </button>
        </div>

        {mode !== "verify" && (
          <div className="mt-4 grid grid-cols-2 rounded-lg border border-line bg-panel p-1 text-xs font-medium">
            <button
              type="button"
              onClick={() => { setMode("signup"); setError(null); setInfo(null); }}
              className={`rounded-md py-1.5 transition-colors ${mode === "signup" ? "bg-card text-ink shadow-sm" : "text-soft hover:text-ink"}`}
            >
              {t("Create account")}
            </button>
            <button
              type="button"
              onClick={() => { setMode("signin"); setError(null); setInfo(null); }}
              className={`rounded-md py-1.5 transition-colors ${mode === "signin" ? "bg-card text-ink shadow-sm" : "text-soft hover:text-ink"}`}
            >
              {t("Sign in")}
            </button>
          </div>
        )}

        {mode === "signup" && (
          <form onSubmit={handleSignup} className="mt-4 space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="text-xs font-medium text-ink">
                  {t("Work or academic email")} <span className="text-warn">*</span>
                </span>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@university.edu"
                  className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                />
              </label>

              <label className="block">
                <span className="text-xs font-medium text-ink">
                  {t("Password")} <span className="text-warn">*</span>
                </span>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={t("At least 6 characters")}
                  className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                />
              </label>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="text-xs font-medium text-ink">
                  {t("Your name")} <span className="text-warn">*</span>
                </span>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={t("e.g. Dr. Lin")}
                  className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                />
              </label>

              <label className="block">
                <span className="text-xs font-medium text-ink">{t("Role")}</span>
                <select
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                >
                  {ROLE_OPTIONS.map((r) => (
                    <option key={r.id} value={r.id}>
                      {t(r.label)}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="text-xs font-medium text-ink">{t("Institution / Company")}</span>
                <input
                  type="text"
                  value={institution}
                  onChange={(e) => setInstitution(e.target.value)}
                  placeholder={t("University, hospital or biotech")}
                  className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                />
              </label>

              <label className="block">
                <span className="text-xs font-medium text-ink">{t("Primary research field")}</span>
                <input
                  type="text"
                  value={field}
                  onChange={(e) => setField(e.target.value)}
                  placeholder={t("e.g. Oncology, Bioinformatics")}
                  className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                />
              </label>
            </div>

            <label className="flex items-start gap-2 rounded-lg border border-line bg-panel p-3 text-xs text-soft">
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
                className="mt-0.5 accent-[var(--accent)]"
              />
              <span>
                {t("I agree to register my account profile. Your local PDFs, experimental datasets, and personal API keys stay strictly on this computer and are never uploaded.")}
              </span>
            </label>

            {error && <p className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{t(error)}</p>}

            <div className="flex items-center justify-between gap-3 pt-1">
              <span className="text-[11px] text-soft">
                {t("Includes {days}-day offline grace for lab networks.", { days: status.offline_grace_days })}
              </span>
              <button
                type="submit"
                disabled={busy || !email.trim() || password.length < 6 || !name.trim() || !consent}
                className="rounded-lg bg-accent px-5 py-2 text-sm font-medium text-white hover:opacity-90 disabled:opacity-40 dark:text-black"
              >
                {busy ? t("Sending verification…") : t("Register & verify email →")}
              </button>
            </div>
          </form>
        )}

        {mode === "signin" && (
          <form onSubmit={handleSignin} className="mt-4 space-y-3">
            <label className="block">
              <span className="text-xs font-medium text-ink">{t("Work or academic email")}</span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@university.edu"
                className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              />
            </label>

            <label className="block">
              <span className="text-xs font-medium text-ink">{t("Password")}</span>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={t("Enter your password")}
                className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              />
            </label>

            {info && <p className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{info}</p>}
            {error && <p className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{t(error)}</p>}

            <div className="flex items-center justify-between gap-3 pt-1">
              <button
                type="button"
                disabled={resending || !email.trim()}
                onClick={handleResend}
                className="text-xs text-soft hover:text-accent disabled:opacity-40"
              >
                {resending ? t("Resending…") : t("Resend verification email")}
              </button>
              <button
                type="submit"
                disabled={busy || !email.trim() || !password}
                className="rounded-lg bg-accent px-5 py-2 text-sm font-medium text-white hover:opacity-90 disabled:opacity-40 dark:text-black"
              >
                {busy ? t("Signing in…") : t("Sign in →")}
              </button>
            </div>
          </form>
        )}

        {mode === "verify" && (
          <div className="mt-4 space-y-4">
            <div className="rounded-xl border border-accent/30 bg-accent-soft/40 p-4 text-sm text-ink">
              <div className="flex items-center gap-2 font-medium">
                <span className="pulse inline-block h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
                <span>{t("Check your inbox: {email}", { email: email.trim() })}</span>
              </div>
              <ol className="mt-2 list-decimal space-y-1 pl-5 text-xs text-soft">
                <li>{t("Open the verification email from Micro-Planet Bioscience (check spam/junk if needed).")}</li>
                <li>{t("Click the confirmation link inside the email — works cleanly on both your phone and computer.")}</li>
                <li>{t("This window checks automatically every 3 seconds and unlocks as soon as you verify!")}</li>
              </ol>
            </div>

            {info && <p className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{info}</p>}
            {error && <p className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{t(error)}</p>}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => handleSignin()}
                disabled={busy}
                className="flex-1 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:opacity-90 disabled:opacity-40 dark:text-black"
              >
                {busy ? t("Checking verification…") : t("I've verified my email — Sign in →")}
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-soft">
              <button
                type="button"
                disabled={resending}
                onClick={handleResend}
                className="hover:text-accent disabled:opacity-40"
              >
                {resending ? t("Resending…") : t("Resend verification email")}
              </button>
              <button
                type="button"
                onClick={() => setShowOtpBox((v) => !v)}
                className="hover:text-accent"
              >
                {t("Have a verification code?")}
              </button>
              <button
                type="button"
                onClick={() => { setMode("signup"); setError(null); setInfo(null); }}
                className="hover:text-ink"
              >
                {t("Change email")}
              </button>
            </div>

            {showOtpBox && (
              <form onSubmit={handleVerifyOtp} className="flex gap-2">
                <input
                  type="text"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value)}
                  placeholder={t("Enter 6 or 8-digit code")}
                  className="flex-1 rounded-lg border border-line bg-paper px-3 py-1.5 font-mono text-sm tracking-widest text-ink outline-none focus:border-accent"
                />
                <button
                  type="submit"
                  disabled={busy || otpCode.trim().length < 6}
                  className="rounded-lg border border-accent bg-accent-soft px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent hover:text-white disabled:opacity-40"
                >
                  {t("Verify code")}
                </button>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
