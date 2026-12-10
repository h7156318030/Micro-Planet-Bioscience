"use client";

import { useEffect, useState } from "react";
import { setAccessToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** When the backend refuses a request for lack of the access token, ask for it once and reload (remote access). */
export function AccessGate() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");

  useEffect(() => {
    const onAuth = () => setOpen(true);
    window.addEventListener("biomni:auth", onAuth);
    return () => window.removeEventListener("biomni:auth", onAuth);
  }, []);

  if (!open) return null;
  const save = () => {
    const v = value.trim();
    if (!v) return;
    setAccessToken(v);
    window.location.reload();
  };
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-4" role="dialog" aria-modal="true" aria-label={t("Access token")}>
      <div className="w-full max-w-md rounded-xl border border-line bg-card p-5 shadow-xl">
        <h2 className="font-serif text-xl font-semibold">{t("Enter the access token")}</h2>
        <p className="mt-2 text-sm text-ink-2">
          {t("This Micro-Planet Bioscience is on another computer with remote access turned on. Ask its owner for the access token (Settings, Connections, Remote access).")}
        </p>
        <input
          autoFocus
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && save()}
          placeholder={t("Access token")}
          className="mt-3 w-full rounded-md border border-line bg-paper px-3 py-2 font-mono text-sm outline-none focus:border-accent"
        />
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" onClick={() => setOpen(false)} className="rounded-md border border-line px-3 py-1.5 text-sm hover:bg-paper-2">
            {t("Cancel")}
          </button>
          <button type="button" onClick={save} disabled={!value.trim()} className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50">
            {t("Continue")}
          </button>
        </div>
      </div>
    </div>
  );
}
