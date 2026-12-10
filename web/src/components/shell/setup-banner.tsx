"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getDoctor, type DoctorCheck } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { firstFailure } from "@/lib/setup-check";

const REFRESH_MS = 2 * 60 * 1000;

export function SetupBanner() {
  const { t } = useI18n();
  const [failure, setFailure] = useState<DoctorCheck | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () =>
      getDoctor()
        .then((r) => alive && setFailure(firstFailure(r.checks)))
        .catch(() => alive && setFailure(null));
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  if (!failure || dismissed) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 border-b border-red-200 bg-red-50 px-4 py-2 text-sm text-red-800">
      <span className="font-medium">{t("Micro-Planet Bioscience cannot answer yet.")}</span>
      <span className="min-w-0 flex-1 break-words">
        {failure.label}: {failure.detail}
        {failure.fix ? ` ${t("Fix")}: ${failure.fix}` : ""}
      </span>
      <Link href="/setup" className="rounded-md border border-red-300 bg-white px-2.5 py-1 text-xs hover:bg-red-100">
        {t("Set up Micro-Planet Bioscience")}
      </Link>
      <button type="button" onClick={() => setDismissed(true)} className="text-xs underline underline-offset-2" aria-label={t("Hide this message")}>
        {t("Hide")}
      </button>
    </div>
  );
}
