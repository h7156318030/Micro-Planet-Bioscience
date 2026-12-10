import type { Menu } from "@/lib/menus";

/** The tabs of the side panel the View menu can switch (the ids are the layout's panel ids). */
export const VIEW_PANELS: { id: string; label: string }[] = [
  { id: "plan", label: "To-do strip" },
  { id: "results", label: "Files" },
  { id: "sources", label: "Sources" },
  { id: "browser", label: "Browser" },
  { id: "skills", label: "Skills and tools" },
];

export type MenuDeps = {
  /** Turns an English source string into the person's language (for the project names in "Move to …"). */
  t: (key: string) => string;
  /** True when a session is open: the Session menu only exists then. */
  hasSession: boolean;
  running: boolean;
  hasTurns: boolean;
  sessionId: string | null;
  sidebarShown: boolean;
  sidePanelShown: boolean;
  panels: Record<string, boolean>;
  /** The projects a session can be moved to, the current one included (it is left out of the list). */
  projects: { id: string; name: string }[];
  currentProjectId: string;
  auditHref: string | null;
  actions: {
    newTask: () => void;
    newProject: () => void;
    search: () => void;
    rename: () => void;
    moveTo: (projectId: string) => void;
    replay: () => void;
    share: () => void;
    researchVideo: () => void;
    notesAndCompute: () => void;
    toggleSidebar: () => void;
    toggleSidePanel: () => void;
    swapColumns: () => void;
    resetColumns: () => void;
    setPanel: (id: string, on: boolean) => void;
    shortcuts: () => void;
    /** Opens the settings over the workspace, at a section (and a tab). */
    openSettings: (section?: string, tab?: string) => void;
  };
};

/**
 * The workspace's menus: File, Session (only with a session open), View and Help. The Session menu holds what used to crowd the session
 * header. A menu never repeats what the sidebar and the top bar already offer (the files, the library, the settings, the language).
 */
export function buildMenus(d: MenuDeps): Menu[] {
  const a = d.actions;
  const others = d.projects.filter((p) => p.id !== d.currentProjectId).slice(0, 12);
  return [
    {
      id: "file",
      label: "File",
      items: [
        { id: "new-task", label: "New task", run: a.newTask },
        { id: "new-project", label: "New project", run: a.newProject },
        "sep",
        { id: "search", label: "Search tasks and projects", hint: "Ctrl K", run: a.search },
        { id: "pipelines", label: "Pipeline templates", href: "/pipelines" },
      ],
    },
    {
      id: "session",
      label: "Session",
      items: [
        { id: "rename", label: "Rename", hidden: !d.hasSession, run: a.rename },
        ...others.map((p) => ({
          id: `move-${p.id}`,
          label: "Move to",
          text: `${d.t("Move to")}: ${p.name}`,
          hidden: !d.hasSession,
          run: () => a.moveTo(p.id),
        })),
        "sep" as const,
        { id: "notebook", label: "Open as notebook", hidden: !d.hasSession, href: d.sessionId ? `/notebook?c=${encodeURIComponent(d.sessionId)}` : undefined },
        { id: "replay", label: "Replay step by step", hidden: !d.hasSession || !d.hasTurns, disabled: d.running, run: a.replay },
        { id: "video", label: "Make a research film…", hidden: !d.hasSession || !d.hasTurns, disabled: d.running, run: a.researchVideo },
        { id: "share", label: "Share as a web page", hidden: !d.hasSession, disabled: d.running, run: a.share },
        { id: "audit", label: "Export audit zip", hidden: !d.hasSession || !d.auditHref, disabled: d.running, href: d.auditHref ?? undefined },
        "sep" as const,
        { id: "notes", label: "Notes and compute", hidden: !d.hasSession, run: a.notesAndCompute },
      ],
    },
    {
      id: "view",
      label: "View",
      items: [
        { id: "sidebar", label: "Sidebar", hint: "Ctrl B", checked: d.sidebarShown, run: a.toggleSidebar },
        { id: "side-panel", label: "Side panel", hint: "Ctrl \\", checked: d.sidePanelShown, run: a.toggleSidePanel },
        { id: "swap", label: "Swap sidebar and side panel", run: a.swapColumns },
        { id: "reset", label: "Reset column widths", run: a.resetColumns },
        "sep",
        ...VIEW_PANELS.map((p) => ({ id: `panel-${p.id}`, label: p.label, checked: d.panels[p.id] !== false, run: () => a.setPanel(p.id, d.panels[p.id] === false) })),
      ],
    },
    {
      id: "help",
      label: "Help",
      items: [
        { id: "shortcuts", label: "Keyboard shortcuts", hint: "?", run: a.shortcuts },
        { id: "diagnostics", label: "Diagnostics and updates", run: () => a.openSettings("general") },
        { id: "setup", label: "Setup guide", href: "/setup" },
      ],
    },
  ];
}
