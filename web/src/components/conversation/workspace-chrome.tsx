"use client";

import type { Dispatch, SetStateAction } from "react";
import { ConversationTools } from "@/components/conversation/conversation-tools";
import { RecipesDialog } from "@/components/conversation/recipes-dialog";
import { SessionMoreMenu } from "@/components/conversation/session-more-menu";
import type { Approval } from "@/components/conversation/plan-draft";
import type { BulkAction } from "@/components/history/history";
import { HomeHeader } from "@/components/home/home-header";
import { ShareDialog } from "@/components/results/share-dialog";
import { SettingsShell } from "@/components/settings/settings-shell";
import { CommandPalette, type PaletteItem } from "@/components/shell/command-palette";
import { GithubChip } from "@/components/shell/github-chip";
import { LanguageSwitch } from "@/components/shell/language-switch";
import type { PanelId } from "@/components/shell/layout-menu";
import { MenuBar } from "@/components/shell/menu-bar";
import { MessagesButton } from "@/components/shell/messages-button";
import { ShortcutHelp } from "@/components/shell/shortcuts";
import { StatusChip } from "@/components/shell/status-chip";
import { TaskNotifier } from "@/components/shell/task-notifier";
import { Icon } from "@/components/ui/icon";
import {
  auditExportUrl,
  createProject,
  moveConversation,
  replayFileUrl,
  setPinned,
  type AgentEvent,
  type Artifact,
  type ConversationSummary,
  type Health,
  type Project,
  type TaskRecord,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { clock, type TaskMode } from "@/lib/workspace";
import { buildMenus } from "@/lib/workspace-menus";

interface WorkspaceMenuBarProps {
  activeId: string | null;
  activeConv: ConversationSummary | null;
  running: boolean;
  turnsLength: number;
  leftShown: boolean;
  showRight: boolean;
  panels: Record<PanelId, boolean>;
  projects: Project[];
  ready: boolean;
  connectionText: string;
  health: Health | null;
  convs: ConversationSummary[];
  openConversation: (id: string) => Promise<void>;
  refreshList: () => Promise<void>;
  refreshProjects: () => Promise<void>;
  newChat: () => void;
  goHome: () => void;
  setPaletteOpen: Dispatch<SetStateAction<boolean>>;
  renameFromSidebar: (c: ConversationSummary) => Promise<void>;
  setFormError: Dispatch<SetStateAction<string | null>>;
  toggleReplay: () => void;
  setShareOpen: Dispatch<SetStateAction<boolean>>;
  setToolsOpen: Dispatch<SetStateAction<boolean>>;
  toggleLeft: () => void;
  toggleRight: () => void;
  toggleSwap: () => void;
  resetColumns: () => void;
  setPanels: Dispatch<SetStateAction<Record<PanelId, boolean>>>;
  setHelp: Dispatch<SetStateAction<boolean>>;
  setSettingsOpen: Dispatch<SetStateAction<{ section?: string; tab?: string } | null>>;
}

export function WorkspaceMenuBar({
  activeId,
  activeConv,
  running,
  turnsLength,
  leftShown,
  showRight,
  panels,
  projects,
  ready,
  connectionText,
  health,
  convs,
  openConversation,
  refreshList,
  refreshProjects,
  newChat,
  goHome,
  setPaletteOpen,
  renameFromSidebar,
  setFormError,
  toggleReplay,
  setShareOpen,
  setToolsOpen,
  toggleLeft,
  toggleRight,
  toggleSwap,
  resetColumns,
  setPanels,
  setHelp,
  setSettingsOpen,
}: WorkspaceMenuBarProps) {
  const { t } = useI18n();

  return (
    <MenuBar
      menus={buildMenus({
        t,
        hasSession: Boolean(activeId && activeConv),
        running,
        hasTurns: turnsLength > 0,
        sessionId: activeId,
        sidebarShown: leftShown,
        sidePanelShown: showRight,
        panels,
        projects: projects.map((p) => ({ id: p.id, name: p.default ? t(p.name) : p.name })),
        currentProjectId: activeConv?.project_id ?? "quick",
        auditHref: activeId ? auditExportUrl(activeId) : null,
        actions: {
          newTask: newChat,
          newProject: goHome,
          search: () => setPaletteOpen(true),
          rename: () => {
            if (activeConv) void renameFromSidebar(activeConv);
          },
          moveTo: async (pid) => {
            if (!activeId) return;
            try {
              await moveConversation(activeId, pid);
              await Promise.all([refreshList(), refreshProjects()]);
            } catch (e) {
              setFormError(e instanceof Error ? e.message : String(e));
            }
          },
          replay: toggleReplay,
          share: () => setShareOpen(true),
          notesAndCompute: () => setToolsOpen(true),
          toggleSidebar: toggleLeft,
          toggleSidePanel: toggleRight,
          swapColumns: toggleSwap,
          resetColumns,
          setPanel: (id, on) => setPanels((p) => ({ ...p, [id]: on })),
          shortcuts: () => setHelp(true),
          openSettings: (section, tab) => setSettingsOpen({ section, tab }),
        },
      })}
      right={
        <>
          <LanguageSwitch />
          <StatusChip ready={ready} text={connectionText} health={health} onOpenRuntime={() => setSettingsOpen({ section: "runtime" })} />
          <GithubChip onOpenUpdates={() => setSettingsOpen({ section: "general", tab: "updates" })} />
          <button type="button" onClick={() => setPaletteOpen(true)} title={t("Search (Ctrl+K)")} aria-label={t("Search")} className="hidden size-8 items-center justify-center rounded-lg text-soft hover:bg-card hover:text-ink sm:inline-flex">
            <Icon name="search" size={16} />
          </button>
          <MessagesButton convs={convs} onOpen={openConversation} onChanged={refreshList} variant="header" />
          <button type="button" onClick={() => setSettingsOpen({})} title={t("Settings")} aria-label={t("Settings")} className="hidden size-8 items-center justify-center rounded-lg text-soft hover:bg-card hover:text-ink sm:inline-flex">
            <Icon name="settings" size={16} />
          </button>
        </>
      }
    />
  );
}

interface WorkspaceHeaderProps {
  onHome: boolean;
  homeMode: "projects" | "project" | "chat";
  projectId: string;
  projects: Project[];
  activeId: string | null;
  activeConv: ConversationSummary | null;
  turnsLength: number;
  running: boolean;
  shownSeconds: number;
  headStatus: string | null;
  showLeft: boolean;
  showRight: boolean;
  roledArtifacts: Artifact[];
  setDrawer: Dispatch<SetStateAction<"left" | "right" | null>>;
  toggleLeft: () => void;
  toggleRight: () => void;
  goToProject: (id: string) => void;
  refreshProjects: () => Promise<void>;
  refreshList: () => Promise<void>;
  renameFromSidebar: (c: ConversationSummary) => Promise<void>;
  setFormError: Dispatch<SetStateAction<string | null>>;
  setShareOpen: Dispatch<SetStateAction<boolean>>;
  toggleReplay: () => void;
  bulkConversations: (action: BulkAction, items: ConversationSummary[]) => Promise<void>;
}

export function WorkspaceHeader({
  onHome,
  homeMode,
  projectId,
  projects,
  activeId,
  activeConv,
  turnsLength,
  running,
  shownSeconds,
  headStatus,
  showLeft,
  showRight,
  roledArtifacts,
  setDrawer,
  toggleLeft,
  toggleRight,
  goToProject,
  refreshProjects,
  refreshList,
  renameFromSidebar,
  setFormError,
  setShareOpen,
  toggleReplay,
  bulkConversations,
}: WorkspaceHeaderProps) {
  const { t } = useI18n();

  const sessionTools = (
    <span className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
      {headStatus && (
        <span
          className={`rounded-full px-2 py-0.5 text-xs ${
            headStatus === "running"
              ? "bg-accent-soft text-accent"
              : headStatus === "done"
                ? "text-soft"
                : "bg-codebg text-warn"
          }`}
        >
          {{ running: t("Running"), done: t("Done"), error: t("Error"), cancelled: t("Stopped"), interrupted: t("Interrupted") }[headStatus] ?? headStatus}
        </span>
      )}
      {(running || shownSeconds > 0) && (
        <span className={`tabular-nums ${running ? "text-accent" : "text-soft"}`} title={running ? t("Elapsed") : t("Time for this task")}>
          {clock(shownSeconds)}
        </span>
      )}
      {activeId && activeConv && (
        <SessionMoreMenu
          items={[
            { id: "rename", label: t("Rename…"), run: () => void renameFromSidebar(activeConv) },
            {
              id: "pin",
              label: activeConv.pinned ? t("Unpin") : t("Pin"),
              run: () => void setPinned(activeConv.id, !activeConv.pinned).then(() => refreshList()).catch((e) => setFormError(e instanceof Error ? e.message : String(e))),
            },
            { id: "share", label: t("Share as a web page"), run: () => setShareOpen(true), hidden: turnsLength === 0, disabled: running, divider: true },
            { id: "replay", label: t("Replay step by step"), run: toggleReplay, hidden: turnsLength === 0, disabled: running },
            { id: "replay-file", label: t("Save the replay as a file"), run: () => window.open(replayFileUrl(activeId), "_blank", "noopener"), hidden: turnsLength === 0, disabled: running },
            { id: "audit", label: t("Export audit zip"), run: () => window.open(auditExportUrl(activeId), "_blank", "noopener"), disabled: running, hidden: turnsLength === 0 },
            { id: "archive", label: t("Archive"), run: () => void bulkConversations("archive", [activeConv]), divider: true },
          ]}
        />
      )}
      <button
        type="button"
        onClick={toggleRight}
        aria-pressed={showRight}
        title={t("Show or hide the side panel (files, sources, skills)")}
        className={`rounded-md border px-2 py-0.5 text-xs ${showRight ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
      >
        {t("Side panel")}
        {roledArtifacts.some((a) => a.role !== "intermediate") && <span className="ml-1 tabular-nums">{roledArtifacts.filter((a) => a.role !== "intermediate").length}</span>}
      </button>
    </span>
  );

  return (
    <>
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-panel px-3 py-2 lg:hidden">
        <button type="button" onClick={() => setDrawer("left")} className="rounded-md border border-line px-2.5 py-1 text-sm">
          ☰ {t("History")}
        </button>
        <span className="flex items-center gap-2 font-serif font-semibold">
          Micro-Planet Bioscience
          {(running || shownSeconds > 0) && (
            <span className={`font-sans text-xs font-normal tabular-nums ${running ? "text-accent" : "text-soft"}`}>{clock(shownSeconds)}</span>
          )}
        </span>
        <button type="button" onClick={() => setDrawer("right")} className="rounded-md border border-line px-2.5 py-1 text-sm">
          {t("Plan & results")}
        </button>
      </div>
      {onHome && (
        <div className="hidden shrink-0 border-b border-line/60 lg:block">
          <HomeHeader
            onCreateProject={async (name) => {
              try {
                const p = await createProject(name);
                await refreshProjects();
                goToProject(p.id);
                return null;
              } catch (e) {
                return e instanceof Error ? e.message : String(e);
              }
            }}
          />
        </div>
      )}
      {!onHome && (
        <header className="hidden flex-wrap items-center gap-3 border-b border-line px-5 py-2.5 text-sm lg:flex">
          <button
            type="button"
            onClick={toggleLeft}
            title={t("Show / hide left column (Ctrl B)")}
            aria-label={t("Show or hide left column")}
            aria-pressed={showLeft}
            className="rounded-md px-1.5 py-0.5 text-soft hover:bg-card hover:text-ink"
          >
            ☰
          </button>
          <span className="min-w-0 flex-1 truncate font-medium">
            {activeId ? (activeConv?.title ?? t("New task")) : homeMode === "project" ? (projects.find((p) => p.id === projectId)?.name ?? t("Quick task")) : t("New task")}
          </span>
          {sessionTools}
        </header>
      )}
    </>
  );
}

interface WorkspaceOverlaysProps {
  help: boolean;
  setHelp: Dispatch<SetStateAction<boolean>>;
  toolsOpen: boolean;
  setToolsOpen: Dispatch<SetStateAction<boolean>>;
  activeId: string | null;
  allEvents: AgentEvent[];
  turns: TaskRecord[];
  running: boolean;
  paletteOpen: boolean;
  setPaletteOpen: Dispatch<SetStateAction<boolean>>;
  paletteItems: PaletteItem[];
  settingsOpen: { section?: string; tab?: string } | null;
  setSettingsOpen: Dispatch<SetStateAction<{ section?: string; tab?: string } | null>>;
  shareOpen: boolean;
  setShareOpen: Dispatch<SetStateAction<boolean>>;
  activeConv: ConversationSummary | null;
  lastTurn: TaskRecord | null;
  artifacts: Artifact[];
  setPubVersion: Dispatch<SetStateAction<number>>;
  drawer: "left" | "right" | null;
  setDrawer: Dispatch<SetStateAction<"left" | "right" | null>>;
  convs: ConversationSummary[];
}

export function WorkspaceOverlays({
  help,
  setHelp,
  toolsOpen,
  setToolsOpen,
  activeId,
  allEvents,
  turns,
  running,
  paletteOpen,
  setPaletteOpen,
  paletteItems,
  settingsOpen,
  setSettingsOpen,
  shareOpen,
  setShareOpen,
  activeConv,
  lastTurn,
  artifacts,
  setPubVersion,
  drawer,
  setDrawer,
  convs,
}: WorkspaceOverlaysProps) {
  return (
    <>
      {help && <ShortcutHelp onClose={() => setHelp(false)} />}
      {toolsOpen && activeId && (
        <ConversationTools conversationId={activeId} events={allEvents} turns={turns} running={running} onClose={() => setToolsOpen(false)} />
      )}
      {paletteOpen && <CommandPalette items={paletteItems} onClose={() => setPaletteOpen(false)} />}
      {settingsOpen && <SettingsShell embedded initialSection={settingsOpen.section ?? "models"} initialTab={settingsOpen.tab} onClose={() => setSettingsOpen(null)} />}
      {shareOpen && activeConv && (
        <ShareDialog
          title={activeConv.title}
          taskId={lastTurn?.id ?? ""}
          artifacts={artifacts}
          onClose={() => setShareOpen(false)}
          onPublished={() => setPubVersion((v) => v + 1)}
        />
      )}
      {drawer && <div className="fixed inset-0 z-20 bg-black/30 lg:hidden" onClick={() => setDrawer(null)} />}
      <TaskNotifier convs={convs} activeId={activeId} />
    </>
  );
}

interface WorkspaceRecipesPortalProps {
  open: boolean;
  onClose: () => void;
  startTask: (raw: string, approval?: Approval, taskMode?: TaskMode) => Promise<void>;
}

export function WorkspaceRecipesPortal({ open, onClose, startTask }: WorkspaceRecipesPortalProps) {
  if (!open) return null;
  return <RecipesDialog onClose={onClose} onRunPrompt={(p) => startTask(p)} />;
}
