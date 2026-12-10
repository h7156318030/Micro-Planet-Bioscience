import type { ReactNode } from "react";

/** The one card surface of the app: the same radius, border and fill everywhere (UI kit, 2026-11-13). */
export const CARD = "rounded-xl border border-line bg-card";

/** A card with an optional heading row. The heading takes the action on its right (a count, a button). */
export function Card({ title, action, children, className = "" }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`${CARD} p-4 ${className}`}>
      {(title || action) && (
        <header className="mb-3 flex items-center justify-between gap-2">
          {title && <h2 className="text-sm font-medium text-ink">{title}</h2>}
          {action}
        </header>
      )}
      {children}
    </section>
  );
}
