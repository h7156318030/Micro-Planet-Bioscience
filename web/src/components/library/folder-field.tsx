"use client";

import { useState } from "react";
import { pickFolder } from "@/lib/api";
import { btnSmall, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** A box for a folder path with a "Browse…" button that opens the system folder dialog (on this computer), so the path need not be typed. The path can still be typed or pasted. */
export function FolderField({
  id,
  value,
  onChange,
  placeholder,
  ariaLabel,
  className = "",
  required = false,
  autoFocus = false,
  small = false,
}: {
  id?: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  ariaLabel?: string;
  className?: string;
  required?: boolean;
  autoFocus?: boolean;
  small?: boolean;
}) {
  const { t } = useI18n();
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const browse = () => {
    setAsking(true);
    setProblem(null);
    pickFolder(value, t("Choose a folder"))
      .then((r) => {
        if (r.path) onChange(r.path);
      })
      .catch((e) => setProblem(e instanceof Error ? e.message : String(e)))
      .finally(() => setAsking(false));
  };
  return (
    <div className={`min-w-0 ${className}`}>
      <div className="flex min-w-0 gap-1.5">
        <input
          id={id}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          aria-label={ariaLabel}
          required={required}
          autoFocus={autoFocus}
          spellCheck={false}
          className={small ? "min-w-0 flex-1 rounded-md border border-line bg-paper px-2 py-1 font-mono text-xs text-ink" : `${inputCls} min-w-0 flex-1 font-mono text-xs`}
        />
        <button type="button" onClick={browse} disabled={asking} className={`${btnSmall} shrink-0`} title={t("Choose a folder with the system dialog")}>
          {asking ? t("Choosing…") : t("Browse…")}
        </button>
      </div>
      {problem && <p className="mt-1 text-xs text-warn">{problem}</p>}
    </div>
  );
}
