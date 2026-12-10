"use client";

import type { CheckedCounts } from "@/lib/api";
import { checkedParts, KIND_LABEL, type Problem } from "@/lib/checks";
import { useI18n } from "@/lib/i18n";

/** What the app found wrong when it checked a task: a file shorter than the answer says, a cited identifier that does not exist, a
 *  statistic that disagrees with itself, methods the answer does not disclose. Each problem is a line with its kind; under them,
 *  how much was looked at, so a short list is not read as "everything was confirmed". Shown as the task goes (it is being sent
 *  back once to correct it) and under the answer when something is still wrong. */
export function CheckCard({ title, problems, checked, hint }: { title: string; problems: Problem[]; checked?: CheckedCounts; hint?: string }) {
  const { t } = useI18n();
  if (problems.length === 0) return null;
  const looked = checkedParts(checked)
    .map((p) => t(p.key, p.vars))
    .join("; ");
  return (
    <aside role="note" aria-label={title} className="my-3 rounded-lg border border-warn/40 bg-card p-3 text-sm">
      <p className="font-medium text-warn">{title}</p>
      <ul className="mt-2 space-y-1.5">
        {problems.map((p, i) => (
          <li key={`${p.kind}-${i}`} className="flex items-start gap-2">
            <span className="mt-0.5 shrink-0 rounded-full border border-line px-1.5 text-micro text-soft">{t(KIND_LABEL[p.kind])}</span>
            <span className="min-w-0 break-words">
              {p.file && <span className="mr-1.5 font-mono text-xs text-soft">{p.file}</span>}
              {p.text}
            </span>
          </li>
        ))}
      </ul>
      {hint && <p className="mt-2 text-xs text-soft">{hint}</p>}
      {looked && <p className="mt-1 text-xs text-soft">{looked}</p>}
    </aside>
  );
}
