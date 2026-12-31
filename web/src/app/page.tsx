"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ComponentProps } from "react";
import { useRouter } from "next/navigation";
import { ActivityBar } from "@/components/conversation/activity-bar";
import { Composer } from "@/components/conversation/composer";
import { MessageRail } from "@/components/conversation/message-rail";
import { ReplayBar, replayKind } from "@/components/conversation/replay-bar";
import { RunStyleBanner } from "@/components/conversation/run-style-banner";
import { type SlashCommand } from "@/components/conversation/slash";
import { useWorkspaceBootstrap, useWorkspaceViewRestore } from "@/components/conversation/use-workspace-bootstrap";
import { useWorkspaceLayout } from "@/components/conversation/use-workspace-layout";
import { useWorkspaceReplay } from "@/components/conversation/use-workspace-replay";
import { useWorkspaceTasks } from "@/components/conversation/use-workspace-tasks";
import { WorkspaceHeader, WorkspaceMenuBar, WorkspaceOverlays, WorkspaceRecipesPortal } from "@/components/conversation/workspace-chrome";
import { WorkspaceHomeViews } from "@/components/conversation/workspace-home-views";
import { WorkspaceTurnList } from "@/components/conversation/workspace-turn-list";
import { type BulkAction } from "@/components/history/history";
import { ALL } from "@/components/history/project-switcher";
import { useSavedPrompts } from "@/components/history/saved-prompts";
import { KiloConsent } from "@/components/kilo-consent";
import { PreviewContext } from "@/components/results/file-preview";
import { SessionSidebar } from "@/components/session/session-sidebar";
import { RightColumn } from "@/components/shell/right-column";
import { isTyping } from "@/components/shell/shortcuts";
import {
  cancelTask,
  deleteConversation,
  getConversation,
  rateTask,
  renameConversation,
  replayFileUrl,
  sendFeedback,
  setArchived,
  type AgentEvent,
  type Artifact,
  type ConversationSummary,
  type Mention,
} from "@/lib/api";
import { runningAgents } from "@/lib/activity";
import { artifactGroups } from "@/lib/artifact-groups";
import { tr, useI18n } from "@/lib/i18n";
import { buildPaletteItems } from "@/lib/palette";
import { takePrefill } from "@/lib/prefill";
import { promptStore } from "@/lib/prompt-store";
import { SHORTCUTS_EVENT } from "@/lib/shortcuts";
import { deriveTurnView, secondsOf } from "@/lib/turn-view";
import { isWorkingPicture } from "@/lib/workspace";

