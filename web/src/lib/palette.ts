import type { PaletteItem } from "@/components/shell/command-palette";
import type { ConversationSummary, Project } from "@/lib/api";
import type { Translate } from "@/lib/i18n";

/** The page's actions that the command palette (Ctrl+K, U7) can run. The page passes them in; the list is built here (N4). */
export type PaletteDeps = {
  t: Translate;
  go: (path: string) => void;
  newChat: () => void;
  focusInput: () => void;
  showLeftColumn: () => void;
  toggleLeft: () => void;
  toggleRight: () => void;
  showHelp: () => void;
  review: () => void;
  projects: Project[];
  selectProject: (id: string) => void;
  convs: ConversationSummary[];
  openConversation: (id: string) => Promise<void> | void;
};

/** U7: the command palette's items. Labels are shown as they are; `keywords` are searched too. */
export function buildPaletteItems(d: PaletteDeps): PaletteItem[] {
  const { t } = d;
  const items: PaletteItem[] = [
    { id: "cmd-new", label: t("New task"), hint: t("Command"), keywords: "new chat start", run: () => { d.newChat(); setTimeout(d.focusInput, 0); } },
    { id: "cmd-search", label: t("Search history"), hint: t("Command"), keywords: "find tasks sessions", run: d.showLeftColumn },
    { id: "cmd-review", label: t("Review the current task"), hint: t("Command"), keywords: "check review", run: d.review },
    { id: "cmd-left", label: t("Show or hide left column"), hint: "Ctrl B", keywords: "sidebar", run: d.toggleLeft },
    { id: "cmd-right", label: t("Show or hide right column"), hint: "Ctrl \\", keywords: "panel drawer", run: d.toggleRight },
    { id: "cmd-help", label: t("Keyboard shortcuts"), hint: "?", keywords: "help keys", run: d.showHelp },
    { id: "cmd-settings", label: t("Open settings"), hint: t("Page"), keywords: "preferences models", run: () => d.go("/settings") },
    { id: "cmd-skills", label: t("Capabilities"), hint: t("Page"), keywords: "skills resources tools", run: () => d.go("/skills?cat=capabilities") },
    { id: "cmd-knowledge", label: t("Library"), hint: t("Page"), keywords: "papers knowledge literature", run: () => d.go("/knowledge") },
    { id: "cmd-pipelines", label: t("Pipelines"), hint: t("Page"), run: () => d.go("/pipelines") },
    { id: "cmd-schedules", label: t("Schedules"), hint: t("Page"), keywords: "automation recurring", run: () => d.go("/schedules") },
    ...d.projects.map((p) => ({
      id: `project-${p.id}`,
      label: `${t("Switch to project")}: ${p.default ? t(p.name) : p.name}`,
      hint: t("Project"),
      keywords: "project",
      run: () => d.selectProject(p.id),
    })),
    ...d.convs.slice(0, 300).map((c) => ({
      id: `task-${c.id}`,
      label: c.title,
      hint: t(d.projects.find((p) => p.id === (c.project_id ?? "quick"))?.name ?? "Quick task"),
      keywords: "task conversation",
      run: () => {
        void d.openConversation(c.id);
      },
    })),
  ];
  // A7 (AIPOCH's search): the list is shown in groups, so a long list of tasks does not bury the commands.
  const groupOf = (it: PaletteItem): string => {
    if (it.id.startsWith("task-")) return t("Tasks");
    if (it.id.startsWith("project-")) return t("Projects");
    if (PAGE_IDS.has(it.id)) return t("Pages");
    return t("Commands");
  };
  return items.map((it) => ({ ...it, group: groupOf(it) }));
}

/** The palette items that open a page (shown under "Pages"). */
const PAGE_IDS = new Set(["cmd-settings", "cmd-skills", "cmd-knowledge", "cmd-pipelines", "cmd-schedules"]);
