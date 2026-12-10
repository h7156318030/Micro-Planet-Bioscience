"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon, type IconName } from "@/components/ui/icon";
import { useI18n } from "@/lib/i18n";
import { parentPage, TASKS } from "@/lib/parent-page";

type Module = { id: string; icon: IconName; label: string; match: (path: string) => boolean; href: (project: string) => string };

/** The same five modules as the left sidebar's list, so a module page can go to another without going back to the workspace first. */
const MODULES: Module[] = [
  { id: "files", icon: "files", label: "Files", match: (p) => p.startsWith("/files") || p.startsWith("/project"), href: (pid) => `/files?project=${encodeURIComponent(pid)}` },
  { id: "library", icon: "papers", label: "Library", match: (p) => p.startsWith("/knowledge") || p.startsWith("/papers") || p.startsWith("/library"), href: () => "/knowledge" },
  { id: "resources", icon: "resources", label: "Resource center", match: (p) => p.startsWith("/skills") || p.startsWith("/apps") || p.startsWith("/local-apps") || p.startsWith("/mounts"), href: () => "/mounts" },
  { id: "schedules", icon: "schedules", label: "Schedules", match: (p) => p.startsWith("/schedules"), href: () => "/schedules" },
  { id: "compute", icon: "compute", label: "Compute", match: (p) => p.startsWith("/pipelines"), href: () => "/settings?section=compute" },
];

/**
 * The bar above the pages that are not the workspace (files, library, resource center, schedules, pipelines…): a way back to the tasks, the
 * five modules as tabs with the current one marked, then Settings and the language switch. The workspace and the settings have their own.
 */
export function WorkspaceBar() {
  const path = usePathname() ?? "/";
  const router = useRouter();
  const { t, lang, setLang } = useI18n();
  const [project, setProject] = useState("quick");

  // The project in the address (?project=…) is kept for the Files tab; the address is read after mount.
  useEffect(() => {
    const timer = setTimeout(() => setProject(new URLSearchParams(window.location.search).get("project") || "quick"), 0);
    return () => clearTimeout(timer);
  }, [path]);

  if (path === "/" || path.startsWith("/settings")) return null;
  return (
    <div className="flex shrink-0 items-center gap-2 border-b border-line bg-panel px-3 py-1.5 text-sm">
      {/* Back goes one level up (a sub-page to the page it hangs under, a module to the tasks); a page with no fixed parent goes one page back. */}
      <button
        type="button"
        onClick={() => {
          const up = parentPage(window.location.pathname, window.location.search);
          if (up) router.push(up);
          else if (window.history.length > 1) router.back();
          else router.push(TASKS);
        }}
        className="flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-soft hover:bg-card hover:text-ink"
        title={t("Back to the previous level")}
        aria-label={t("Back to the previous level")}
      >
        <span aria-hidden="true">‹</span>
        {t("Back")}
      </button>
      <Link href={TASKS} className="flex shrink-0 items-center rounded-md px-2 py-1 text-soft hover:bg-card hover:text-ink">
        {t("Tasks")}
      </Link>
      <span className="h-4 w-px shrink-0 bg-line" aria-hidden="true" />
      <nav aria-label={t("Modules")} className="flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto">
        {MODULES.map((m) => {
          const on = m.match(path);
          return (
            <Link
              key={m.id}
              href={m.href(project)}
              aria-current={on ? "page" : undefined}
              className={`flex shrink-0 items-center gap-1.5 rounded-md px-2.5 py-1 ${on ? "bg-card font-medium text-ink shadow-sm" : "text-soft hover:bg-card hover:text-ink"}`}
            >
              <Icon name={m.icon} size={15} />
              {t(m.label)}
            </Link>
          );
        })}
      </nav>
      <div className="flex shrink-0 items-center gap-1">
        <Link href="/settings" className="rounded-md px-2 py-1 text-soft hover:bg-card hover:text-ink">
          {t("Settings")}
        </Link>
        <button
          type="button"
          onClick={() => setLang(lang === "en" ? "zh" : "en")}
          className="rounded-md px-2 py-1 text-soft hover:bg-card hover:text-ink"
          aria-label={t("Language")}
          title={t("Language")}
        >
          {lang === "en" ? "中文" : "English"}
        </button>
      </div>
    </div>
  );
}
