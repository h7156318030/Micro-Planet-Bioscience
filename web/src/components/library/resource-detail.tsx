"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Markdown } from "@/components/ui/markdown";
import { StatsLine } from "@/components/library/stats-line";
import { getMountDetail, putMount, type MountDetail, type MountKind } from "@/lib/api";
import { setPrefill } from "@/lib/prefill";
import { useI18n } from "@/lib/i18n";
import { skillDescription, skillTitle } from "@/lib/messages/skills-zh";

/** The first words of a task that uses one resource, by kind. */
export function promptFor(kind: MountKind, title: string, t: (k: string, v?: Record<string, string | number>) => string): string {
  const key = {
    skill: "Use the skill “{title}” to complete this:",
    connector: "Look this up in the database “{title}”:",
    mcp: "Use the tools of the connection “{title}” to:",
    dataset: "Analyse the dataset “{title}” to:",
    tool: "Use the tools of the group “{title}” to:",
    app: "Open the program “{title}” and:",
  }[kind];
  return t(key, { title });
}

/** Use a resource: mount it on the project when it is not yet, then open a new task whose first words say to use it. */
export async function startTaskWith(kind: MountKind, id: string, prompt: string, projectId: string, mounted: boolean, push: (href: string) => void) {
  if (!mounted) {
    try {
      await putMount({ kind, ref: id, project_id: projectId, mounted: true });
    } catch {
      // the agent mounts a resource it is asked to use anyway; the task can still start
    }
  }
  setPrefill(prompt);
  push("/");
}

/**
 * The detail of one resource, in a panel at the side of the list: what it is, what is in it (a group's tools, an MCP connection's tools), its long text (a skill's steps), its track
 * record, and the button that starts a task with it. `actions` adds what only some kinds have (a skill of the person's own can be edited).
 */
export function ResourceDetail({
  kind,
  id,
  projectId,
  onClose,
  actions,
}: {
  kind: MountKind;
  id: string;
  projectId: string;
  onClose: () => void;
  actions?: (d: MountDetail, close: () => void) => ReactNode;
}) {
  const { lang, t } = useI18n();
  const router = useRouter();
  const [d, setD] = useState<MountDetail | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let alive = true;
    setD(null);
    setError("");
    getMountDetail(kind, id, projectId)
      .then((r) => alive && setD(r))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, [kind, id, projectId]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/30" onClick={onClose}>
      <aside role="dialog" aria-label={d?.title ?? t("Details")} onClick={(e) => e.stopPropagation()} className="flex h-full w-full max-w-xl flex-col border-l border-line bg-paper shadow-xl">
        <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
          <div className="min-w-0">
            <h2 className="truncate font-serif text-xl font-semibold">{d ? (d.kind === "skill" ? skillTitle(d.id, d.title, lang) : t(d.title)) : "…"}</h2>
            {d && (
              <p className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-soft">
                {d.category && <span className="rounded bg-codebg px-1.5 py-px">{t(d.category)}</span>}
                {d.source && <span className="rounded bg-codebg px-1.5 py-px">{d.source === "builtin" ? t("Built-in") : d.source === "mine" ? t("Mine") : t(d.source)}</span>}
                <span className="rounded bg-codebg px-1.5 py-px">{d.mounted ? t("Mounted on this project") : t("Not mounted")}</span>
                <span className="rounded bg-codebg px-1.5 py-px">{d.base ? t("Base") : t("Extension")}</span>
              </p>
            )}
          </div>
          <button type="button" onClick={onClose} aria-label={t("Close")} className="shrink-0 rounded-md px-2 py-1 text-soft hover:bg-card hover:text-ink">
            ✕
          </button>
        </div>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4 text-sm">
          {error && <p className="rounded-lg border border-warn/50 bg-card p-3 text-warn">{error}</p>}
          {!d && !error && <p className="text-soft">{t("Loading…")}</p>}
          {d && (
            <>
              {d.description && <p className="text-ink-2">{d.kind === "skill" ? skillDescription(d.id, d.description, lang) : t(d.description)}</p>}
              <p className="text-xs text-soft">
                <StatsLine stats={d.stats} />
              </p>
              {d.fields.length > 0 && (
                <dl className="grid gap-3 rounded-xl border border-line bg-card p-3 sm:grid-cols-2">
                  {d.fields.map((f) => (
                    <div key={f.label} className="min-w-0">
                      <dt className="text-xs text-soft">{t(f.label)}</dt>
                      <dd className="break-words">{t(f.value)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {(d.items.length > 0 || d.items_note) && (
                <section>
                  <h3 className="mb-1 text-xs font-medium text-soft">
                    {d.kind === "mcp" ? t("Tools this connection offers") : d.kind === "connector" ? t("Functions of this database") : t("What is in it")} {d.items.length > 0 && <span>({d.items.length})</span>}
                  </h3>
                  {d.items_note && <p className="text-xs text-soft">{t(d.items_note)}</p>}
                  <ul className="max-h-72 divide-y divide-line overflow-y-auto rounded-xl border border-line bg-card">
                    {d.items.map((i) => (
                      <li key={i.name} className="px-3 py-2">
                        <p className="break-all font-mono text-xs">{i.name}</p>
                        {i.text && <p className="text-xs text-soft">{i.text}</p>}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {d.body && (
                <section className="md rounded-xl border border-line bg-card p-4">
                  <Markdown>{d.body}</Markdown>
                </section>
              )}
            </>
          )}
        </div>
        {d && (
          <div className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setBusy(true);
                void startTaskWith(d.kind, d.id, promptFor(d.kind, d.title, t), projectId, d.mounted, router.push);
              }}
              className="rounded-lg bg-accent px-4 py-2 text-sm text-white disabled:opacity-50 dark:text-black"
              title={t("Opens a new task that starts with a request to use it")}
            >
              {t("Use")}
            </button>
            {actions?.(d, onClose)}
          </div>
        )}
      </aside>
    </div>
  );
}