const makeDraftScope = () => `draft-${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;

export default function Home() {
  const { t } = useI18n();
  const router = useRouter();
  const setPrompt = promptStore.set;

  const [activeId, setActiveId] = useState<string | null>(null);
  const activeIdRef = useRef<string | null>(null);
  const hadActiveRef = useRef(false);
  useEffect(() => {
    activeIdRef.current = activeId;
    if (typeof window === "undefined" || window.location.pathname !== "/") return;
    const sp = new URLSearchParams(window.location.search);
    if (activeId) {
      hadActiveRef.current = true;
      if (sp.get("c") !== activeId || sp.has("open")) {
        window.history.replaceState(null, "", `/?c=${encodeURIComponent(activeId)}`);
      }
    } else if (hadActiveRef.current && (sp.has("c") || sp.has("open"))) {
      hadActiveRef.current = false;
      window.history.replaceState(null, "", "/");
    }
  }, [activeId]);

  const [homeMode, setHomeMode] = useState<"projects" | "project" | "chat">("projects");
  const [draftScope, setDraftScope] = useState<string>("");
  useEffect(() => setDraftScope((d) => d || makeDraftScope()), []);
  const uploadScope = activeId ?? (draftScope || "draft-starting");

  const [skillFor, setSkillFor] = useState<string | null>(null);
  const [skillDraftMode, setSkillDraftMode] = useState<"classic" | "evolve">("classic");
  const [recipesOpen, setRecipesOpen] = useState(false);
  const [skillNote, setSkillNote] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Mention[]>([]);
  const [menu, setMenu] = useState<{ start: number; query: string; trigger: "@" | "#" | "/" } | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const [help, setHelp] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState<{ section?: string; tab?: string } | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [, setPubVersion] = useState(0);
  const [slashIndex, setSlashIndex] = useState(0);
  const [dropping, setDropping] = useState(false);

  const saved = useSavedPrompts();
  const bootstrap = useWorkspaceBootstrap(activeId);
  const newDraftScope = useCallback(() => makeDraftScope(), []);

  const tasks = useWorkspaceTasks({
    activeId,
    setActiveId,
    activeIdRef,
    projectId: bootstrap.projectId,
    draftScope: draftScope || uploadScope,
    setDraftScope,
    newDraftScope,
    uploadScope,
    picked,
    setPicked,
    input,
    refreshList: bootstrap.refreshList,
    setFormError,
  });

  const layout = useWorkspaceLayout(activeId, homeMode, tasks.turns.length);
  const replayState = useWorkspaceReplay(tasks.turns, activeId, tasks.running);

  useEffect(() => {
    const open = () => setHelp(true);
    window.addEventListener(SHORTCUTS_EVENT, open);
    return () => window.removeEventListener(SHORTCUTS_EVENT, open);
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      const text = takePrefill();
      if (text) {
        setPrompt(text);
        input.current?.focus();
      }
    }, 0);
    return () => clearTimeout(timer);
  }, [setPrompt]);

  const openConversation = async (id: string) => {
    if (id === activeId) return;
    setFormError(null);
    try {
      const c = await getConversation(id);
      tasks.unsub.current?.();
      tasks.setLiveDraft("");
      bootstrap.selectProject(c.project_id || "quick");
      setActiveId(id);
      setHomeMode("chat");
      bootstrap.rememberView("conv", id);
      bootstrap.markRead(id);
      tasks.setTurns(c.tasks);
      layout.setDrawer(null);
      tasks.stick.current = true;
      const r = c.tasks.find((task) => task.status === "running");
      if (r) tasks.attach(r.id, r.events.length, r.events.some((e) => e.type === "answer"));
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  const clearUrlConv = () => {
    if (typeof window === "undefined" || window.location.pathname !== "/") return;
    const sp = new URLSearchParams(window.location.search);
    if (sp.has("c") || sp.has("open")) window.history.replaceState(null, "", "/");
  };

  const newChat = () => {
    tasks.unsub.current?.();
    tasks.setLiveDraft("");
    setActiveId(null);
    clearUrlConv();
    tasks.setTurns([]);
    setFormError(null);
    layout.setDrawer(null);
    setHomeMode("chat");
    bootstrap.rememberView("chat", "1");
  };

  const goToProject = (id: string) => {
    tasks.unsub.current?.();
    tasks.setLiveDraft("");
    setActiveId(null);
    clearUrlConv();
    tasks.setTurns([]);
    setFormError(null);
    layout.setDrawer(null);
    bootstrap.selectProject(id);
    setHomeMode("chat");
    bootstrap.rememberView("chat", "1");
  };

  const goHome = () => {
    tasks.unsub.current?.();
    tasks.setLiveDraft("");
    setActiveId(null);
    clearUrlConv();
    tasks.setTurns([]);
    setFormError(null);
    layout.setDrawer(null);
    setHomeMode("projects");
    bootstrap.rememberView(null, null);
  };

  const viewReady = useWorkspaceViewRestore({
    openConversation,
    goToProject,
    newChat,
    rememberView: bootstrap.rememberView,
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (mod && e.key.toLowerCase() === "b") {
        e.preventDefault();
        layout.toggleLeft();
      } else if (mod && e.key === "\\") {
        e.preventDefault();
        layout.toggleRight();
      } else if (!mod && !isTyping(e.target)) {
        if (e.key === "/") {
          e.preventDefault();
          input.current?.focus();
        } else if (e.key === "?") {
          setHelp(true);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const renameFromSidebar = async (c: ConversationSummary) => {
    const title = window.prompt(tr("Rename this task"), c.title);
    if (!title || !title.trim() || title.trim() === c.title) return;
    try {
      await renameConversation(c.id, title.trim());
      bootstrap.refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  const removeConversation = async (c: ConversationSummary) => {
    if (!window.confirm(tr("Delete “{title}” and all its records?", { title: c.title }))) return;
    try {
      await deleteConversation(c.id);
      if (c.id === activeId) newChat();
      bootstrap.refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  const bulkConversations = async (action: BulkAction, items: ConversationSummary[]) => {
    if (action === "delete") {
      const ok = items.length === 1 ? tr("Delete “{title}” and all its records?", { title: items[0].title }) : tr("Delete {n} tasks and all their records? This cannot be undone.", { n: items.length });
      if (!window.confirm(ok)) return;
    }
    try {
      for (const c of items) {
        if (action === "delete") await deleteConversation(c.id);
        else await setArchived(c.id, action === "archive");
      }
      if (action === "delete" && items.some((c) => c.id === activeId)) newChat();
      bootstrap.refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
      bootstrap.refreshList();
    }
  };

  const forkFrom = (text: string) => {
    if (tasks.running) return;
    newChat();
    const brief = text.replace(/\s+/g, " ").slice(0, 300);
    setPrompt(`${tr("Continuing from the last task's conclusions: {brief}", { brief })}${text.length > 300 ? "…" : ""}\n\n${tr("My new question:")}`);
    setTimeout(() => input.current?.focus(), 0);
  };

  const vote = async (taskId: string, v: "up" | "down" | null) => {
    try {
      const ev = await sendFeedback(taskId, v);
      tasks.patchTurn(taskId, (turn) => ({ ...turn, events: [...turn.events, ev] }));
    } catch {}
  };

  const rate = async (taskId: string, score: number | null, comment: string) => {
    try {
      const r = await rateTask(taskId, score, comment);
      tasks.patchTurn(taskId, (turn) => ({ ...turn, events: [...turn.events, { type: "rating", score: r.rating.score, comment: r.rating.comment }] as AgentEvent[] }));
    } catch {}
  };

  const { allEvents, plan, toolsEvent, tools, knowHow, artifacts, ledger, answerText, lastStatus } = useMemo(() => deriveTurnView(replayState.shownTurns), [replayState.shownTurns]);
  const taskFileGroups = useMemo(() => artifactGroups(replayState.shownTurns, (a) => !isWorkingPicture(a), activeId ?? ""), [replayState.shownTurns, activeId]);
  const roleOfPath = useMemo(() => new Map(taskFileGroups.flatMap((g) => g.artifacts.map((a) => [a.path, a.role] as const))), [taskFileGroups]);
  const roledArtifacts = useMemo(() => artifacts.map((a) => ({ ...a, role: roleOfPath.get(a.path) ?? a.role })), [artifacts, roleOfPath]);
  const shownConvs = useMemo(
    () => (bootstrap.projectId === ALL ? bootstrap.convs : bootstrap.convs.filter((c) => (c.project_id ?? "quick") === bootstrap.projectId)),
    [bootstrap.convs, bootstrap.projectId],
  );
  const activeConv = bootstrap.convs.find((c) => c.id === activeId) ?? null;
  const lastTurn = tasks.turns.length ? tasks.turns[tasks.turns.length - 1] : null;
  const shownSeconds = secondsOf(lastTurn, tasks.running, tasks.elapsed);
  const headStatus = tasks.running ? "running" : lastTurn?.status ?? null;

  const paletteItems = buildPaletteItems({
    t,
    go: (path) => (path === "/settings" ? setSettingsOpen({}) : router.push(path)),
    newChat,
    focusInput: () => input.current?.focus(),
    showLeftColumn: layout.showLeftColumn,
    toggleLeft: layout.toggleLeft,
    toggleRight: layout.toggleRight,
    showHelp: () => setHelp(true),
    review: () => {
      if (lastTurn && !tasks.running) void tasks.review(lastTurn.id);
    },
    projects: bootstrap.projects,
    selectProject: bootstrap.selectProject,
    convs: bootstrap.convs,
    openConversation,
  });

  const sourceOf = useMemo(() => {
    const m = new Map<string, string>();
    for (const turn of tasks.turns) for (const e of turn.events) if (e.type === "observation") for (const a of e.artifacts ?? []) m.set(a.path, `ev-${turn.id}-${e.seq}`);
    return m;
  }, [tasks.turns]);

  const viewSource = (a: Artifact) => {
    const el = document.getElementById(sourceOf.get(a.path) ?? "");
    if (!el) return;
    for (let n: HTMLElement | null = el; n; n = n.parentElement) if (n instanceof HTMLDetailsElement) n.open = true;
    el.querySelector("details")?.setAttribute("open", "");
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1800);
  };

  const reloadConversation = async () => {
    if (!activeId || tasks.running) return;
    try {
      const c = await getConversation(activeId);
      tasks.setTurns(c.tasks);
      bootstrap.refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  const runCommand = (c: SlashCommand) => {
    setPrompt("");
    setSlashIndex(0);
    if (c.id === "plan") tasks.togglePlanMode();
    else if (c.id === "recipe") setRecipesOpen(true);
    else if (c.id === "debate") {
      setPrompt("/debate ");
      input.current?.focus();
    } else if (c.id === "new") newChat();
    else if (c.id === "layout") layout.toggleRight();
    else if (c.id === "help") setHelp(true);
    else if (c.id === "review") {
      const last = [...tasks.turns].reverse().find((turn) => turn.events.some((e) => e.type === "answer"));
      if (last && !tasks.running) tasks.review(last.id);
      else setFormError(tr("There is no answer to review yet"));
    }
  };

  return (
    <PreviewContext.Provider value={(a) => layout.openInPanel(a)}>
      <div className="flex h-full min-h-0 flex-col">
        <WorkspaceMenuBar
          activeId={activeId}
          activeConv={activeConv}
          running={tasks.running}
          turnsLength={tasks.turns.length}
          leftShown={layout.leftShown}
          showRight={layout.showRight}
          panels={layout.panels}
          projects={bootstrap.projects}
          ready={bootstrap.ready}
          connectionText={bootstrap.connection.text}
          health={bootstrap.health}
          convs={bootstrap.convs}
          openConversation={openConversation}
          refreshList={bootstrap.refreshList}
          refreshProjects={bootstrap.refreshProjects}
          newChat={newChat}
          goHome={goHome}
          setPaletteOpen={setPaletteOpen}
          renameFromSidebar={renameFromSidebar}
          setFormError={setFormError}
          toggleReplay={replayState.toggleReplay}
          setShareOpen={setShareOpen}
          setToolsOpen={setToolsOpen}
          toggleLeft={layout.toggleLeft}
          toggleRight={layout.toggleRight}
          toggleSwap={layout.toggleSwap}
          resetColumns={() => {
            layout.setLeftW(264);
            layout.setRightW(440);
          }}
          setPanels={layout.setPanels}
          setHelp={setHelp}
          setSettingsOpen={setSettingsOpen}
        />
        <div className="min-h-0 flex-1">
          <div
            ref={layout.gridRef}
            className={`relative grid h-full grid-cols-1 lg:[grid-template-columns:var(--cols)] ${viewReady ? "" : "invisible"}`}
            style={{ "--cols": layout.gridCols } as ComponentProps<"div">["style"]}
          >
            {layout.leftShown && (
              <div
                role="separator"
                aria-orientation="vertical"
                aria-label={t("Resize the sidebar")}
                onPointerDown={layout.startColumnDrag("left")}
                className="absolute inset-y-0 z-20 hidden w-1.5 cursor-col-resize hover:bg-accent/30 lg:block"
                style={layout.swapped ? { right: layout.leftW - 3 } : { left: layout.leftW - 3 }}
              />
            )}
            {layout.rightVisible && (
              <div
                role="separator"
                aria-orientation="vertical"
                aria-label={t("Resize the side panel")}
                onPointerDown={layout.startColumnDrag("right")}
                className="absolute inset-y-0 z-20 hidden w-1.5 cursor-col-resize hover:bg-accent/30 lg:block"
                style={layout.swapped ? { left: layout.rightW - 3 } : { right: layout.rightW - 3 }}
              />
            )}
            <WorkspaceOverlays
              help={help}
              setHelp={setHelp}
              toolsOpen={toolsOpen}
              setToolsOpen={setToolsOpen}
              activeId={activeId}
              allEvents={allEvents}
              turns={tasks.turns}
              running={tasks.running}
              paletteOpen={paletteOpen}
              setPaletteOpen={setPaletteOpen}
              paletteItems={paletteItems}
              settingsOpen={settingsOpen}
              setSettingsOpen={setSettingsOpen}
              shareOpen={shareOpen}
              setShareOpen={setShareOpen}
              activeConv={activeConv}
              lastTurn={lastTurn}
              artifacts={artifacts}
              setPubVersion={setPubVersion}
              drawer={layout.drawer}
              setDrawer={layout.setDrawer}
              convs={bootstrap.convs}
            />
            <SessionSidebar
              show={layout.leftShown}
              drawer={layout.drawer}
              projectName={bootstrap.projectId === "quick" ? t("Quick task") : bootstrap.projectId === ALL ? t("All recent tasks") : (bootstrap.projects.find((p) => p.id === bootstrap.projectId)?.name ?? "")}
              sessions={shownConvs}
              activeId={activeId}
              onOpen={openConversation}
              onNewChat={newChat}
              onBack={goHome}
              onCollapse={layout.toggleLeft}
              onSwap={layout.toggleSwap}
              onRename={renameFromSidebar}
              onDelete={removeConversation}
              className={layout.swapped ? "lg:order-3" : ""}
              projectNav={bootstrap.projectId !== "quick" && bootstrap.projectId !== ALL ? { id: bootstrap.projectId, name: bootstrap.projects.find((p) => p.id === bootstrap.projectId)?.name ?? "" } : null}
              projects={bootstrap.projects}
              currentProject={bootstrap.projectId}
              onSelectProject={bootstrap.selectProject}
              onChanged={bootstrap.refreshList}
              onOpenSettings={(section) => setSettingsOpen({ section })}
            />
            <main className={`flex min-h-0 flex-col ${layout.swapped ? "lg:order-2" : ""}`}>
              <WorkspaceHeader
                onHome={layout.onHome}
                homeMode={homeMode}
                projectId={bootstrap.projectId}
                projects={bootstrap.projects}
                activeId={activeId}
                activeConv={activeConv}
                turnsLength={tasks.turns.length}
                running={tasks.running}
                shownSeconds={shownSeconds}
                headStatus={headStatus}
                showLeft={layout.showLeft}
                showRight={layout.showRight}
                roledArtifacts={roledArtifacts}
                setDrawer={layout.setDrawer}
                toggleLeft={layout.toggleLeft}
                toggleRight={layout.toggleRight}
                goToProject={goToProject}
                refreshProjects={bootstrap.refreshProjects}
                refreshList={bootstrap.refreshList}
                renameFromSidebar={renameFromSidebar}
                setFormError={setFormError}
                setShareOpen={setShareOpen}
                toggleReplay={replayState.toggleReplay}
                bulkConversations={bulkConversations}
              />
              <div ref={tasks.scroller} onScroll={tasks.onScroll} className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-5 py-6">
                {!layout.onHome && replayState.shownTurns.length > 1 && (
                  <MessageRail
                    turns={replayState.shownTurns}
                    scroller={tasks.scroller}
                    onJump={(id) => {
                      document.getElementById(`turn-${id}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
                    }}
                  />
                )}
                <div className={`mx-auto ${layout.onHome ? "max-w-[1080px] space-y-3" : "max-w-[820px] space-y-6"}`} aria-label={t("Conversation")} role="log">
                  <WorkspaceHomeViews
                    turnsLength={tasks.turns.length}
                    homeMode={homeMode}
                    sending={tasks.sending}
                    projects={bootstrap.projects}
                    convs={bootstrap.convs}
                    projectId={bootstrap.projectId}
                    hello={bootstrap.hello}
                    saved={saved}
                    input={input}
                    setPrompt={setPrompt}
                    setPicked={setPicked}
                    setRecipesOpen={setRecipesOpen}
                    goToProject={goToProject}
                    goHome={goHome}
                    openConversation={openConversation}
                    refreshProjects={bootstrap.refreshProjects}
                    refreshList={bootstrap.refreshList}
                  />
                  <WorkspaceTurnList
                    shownTurns={replayState.shownTurns}
                    liveId={tasks.liveId}
                    running={tasks.running}
                    elapsed={tasks.elapsed}
                    editing={tasks.editing}
                    setEditing={tasks.setEditing}
                    resendEdited={tasks.resendEdited}
                    setPrompt={setPrompt}
                    input={input}
                    review={tasks.review}
                    reviewing={tasks.reviewing}
                    startTask={tasks.startTask}
                    forkFrom={forkFrom}
                    projectId={bootstrap.projectId}
                    vote={vote}
                    rate={rate}
                    roleOfPath={roleOfPath}
                    skillFor={skillFor}
                    setSkillFor={setSkillFor}
                    skillDraftMode={skillDraftMode}
                    setSkillDraftMode={setSkillDraftMode}
                    skillNote={skillNote}
                    setSkillNote={setSkillNote}
                    liveDraft={tasks.liveDraft}
                    checking={tasks.checking}
                    lastStatus={lastStatus}
                    sending={tasks.sending}
                    drafting={tasks.drafting}
                    draft={tasks.draft}
                    setDraft={tasks.setDraft}
                  />
                  <div ref={tasks.bottom} />
                </div>
              </div>
              {replayState.replay && (
                <ReplayBar
                  shown={replayState.replay.shown}
                  total={replayState.replayEvents.length}
                  kind={replayState.replay.shown > 0 ? replayKind(replayState.replayEvents[replayState.replay.shown - 1].type) : ""}
                  playing={replayState.replay.playing}
                  speed={replayState.replay.speed}
                  onToggle={replayState.replayPlay}
                  onStep={replayState.replayStep}
                  onSeek={replayState.replaySeek}
                  onSpeed={replayState.replaySpeed}
                  onExit={replayState.toggleReplay}
                  saveUrl={activeId ? replayFileUrl(activeId) : undefined}
                />
              )}
              <RunStyleBanner conversationId={activeId} refreshKey={tasks.styleTick} />
              <ActivityBar conversationId={activeId} taskRunning={tasks.running} refreshKey={tasks.styleTick + tasks.turns.length} agents={tasks.running ? runningAgents(tasks.turns[tasks.turns.length - 1]?.events ?? []) : []} />
              <KiloConsent onAnswered={() => window.location.reload()} />
              <Composer
                projectId={bootstrap.projectId === ALL ? "quick" : bootstrap.projectId}
                setPrompt={setPrompt}
                input={input}
                picked={picked}
                setPicked={setPicked}
                menu={menu}
                setMenu={setMenu}
                slashIndex={slashIndex}
                setSlashIndex={setSlashIndex}
                runCommand={runCommand}
                recall={tasks.recall}
                setRecall={tasks.setRecall}
                history={tasks.history}
                dropping={dropping}
                setDropping={setDropping}
                attachFiles={tasks.attachFiles}
                uploadScope={uploadScope}
                submit={tasks.submit}
                steerNow={tasks.steerNow}
                running={tasks.running}
                liveId={tasks.liveId}
                cancelTask={cancelTask}
                onSaveSkill={tasks.lastFinished ? () => setSkillFor(tasks.lastFinished!.id) : undefined}
                canSaveSkill={!!tasks.lastFinished}
                replaying={replayState.replay !== null}
                ready={bootstrap.ready}
                offline={bootstrap.offline}
                drafting={tasks.drafting}
                draft={tasks.draft}
                turns={tasks.turns}
                health={bootstrap.health}
                formError={formError}
                plan={plan}
                panels={layout.panels}
                uploads={tasks.uploads}
                dismissUpload={tasks.dismissUpload}
                favourite={{ items: saved.items, toggle: saved.toggle }}
                mode={tasks.mode}
                setTaskMode={tasks.setTaskMode}
                delegation={tasks.delegation}
                pickDelegation={tasks.pickDelegation}
                delegateCount={tasks.delegateCount}
                pickDelegateCount={tasks.pickDelegateCount}
                runStyle={tasks.runStyle}
                setRunStyle={tasks.setRunStyle}
              />
            </main>
            <RightColumn
              visible={layout.rightVisible}
              activeId={activeId}
              artifacts={roledArtifacts}
              artifactGroups={taskFileGroups}
              running={tasks.running}
              ledger={ledger}
              answerText={answerText}
              knowHow={knowHow}
              hasToolsEvent={toolsEvent !== null}
              tools={tools}
              openFiles={layout.openFiles}
              activeTab={layout.panelTab}
              onActiveTab={layout.setPanelTab}
              onOpenArtifact={layout.openInPanel}
              onViewSource={viewSource}
              onDetails={layout.openInPanel}
              onRefresh={activeId && !tasks.running ? reloadConversation : undefined}
              onCloseFile={layout.closePanelFile}
              panels={layout.panels}
              className={layout.swapped ? "lg:order-1" : ""}
            />
          </div>
        </div>
      </div>
      <WorkspaceRecipesPortal open={recipesOpen} onClose={() => setRecipesOpen(false)} startTask={tasks.startTask} />
    </PreviewContext.Provider>
  );
}
