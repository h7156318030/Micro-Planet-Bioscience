"use client";

import { useState } from "react";
import { fileUrl } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const IMAGE_EXT = /\.(png|jpe?g|webp|svg|gif)$/i;

export function FigureCriticCard({
  file,
  path,
  passed,
  round,
  issues,
  can_retry,
  vlm_notes,
}: {
  file: string;
  path: string;
  passed: boolean;
  round: number;
  issues: string[];
  can_retry?: boolean;
  vlm_notes?: string;
}) {
  const { t } = useI18n();
  const [imgFailed, setImgFailed] = useState(false);
  const href = path ? fileUrl(path) : "";
  const isImage = Boolean(path && IMAGE_EXT.test(file || path));

  return (
    <section
      className={`rounded-xl border p-3.5 text-sm ${
        passed ? "border-line bg-card" : "border-warn/50 bg-warn/5"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
              passed ? "bg-accent/15 text-accent" : "bg-warn/15 text-warn"
            }`}
          >
            {passed ? t("Figure QA passed") : t("Figure QA flagged")}
          </span>
          <span className="rounded bg-codebg px-1.5 py-0.5 text-[11px] text-soft">
            {t("Round {n}", { n: round })}
          </span>
          <span className="truncate font-mono text-xs text-ink">{file}</span>
        </div>

        {href && (
          <a
            href={href}
            target="_blank"
            rel="noreferrer"
            className="text-xs text-accent hover:underline"
          >
            {t("Preview figure")}
          </a>
        )}
      </div>

      {isImage && href && !imgFailed && (
        <a href={href} target="_blank" rel="noreferrer" className="mt-2.5 block">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={href}
            alt={file}
            onError={() => setImgFailed(true)}
            className="max-h-48 rounded-lg border border-line bg-white object-contain"
          />
        </a>
      )}

      {issues.length > 0 ? (
        <ul className="mt-2.5 list-disc space-y-1 pl-4 text-xs text-warn">
          {issues.map((issue, i) => (
            <li key={i}>{issue}</li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-xs text-soft">
          {t("No resolution, aspect-ratio, or blank-canvas defects detected.")}
        </p>
      )}

      {!passed && can_retry && (
        <p className="mt-1.5 text-[11px] text-soft">
          {t("Auto-repair requested for the next plotting step.")}
        </p>
      )}

      {vlm_notes && (
        <div className="mt-2.5 rounded-lg border border-line bg-surface p-2 text-xs text-soft">
          <span className="font-medium text-ink">{t("Visual review notes")}: </span>
          {vlm_notes}
        </div>
      )}
    </section>
  );
}
