"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { completeAuthCallback } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Handles Supabase email confirmation redirects (`#access_token=...&refresh_token=...`).
 *  Verifies the JWT directly via the local backend against Supabase Auth, syncs the researcher profile
 *  to Postgres, notifies any open workspace tabs, and redirects straight into the workspace. */
export default function AuthCallbackPage() {
  const router = useRouter();
  const { t } = useI18n();
  const [state, setState] = useState<"verifying" | "done" | "error">("verifying");
  const [message, setMessage] = useState("");

  useEffect(() => {
    const hash = window.location.hash.replace(/^#/, "");
    const params = new URLSearchParams(hash);
    const errDesc = params.get("error_description") || new URLSearchParams(window.location.search).get("error_description");
    if (errDesc) {
      setState("error");
      setMessage(errDesc);
      return;
    }

    const accessToken = params.get("access_token") || "";
    const refreshToken = params.get("refresh_token") || "";
    const expiresIn = Number(params.get("expires_in") || "3600");

    if (!accessToken) {
      setState("error");
      setMessage(t("No verification token found in the link. Please return to the app and click Sign In."));
      return;
    }

    completeAuthCallback({ access_token: accessToken, refresh_token: refreshToken, expires_in: expiresIn })
      .then(() => {
        try {
          localStorage.setItem("mpb_auth_verified", String(Date.now()));
        } catch {}
        setState("done");
        setTimeout(() => router.replace("/"), 1200);
      })
      .catch((e) => {
        setState("error");
        setMessage(e instanceof Error ? e.message : String(e));
      });
  }, [router, t]);

  return (
    <main className="flex min-h-full items-center justify-center bg-paper p-6">
      <div className="w-full max-w-md rounded-2xl border border-line bg-card p-6 text-center shadow-lg">
        <div className="mx-auto inline-flex items-center gap-2 rounded-full bg-accent-soft px-3 py-1 text-xs font-medium text-accent">
          Micro-Planet Bioscience
        </div>
        {state === "verifying" && (
          <>
            <h1 className="mt-4 font-serif text-lg font-semibold text-ink">{t("Verifying your email…")}</h1>
            <p className="mt-2 text-xs text-soft">{t("Syncing your verified researcher account with the cloud.")}</p>
          </>
        )}
        {state === "done" && (
          <>
            <h1 className="mt-4 font-serif text-lg font-semibold text-accent">✓ {t("Email verified!")}</h1>
            <p className="mt-2 text-xs text-soft">{t("Entering your Micro-Planet Bioscience workspace…")}</p>
          </>
        )}
        {state === "error" && (
          <>
            <h1 className="mt-4 font-serif text-lg font-semibold text-warn">{t("Verification could not complete")}</h1>
            <p className="mt-2 text-xs text-soft">{message}</p>
            <button
              type="button"
              onClick={() => router.replace("/")}
              className="mt-4 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:opacity-90 dark:text-black"
            >
              {t("Return to workspace")}
            </button>
          </>
        )}
      </div>
    </main>
  );
}
