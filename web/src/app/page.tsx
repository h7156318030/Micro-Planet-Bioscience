"use client";

import { ConversationTools } from "@/components/conversation/conversation-tools";
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentProps, type PointerEvent as ReactPointerEvent } from "react";
import { ActionIcon, CopyButton, EventView, ProcessGroup } from "@/components/conversation/events";
import { ReplayBar, replayKind } from "@/components/conversation/replay-bar";
import { MessageRail } from "@/components/conversation/message-rail";
import { nextDelay, visibleTurns } from "@/lib/replay";
import { LiveDraft, StepCards } from "@/components/conversation/steps";
import { SkillDraftDialog } from "@/components/conversation/skill-draft";
import { SkillSuggestionBar } from "@/components/conversation/skill-suggestion-bar";
import { RecipesDialog } from "@/components/conversation/recipes-dialog";
import { MissingPackBanner } from "@/components/conversation/missing-pack-banner";
import { RightColumn } from "@/components/shell/right-column";
import { TaskNotifier } from "@/components/shell/task-notifier";
import { Composer } from "@/components/conversation/composer";
import { KiloConsent } from "@/components/kilo-consent";
import { RunStyleBanner } from "@/components/conversation/run-style-banner";
import { ActivityBar } from "@/components/conversation/activity-bar";
import { runningAgents } from "@/lib/activity";
import { ONCE, styleRequest, type RunStyle } from "@/lib/run-style";
import { PreviewContext } from "@/components/results/file-preview";
import { Gallery } from "@/components/results/gallery";
import { SavedPrompts, useSavedPrompts } from "@/components/history/saved-prompts";
import { ShortcutHelp, isTyping } from "@/components/shell/shortcuts";
import { CommandPalette } from "@/components/shell/command-palette";
import { useRouter } from "next/navigation";
import { SHORTCUTS_EVENT } from "@/lib/shortcuts";
import { type BulkAction } from "@/components/history/history";
import { takePrefill } from "@/lib/prefill";
import { ProjectsHome } from "@/components/home/projects-home";
import { ProjectPage } from "@/components/home/project-page";
import { HomeHeader } from "@/components/home/home-header";
import type { UploadingFile } from "@/components/conversation/attachment-cards";
import { SessionSidebar } from "@/components/session/session-sidebar";
import { tr, useI18n } from "@/lib/i18n";
import { DEFAULT_PANELS, readPanels, type PanelId } from "@/components/shell/layout-menu";
import { artifactGroups } from "@/lib/artifact-groups";
import { isWorkingPicture } from "@/lib/workspace";
import { MenuBar } from "@/components/shell/menu-bar";
import { LanguageSwitch } from "@/components/shell/language-switch";
import { StatusChip } from "@/components/shell/status-chip";
import { GithubChip } from "@/components/shell/github-chip";
import { SettingsShell } from "@/components/settings/settings-shell";
import { MessagesButton } from "@/components/shell/messages-button";
import { buildMenus } from "@/lib/workspace-menus";
import { Icon } from "@/components/ui/icon";
import { ALL } from "@/components/history/project-switcher";
import { ShareDialog } from "@/components/results/share-dialog";
import { ResearchVideoDialog } from "@/components/conversation/research-video-dialog";
import { useFilms } from "@/components/conversation/use-films";
import { activeFilm } from "@/lib/research-video";
import { SessionMoreMenu } from "@/components/conversation/session-more-menu";
import { callDetail, callSummary } from "@/components/library/compute-panel";
import { relativeTime } from "@/lib/time";
import { buildLedger } from "@/lib/citations";
import { promptHistory, type SlashCommand } from "@/components/conversation/slash";
import { promptStore } from "@/lib/prompt-store";
import { buildPaletteItems } from "@/lib/palette";
import { deriveTurnView, ratingOf, secondsOf, voteOf } from "@/lib/turn-view";
import { observationTexts } from "@/lib/trace";
import { useReview } from "@/lib/use-review";
import { PlanDraft, type Approval, type Draft } from "@/components/conversation/plan-draft";
import { FollowUps } from "@/components/conversation/followups";
import { AskChoices } from "@/components/conversation/askchoices";
import { PermissionCard } from "@/components/conversation/permission-card";
import {
  cancelTask,
  truncateTask,
  steerTask,
  createTask,
  setRunStyle as saveRunStyle,
  searchSessions,
  type SearchHit,
  createProject,
  deleteConversation,
  listProjects,
  moveConversation,
  type Project,
  uploadFile,
  draftPlan,
  getConversation,
  getHealth,
  listConversations,
  renameConversation,
  setArchived,
  setPinned,
  setUnread,
  subscribe,
  taskStillKnown,
  sendFeedback,
  rateTask,
  getProjectSettings,
  type AgentEvent,
  suggestTask,
  type Artifact,
  type ConversationSummary,
  type Health,
  type Mention,
  type TaskRecord,
  auditExportUrl,
  replayFileUrl,
  extractWorldModel,
  applyWorldModel,
} from "@/lib/api";

import {
  STATE_LABEL,
  mediaOf,
  groupEvents,
  REVISE_PROMPT,
  HIDDEN,
  isReminder,
  isTaskMode,
  isDelegation,
  greeting,
  clock,
  type TaskMode,
  type Delegation,
} from "@/lib/workspace";

export default function Home() {
  const { t } = useI18n();
  const router = useRouter();
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState(false);
  const [convs, setConvs] = useState<ConversationSummary[]>([]);
  const [search, setSearch] = useState("");
  const [sidebarView, setSidebarView] = useState<"project" | "time">("project");  // sessions grouped under their projects (as Claude Science), or by day
  const [hits, setHits] = useState<SearchHit[] | null>(null);  // sessions matching the search text, across every project
  useEffect(() => {
    try {
      const v = localStorage.getItem("sidebarView");
      if (v === "time" || v === "project") setSidebarView(v);
    } catch {}
  }, []);
  const [activeId, setActiveId] = useState<string | null>(null);
  const activeIdRef = useRef<string | null>(null); // the open session as a stream that ends later sees it
  useEffect(() => {
    activeIdRef.current = activeId;
  }, [activeId]);
  // The home views when no session is open: the list of projects, one project's sessions, or a new task (the greeting).
  const [homeMode, setHomeMode] = useState<"projects" | "project" | "chat">("projects");
  // Uploads belong to the conversation they were made in. A chat not started yet keeps its files under a draft id, which moves to the
  // conversation when the first task is sent; the next new chat gets a fresh draft id.
  const newDraftScope = () => `draft-${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;  // called in the browser only
  const [draftScope, setDraftScope] = useState<string>("");
  useEffect(() => setDraftScope((d) => d || newDraftScope()), []);  // the id is made on the page, never during the server's pre-render
  const uploadScope = activeId ?? (draftScope || "draft-starting");
  const [turns, setTurns] = useState<TaskRecord[]>([]);
  const setPrompt = promptStore.set;  // the question box keeps its text in its own store, so typing does not re-render the page (lib/prompt-store.ts)
  const [liveDraft, setLiveDraft] = useState("");
  const [checking, setChecking] = useState(false); // the source check sent the answer back to the model: the old draft stays up until the revision streams in
  const [skillFor, setSkillFor] = useState<string | null>(null);  // the finished task whose method is being saved as a skill
  const [skillDraftMode, setSkillDraftMode] = useState<"classic" | "evolve">("classic");
  const [recipesOpen, setRecipesOpen] = useState(false);
  const [skillNote, setSkillNote] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Mention[]>([]);
  const [menu, setMenu] = useState<{ start: number; query: string; trigger: "@" | "#" | "/" } | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const [drawer, setDrawer] = useState<"left" | "right" | null>(null);
  const [mode, setMode] = useState<TaskMode>("plan");
  const [delegation, setDelegation] = useState<Delegation>("auto");
  const [delegateCount, setDelegateCount] = useState<number | null>(null);  // null: the count set in Settings
  const [runStyle, setRunStyle] = useState<RunStyle>(ONCE);  // goal or loop for the next message only (lib/run-style.ts)
  const [styleTick, setStyleTick] = useState(0);  // read the banner again when a goal or a loop has just been set
  const planMode = mode === "plan";
  const [draft, setDraft] = useState<Draft | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [sending, setSending] = useState<string | null>(null); // the message just sent, on screen before the server has taken it
  const [showRight, setShowRight] = useState(false); // the right panel is closed until asked for (the header button, or a file that is opened); the choice is remembered
  const [toolsOpen, setToolsOpen] = useState(false);
  // Earlier turns of a conversation fold into one row at the top; the latest turn is always shown. `earlier` is how many of the folded ones were opened: the
  // button opens the one message before the first shown (and goes to it); "show all" opens the rest and stays where the reader was.
  const [earlier, setEarlier] = useState(0);
  const revealTo = useRef<string | null>(null); // the turn to bring into view once the opened ones are drawn
  useEffect(() => {
    setEarlier(0);
  }, [activeId]);
  useEffect(() => {
    const id = revealTo.current;
    if (!id) return;
    revealTo.current = null;
    document.getElementById(`turn-${id}`)?.scrollIntoView({ block: "start" });
  }, [earlier]); // notes, jobs and compute of this conversation (moved out of the right column)
  const [showLeft, setShowLeft] = useState(true);
  const [help, setHelp] = useState(false);
  // The settings sheet laid over the workspace (null: closed; `section` and `tab` say where it opens).
  const [settingsOpen, setSettingsOpen] = useState<{ section?: string; tab?: string } | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);  // U7: Ctrl+K
  const searchBox = useRef<HTMLInputElement>(null);
  const [shareOpen, setShareOpen] = useState(false);
  const [videoOpen, setVideoOpen] = useState(false); // the research short film dialog
  const films = useFilms(activeId); // the films of this session: made in the background, so they go on while the dialog is closed
  const [panels, setPanels] = useState<Record<PanelId, boolean>>(() => ({ ...DEFAULT_PANELS }));
  useEffect(() => {
    const t = setTimeout(() => setPanels(readPanels()), 0);
    return () => clearTimeout(t);
  }, []);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("quick");
  useEffect(() => {
    const q = search.trim();
    if (q.length < 2) {
      setHits(null);
      return;
    }
    let current = true;  // a slow answer to an older question must not replace the newer one
    const timer = setTimeout(() => {
      // Project view searches every project; the day view searches the current one.
      searchSessions(q, sidebarView === "project" ? undefined : projectId === ALL ? undefined : projectId)
        .then((r) => current && setHits(r.results))
        .catch(() => current && setHits([]));
    }, 250);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [search, sidebarView, projectId]);
  const [pubVersion, setPubVersion] = useState(0);
  const saved = useSavedPrompts();
  const [hello, setHello] = useState("Hello");
  useEffect(() => {
    const t = setTimeout(() => setHello(greeting()), 0);
    return () => clearTimeout(t);
  }, []);
  // The result files opened in the side panel (each its own closable tab, several at once), and which tab of the panel is in front. They belong to the open conversation.
  const [openFiles, setOpenFiles] = useState<Artifact[]>([]);
  const [panelTab, setPanelTab] = useState<string>("files");
  const openInPanel = (a: Artifact) => {
    setOpenFiles((prev) => (prev.some((f) => f.path === a.path) ? prev : [...prev, a]));
    setPanelTab("file:" + a.path);
    setShowRight(true);
    if (typeof window !== "undefined" && window.matchMedia("(max-width: 1023px)").matches) setDrawer("right");
  };
  const closePanelFile = (path: string) => {
    setOpenFiles((prev) => prev.filter((f) => f.path !== path));
    setPanelTab((cur) => (cur === "file:" + path ? "files" : cur));
  };
  useEffect(() => {
    setOpenFiles([]);
    setPanelTab("files");
  }, [activeId]);
  const rightVisible = Boolean(activeId) && (showRight || openFiles.length > 0); // a file opened from the list shows the panel even when it was hidden
  // The home (the project list) has no side columns, as in AIPOCH; the left column returns once a project or session is open.
  const onHome = homeMode === "projects" && !activeId && turns.length === 0;
  const leftShown = showLeft && !onHome;

  // The three columns: the sidebar and the side panel can be resized by dragging their edges, and swapped with each other.
  const [leftW, setLeftW] = useState(264);
  const [rightW, setRightW] = useState(440);
  const [swapped, setSwapped] = useState(false);
  const gridRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    try {
      const l = Number(localStorage.getItem("layout.leftW"));
      const r = Number(localStorage.getItem("layout.rightW"));
      if (l) setLeftW(Math.min(640, Math.max(180, l)));
      if (r) setRightW(Math.min(1000, Math.max(240, r)));
      setSwapped(localStorage.getItem("layout.swapped") === "1");
    } catch {}
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem("layout.leftW", String(leftW));
      localStorage.setItem("layout.rightW", String(rightW));
      localStorage.setItem("layout.swapped", swapped ? "1" : "0");
    } catch {}
  }, [leftW, rightW, swapped]);
  const startColumnDrag = (which: "left" | "right") => (event: ReactPointerEvent) => {
    event.preventDefault();
    const box = gridRef.current?.getBoundingClientRect();
    if (!box) return;
    const onMove = (e: PointerEvent) => {
      if (which === "left") setLeftW(Math.min(640, Math.max(180, swapped ? box.right - e.clientX : e.clientX - box.left)));
      else setRightW(Math.min(1000, Math.max(240, swapped ? e.clientX - box.left : box.right - e.clientX)));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };
  const toggleSwap = () => setSwapped((s) => !s);
  const leftTrack = leftShown ? `${leftW}px` : "";
  const rightTrack = rightVisible ? `${rightW}px` : "";
  const gridCols = (swapped ? [rightTrack, "minmax(0,1fr)", leftTrack] : [leftTrack, "minmax(0,1fr)", rightTrack]).filter(Boolean).join(" ");
  const [slashIndex, setSlashIndex] = useState(0);
  const [recall, setRecall] = useState<number | null>(null);
  const [driveVersion, setDriveVersion] = useState(0);
  const [dropping, setDropping] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const unsub = useRef<(() => void) | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  // the task running in the conversation on screen; other conversations may be running in the background
  const liveId = useMemo(() => turns.find((t) => t.status === "running")?.id ?? null, [turns]);
  const running = liveId !== null;
  // the conversation's last task that finished (the one the ＋ menu saves as a skill)
  const lastFinished = useMemo(() => [...turns].reverse().find((t) => t.status === "done" && t.events.some((e) => e.type === "answer")) ?? null, [turns]);
  // the same value for code that runs after an await (a closure keeps the value it was made with)
  const liveRef = useRef<string | null>(null);
  liveRef.current = liveId;

  useEffect(() => {
    if (!running) return;
    const t0 = Date.now();
    const tick = setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 1000);
    const first = setTimeout(() => setElapsed(0), 0);
    return () => {
      clearInterval(tick);
      clearTimeout(first);
    };
  }, [running]);

  useEffect(() => {
    const t = setTimeout(() => {
      try {
        setShowRight(localStorage.getItem("showRight") === "1");
        setShowLeft(localStorage.getItem("showLeft") !== "0");
      } catch {}
    }, 0);
    return () => clearTimeout(t);
  }, []);
  const toggleRight = () =>
    setShowRight((v) => {
      try {
        localStorage.setItem("showRight", v ? "0" : "1");
      } catch {}
      return !v;
    });

  useEffect(() => {
    const open = () => setHelp(true);
    window.addEventListener(SHORTCUTS_EVENT, open);
    return () => window.removeEventListener(SHORTCUTS_EVENT, open);
  }, []);

  // Another page (skills, resources, pipelines) may have left a question for the input.
  useEffect(() => {
    const t = setTimeout(() => {
      const text = takePrefill();
      if (text) {
        setPrompt(text);
        input.current?.focus();
      }
    }, 0);
    return () => clearTimeout(t);
  }, []);

  const toggleLeft = () =>
    setShowLeft((v) => {
      try {
        localStorage.setItem("showLeft", v ? "0" : "1");
      } catch {}
      return !v;
    });

  const refreshProjects = useCallback(async () => {
    try {
      setProjects(await listProjects());
    } catch {}
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      try {
        setProjectId(localStorage.getItem("project") ?? "quick");
      } catch {}
      refreshProjects();
    }, 0);
    return () => clearTimeout(t);
  }, [refreshProjects]);

  // A remembered project can be gone (deleted elsewhere): fall back to the default instead of showing nothing.
  useEffect(() => {
    if (!projects.length || projectId === ALL || projects.some((p) => p.id === projectId)) return;
    const t = setTimeout(() => {
      setProjectId("quick");
      try {
        localStorage.setItem("project", "quick");
      } catch {}
    }, 0);
    return () => clearTimeout(t);
  }, [projects, projectId]);

  /** Remembers the open view (a conversation or a project page) so a reload comes back to it. */
  const rememberView = (kind: "conv" | "project" | "chat" | null, id: string | null) => {
    try {
      // Only one view is remembered at a time: the home (kind null) clears all of them, so a reload there stays on the home.
      localStorage.removeItem("view.conv");
      localStorage.removeItem("view.project");
      localStorage.removeItem("view.chat");
      if (kind && id) localStorage.setItem(`view.${kind}`, id);
    } catch {}
  };

  // Once, on load: reopen the conversation or project page that was open before the reload. Until then the page is hidden,
  // so the home does not flash first.
  const restoredView = useRef(false);
  const [viewReady, setViewReady] = useState(false);
  useEffect(() => {
    if (restoredView.current) return;
    restoredView.current = true;
    const safety = setTimeout(() => setViewReady(true), 3000);
    let conv: string | null = null;
    let proj: string | null = null;
    let chat: string | null = null;
    // The app opens on its home (the page that chooses a project). The last view is brought back only on a reload of a window that was already open on this backend:
    // a new window or tab, and the first page after the backend was started again, begin at the home.
    const wantTask = new URLSearchParams(window.location.search).get("task") === "1"; // read before the address is tidied
    const wantOpen = new URLSearchParams(window.location.search).has("open"); // a link to one session: the last view must not replace it
    let reload = false;
    try {
      reload = sessionStorage.getItem("workspace.tab") === "1";
      sessionStorage.setItem("workspace.tab", "1");
      conv = localStorage.getItem("view.conv");
      proj = localStorage.getItem("view.project");
      chat = localStorage.getItem("view.chat");
    } catch {}
    const restore = () => {
      if (conv) {
        const id = conv;
        void getConversation(id)
          .then(() => openConversation(id))
          .catch(() => rememberView(null, null))
          .finally(() => {
            clearTimeout(safety);
            setViewReady(true);
          });
      } else if (proj) {
        const id = proj;
        setTimeout(() => {
          goToProject(id);
          clearTimeout(safety);
          setViewReady(true);
        }, 0);
      } else if (chat) {
        clearTimeout(safety);
        setTimeout(() => {
          newChat();
          setViewReady(true);
        }, 0);
      } else {
        clearTimeout(safety);
        setViewReady(true);
      }
    };
    const home = () => {
      clearTimeout(safety);
      rememberView(null, null);
      // Back and Tasks on the module pages come here with ?task=1: they lead to the task page, never to the project list.
      if (wantTask) setTimeout(() => newChat(), 0);
      setViewReady(true);
    };
    // The backend says which start it is (boot): the view is restored only when this window was already open and the backend has not been started again since.
    void getHealth()
      .then((h) => {
        let sameStart = false;
        try {
          sameStart = localStorage.getItem("view.boot") === (h.boot ?? "");
          localStorage.setItem("view.boot", h.boot ?? "");
        } catch {}
        if (wantOpen) {
          clearTimeout(safety);
          setViewReady(true);
        } else if (reload && sameStart && (conv || proj || chat)) restore();
        else home();
      })
      .catch(() => (wantOpen ? setViewReady(true) : reload && (conv || proj || chat) ? restore() : home())); // the backend does not answer: a reload still comes back to where it was
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectProject = (id: string) => {
    setProjectId(id);
    try {
      localStorage.setItem("project", id);
    } catch {}
  };

  // The list is read every few seconds. It is replaced only when it changed: a new array with the same content would redraw the whole
  // page, the composer included, and that made the page flicker and typing and sending slow.
  const refreshList = useCallback(async () => {
    try {
      const next = await listConversations();
      setConvs((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
    } catch {}
  }, []);

  // G7: opening a conversation reads it. The list shows it bold until then; the flag is cleared on the server too.
  const markRead = useCallback((id: string) => {
    setUnread(id, false)
      .then(() => setConvs((prev) => prev.map((c) => (c.id === id ? { ...c, unread: 0 } : c))))
      .catch(() => {});
  }, []);

  // A finished task in the open conversation is read the moment the list shows it: the user is looking at it.
  useEffect(() => {
    if (activeId && convs.some((c) => c.id === activeId && c.unread)) markRead(activeId);
  }, [convs, activeId, markRead]);

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const h = await getHealth();
        if (alive) {
          setHealth((prev) => (JSON.stringify(prev) === JSON.stringify(h) ? prev : h));  // unchanged health does not redraw the page
          setOffline(false);
        }
      } catch {
        if (alive) setOffline(true);
      }
    };
    const init = async () => {
      await poll();
      await refreshList();
    };
    init();
    const t = setInterval(poll, 5000);
    const t2 = setInterval(() => {
      if (document.visibilityState !== "hidden") void refreshList(); // every 3 s (it was 1.5 s); not while the page is hidden
    }, 3000);
    return () => {
      alive = false;
      clearInterval(t);
      clearInterval(t2);
    };
  }, [refreshList]);

  useEffect(() => {
    // Read after mount (not during render) so server and client markup agree.
    const t = setTimeout(() => {
      try {
        const saved = localStorage.getItem("taskMode");
        setMode(isTaskMode(saved) ? saved : "plan");  // a saved "ask" (the removed middle mode) becomes plan
        const d = localStorage.getItem("delegation");
        if (d === "full") setDelegation("auto");  // the removed full mode: an old saved choice becomes automatic
        else if (isDelegation(d)) setDelegation(d);
        const c = Number(localStorage.getItem("delegateCount"));
        if (c >= 1 && c <= 6) setDelegateCount(c);
      } catch {}
    }, 0);
    return () => clearTimeout(t);
  }, []);

  // Follow new output only while the reader is already at the bottom; never yank them back from older content.
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const onScroll = () => {
    const el = scroller.current;
    if (el) stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  };
  const lastLen = turns.reduce((n, t) => n + t.events.length, 0);
  useEffect(() => {
    if (stick.current) bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [lastLen, turns.length]);
  useEffect(() => () => unsub.current?.(), []);

  const patchTurn = useCallback((taskId: string, fn: (t: TaskRecord) => TaskRecord) => {
    setTurns((prev) => prev.map((t) => (t.id === taskId ? fn(t) : t)));
  }, []);

  const { reviewing, review, autoReview, reviewRef } = useReview(patchTurn, setFormError);

  const addSuggestions = useCallback(
    async (taskId: string) => {
      try {
        const ev = await suggestTask(taskId);
        patchTurn(taskId, (t) => ({ ...t, events: [...t.events, ev] }));
      } catch {}
    },
    [patchTurn],
  );

  /** Follow a running task's events from event number `from` (what is already on screen). Leaving the conversation only stops watching. */
  const attach = useCallback(
    (id: string, from: number, answeredAlready: boolean) => {
      unsub.current?.();
      let answered = answeredAlready;
      unsub.current = subscribe(
        id,
        (ev) => {
          if (ev.type === "draft") {
            setChecking(false);
            setLiveDraft(ev.text);
            return;
          }
          if (ev.type === "notice" && ev.check) {
            setChecking(true);
            patchTurn(id, (t) => ({ ...t, events: [...t.events, ev] }));
            return;
          }
          setChecking(false);
          setLiveDraft("");
          if (ev.type === "answer") answered = true;
          patchTurn(id, (t) => ({ ...t, events: [...t.events, ev] }));
          if (ev.type === "done" || ev.type === "error" || ev.type === "cancelled") {
            patchTurn(id, (t) => ({ ...t, status: ev.type }));
            refreshList();
            if (ev.type === "done" && answered) {
              addSuggestions(id);
              if (autoReview.current) reviewRef.current(id);
            }
          }
        },
        () => {
          const conversationId = activeIdRef.current;
          void (async () => {
            // The stream ended. What is stored is read before anything is said: a task that finished (or that a restart closed) shows as the
            // store has it, and no connection problem is reported for a task that is not running any more.
            if (conversationId) {
              try {
                const c = await getConversation(conversationId);
                if (activeIdRef.current === conversationId) setTurns(c.tasks);
                const stored = c.tasks.find((x) => x.id === id);
                if (stored && stored.status !== "running") return;
              } catch {
                // the store could not be read: the message below says what is known
              }
            }
            patchTurn(id, (t) => ({ ...t, status: "interrupted" }));
            // a 404 means the backend no longer has this task (finished, evicted or lost in a restart), not a dead connection
            const known = await taskStillKnown(id);
            setFormError(
              known
                ? tr("Connection to the backend was lost. Check that the service is still running.")
                : tr("This task is no longer running on the backend, so its progress cannot be followed. It may have been stopped by a restart."),
            );
          })();
        },
        from,
      );
    },
    [patchTurn, refreshList, addSuggestions],
  );

  const startTask = useCallback(
    async (raw: string, approval?: Approval, taskMode: TaskMode = mode) => {
      const text = raw.trim();
      if (!text || running) return;
      setFormError(null);
      setDraft(null);
      setSending(text);
      try {
        // Only mentions whose "@label" is still in the text count; deleting the text drops the pick.
        const used = picked.filter((m) => text.includes(`@${m.label}`)).map((m) => ({ kind: m.kind, id: m.id }));
        const { id, conversation_id } = await createTask(text, activeId, approval, used, activeId || projectId === ALL ? undefined : projectId, taskMode, null,
          delegation, delegateCount ?? undefined, activeId ? undefined : draftScope);
        setPicked([]);
        if (!activeId) setDraftScope(newDraftScope());  // the draft's files are now the new conversation's
        setActiveId(conversation_id);
        setPrompt("");
        setLiveDraft("");
        stick.current = true;
        setTurns((prev) => [...prev, { id, prompt: text, created: Date.now() / 1000, status: "running", events: [] }]);
        attach(id, 0, false);
        refreshList();
        // Goal or loop: the message just started is its first run; the server keeps it going from here (and the style is for this message only).
        const style = styleRequest(runStyle, conversation_id, text);
        if (style) {
          setRunStyle(ONCE);
          saveRunStyle(style)
            .then(() => setStyleTick((n) => n + 1))
            .catch((e) => setFormError(e instanceof Error ? e.message : String(e)));
        }
      } catch (e) {
        setFormError(e instanceof Error ? e.message : String(e));
        setPrompt((typed) => typed || text); // the message goes back into the box: nothing typed is lost
      } finally {
        setSending(null);
      }
    },
    [running, activeId, picked, attach, refreshList, projectId, mode, delegation, delegateCount, draftScope, runStyle],
  );

  /**
   * Typed questions are planned first in every mode; simple questions skip planning. What differs is who approves the plan: manual plan
   * waits for the user, auto plan waits only for complex tasks, and fully automatic never waits (the plan runs at once, with no questions).
   */
  const submit = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || liveRef.current !== null || drafting) return;
      setFormError(null);
      // fully automatic: nobody reads a plan before the work starts and the agent writes its own as it begins, so there is no planner call to wait for
      if (mode === "auto") return startTask(text, undefined, mode);
      setSending(text); // the message is on screen at once, however long the planning takes
      setPrompt("");
      setDrafting(true);
      try {
        const d = await draftPlan(text, activeId, mode);
        if (d.simple && d.questions.length === 0) {
          setDrafting(false);
          return startTask(text, undefined, mode);
        }
        setSending(null);
        setDraft({ prompt: text, questions: d.questions, plan: d.plan });
      } catch (e) {
        setFormError(tr("Plan drafting failed, so it ran directly: {error}", { error: e instanceof Error ? e.message : String(e) }));
        setDrafting(false);
        return startTask(text);
      }
      setDrafting(false);
    },
    [running, drafting, mode, activeId, startTask],
  );

  /** A message typed while a task runs: the agent takes it in at its next step. The box is cleared only once the message is accepted. */
  const steerNow = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || !liveId) return;
      setFormError(null);
      try {
        await steerTask(liveId, text);
        setPrompt("");
        setRecall(null);
      } catch (e) {
        setFormError(e instanceof Error ? e.message : String(e));  // the text stays in the box
      }
    },
    [liveId],
  );

  const setTaskMode = (m: TaskMode) => {
    setMode(m);
    try {
      localStorage.setItem("taskMode", m);
    } catch {}
  };
  /** The slash command /plan: switch between plan first and fully automatic. */
  const togglePlanMode = () => setTaskMode(mode === "plan" ? "auto" : "plan");

  // A project may set the mode its new tasks start in (Settings → Projects → Defaults for new tasks). Choosing the project applies it.
  useEffect(() => {
    let alive = true;
    if (!projectId || projectId === "quick" || projectId === ALL) return;
    getProjectSettings(projectId)
      .then((s) => {
        if (alive && (s.task_mode === "plan" || s.task_mode === "auto")) setTaskMode(s.task_mode);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);
  const pickDelegation = (d: Delegation) => {
    setDelegation(d);
    try {
      localStorage.setItem("delegation", d);
    } catch {}
  };
  const pickDelegateCount = (n: number | null) => {
    setDelegateCount(n);
    try {
      if (n) localStorage.setItem("delegateCount", String(n));
      else localStorage.removeItem("delegateCount");
    } catch {}
  };

  const openConversation = async (id: string) => {
    if (id === activeId) return;
    setFormError(null);
    try {
      const c = await getConversation(id);
      unsub.current?.();
      setLiveDraft("");
      // the session belongs to one project: the workspace shows that project, not the one that was open before
      selectProject(c.project_id || "quick");
      setActiveId(id);
      setHomeMode("chat");
      rememberView("conv", id);
      markRead(id);
      setTurns(c.tasks);
      setDrawer(null);
      stick.current = true;
      // a task still running there: keep following it from where the stored events end
      const r = c.tasks.find((t) => t.status === "running");
      if (r) attach(r.id, r.events.length, r.events.some((e) => e.type === "answer"));
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("task") === "1") window.history.replaceState(null, "", "/");
  }, []);

  // A link from a project page ("/?open=<session id>") opens that session, then the address is tidied.
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("open");
    if (!id) return;
    openConversation(id);
    window.history.replaceState(null, "", "/");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const newChat = () => {
    unsub.current?.();
    setLiveDraft("");
    setActiveId(null);
    setTurns([]);
    setFormError(null);
    setDrawer(null);
    setHomeMode("chat");
    rememberView("chat", "1");
  };

  /** Opens a project: the normal new-session screen, with that project's sidebar and its sessions in the list. */
  const goToProject = (id: string) => {
    unsub.current?.();
    setLiveDraft("");
    setActiveId(null);
    setTurns([]);
    setFormError(null);
    setDrawer(null);
    selectProject(id);
    setHomeMode("chat");
    rememberView("chat", "1");
  };

  /** The home: the list of projects. */
  const goHome = () => {
    unsub.current?.();
    setLiveDraft("");
    setActiveId(null);
    setTurns([]);
    setFormError(null);
    setDrawer(null);
    setHomeMode("projects");
    rememberView(null, null);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (mod && e.key.toLowerCase() === "b") {
        e.preventDefault();
        toggleLeft();
      } else if (mod && e.key === "\\") {
        e.preventDefault();
        toggleRight();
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

  // Renames a session from the sidebar row.
  const renameFromSidebar = async (c: ConversationSummary) => {
    const title = window.prompt(tr("Rename this task"), c.title);
    if (!title || !title.trim() || title.trim() === c.title) return;
    try {
      await renameConversation(c.id, title.trim());
      refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  const removeConversation = async (c: ConversationSummary) => {
    if (!window.confirm(tr("Delete “{title}” and all its records?", { title: c.title }))) return;
    try {
      await deleteConversation(c.id);
      if (c.id === activeId) newChat();
      refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  /** U6: archive, restore or delete several sessions from the list. A bulk delete asks once for the whole selection. */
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
      refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
      refreshList();
    }
  };

  const forkFrom = (text: string) => {
    if (running) return;
    newChat();
    const brief = text.replace(/\s+/g, " ").slice(0, 300);
    setPrompt(`${tr("Continuing from the last task's conclusions: {brief}", { brief })}${text.length > 300 ? "…" : ""}\n\n${tr("My new question:")}`);
    setTimeout(() => input.current?.focus(), 0);
  };

  const vote = async (taskId: string, v: "up" | "down" | null) => {
    try {
      const ev = await sendFeedback(taskId, v);
      patchTurn(taskId, (t) => ({ ...t, events: [...t.events, ev] }));
    } catch {}
  };
  const rate = async (taskId: string, score: number | null, comment: string) => {
    try {
      const r = await rateTask(taskId, score, comment);
      patchTurn(taskId, (t) => ({ ...t, events: [...t.events, { type: "rating", score: r.rating.score, comment: r.rating.comment }] as AgentEvent[] }));
    } catch {}
  };

  // The replay of a finished conversation: the first `replay.shown` events are on screen. While it plays, the next event comes after the
  // time the task really took. The conversation itself is not changed; leaving the replay shows it as it is.
  const [replay, setReplay] = useState<{ shown: number; playing: boolean; speed: number } | null>(null);
  const replayEvents = useMemo(() => turns.flatMap((t) => t.events), [turns]);
  const replayShown = replay ? replay.shown : null;
  const shownTurns = useMemo(() => (replayShown === null ? turns : visibleTurns(turns, replayShown)), [turns, replayShown]);
  useEffect(() => {
    if (!replay || !replay.playing) return;
    if (replay.shown >= replayEvents.length) {
      setReplay((r) => (r ? { ...r, playing: false } : r));
      return;
    }
    const id = setTimeout(() => setReplay((r) => (r && r.playing ? { ...r, shown: r.shown + 1 } : r)), nextDelay(replayEvents, replay.shown, replay.speed));
    return () => clearTimeout(id);
  }, [replay, replayEvents]);
  // switching conversation, or a task starting, ends the replay
  useEffect(() => {
    setReplay(null);
  }, [activeId]);
  useEffect(() => {
    if (running) setReplay(null);
  }, [running]);
  const toggleReplay = () => setReplay((r) => (r ? null : { shown: 0, playing: false, speed: 1 }));
  const replayPlay = () =>
    setReplay((r) => (r ? (r.playing ? { ...r, playing: false } : { ...r, shown: r.shown >= replayEvents.length ? 0 : r.shown, playing: true }) : r));
  const replayStep = (delta: number) => setReplay((r) => (r ? { ...r, playing: false, shown: Math.max(0, Math.min(replayEvents.length, r.shown + delta)) } : r));
  const replaySeek = (n: number) => setReplay((r) => (r ? { ...r, playing: false, shown: n } : r));
  const replaySpeed = (s: number) => setReplay((r) => (r ? { ...r, speed: s } : r));

  const { allEvents, lastTurnEvents, plan, toolsEvent, tools, knowHow, artifacts, ledger, answerText, lastStatus } = useMemo(() => deriveTurnView(shownTurns), [shownTurns]);
  // The same files grouped by the task that made them, for the Files tab.
  const taskFileGroups = useMemo(() => artifactGroups(shownTurns, (a) => !isWorkingPicture(a), activeId ?? ""), [shownTurns, activeId]);
  // the same files as the right panel lists, each marked as a result or working material (decided with the answer of the task that made it)
  const roleOfPath = useMemo(() => new Map(taskFileGroups.flatMap((g) => g.artifacts.map((a) => [a.path, a.role] as const))), [taskFileGroups]);
  const roledArtifacts = useMemo(() => artifacts.map((a) => ({ ...a, role: roleOfPath.get(a.path) ?? a.role })), [artifacts, roleOfPath]);

  const shownConvs = useMemo(
    () => (projectId === ALL ? convs : convs.filter((c) => (c.project_id ?? "quick") === projectId)),
    [convs, projectId],
  );
  const activeConv = convs.find((c) => c.id === activeId) ?? null;
  const lastTurn = turns.length ? turns[turns.length - 1] : null;
  const shownSeconds = secondsOf(lastTurn, running, elapsed);
  const headStatus = running ? "running" : lastTurn?.status ?? null;

  // U7: the command palette's items, built from the page's own actions. Labels are shown as they are; `keywords` are searched too.
  const showLeftColumn = () => {
    setShowLeft(true);
    try {
      localStorage.setItem("showLeft", "1");
    } catch {}
    if (window.matchMedia("(max-width: 1023px)").matches) setDrawer("left");
    setTimeout(() => searchBox.current?.focus(), 0);
  };
  const paletteItems = buildPaletteItems({
    t,
    // the settings open over the task; every other page is a navigation
    go: (path) => (path === "/settings" ? setSettingsOpen({}) : router.push(path)),
    newChat,
    focusInput: () => input.current?.focus(),
    showLeftColumn,
    toggleLeft,
    toggleRight,
    showHelp: () => setHelp(true),
    review: () => {
      if (lastTurn && !running) void review(lastTurn.id);
    },
    projects,
    selectProject,
    convs,
    openConversation,
  });

  const ready = !!health?.agent_ready && !offline && !health?.setup;
  const connection = offline
    ? { dot: "bg-warn", text: t("Backend not connected") }
    : !health
      ? { dot: "bg-soft", text: t("Connecting…") }
      : health.setup
        ? { dot: "bg-warn", text: t(health.setup) }
        : health.agent_error
        ? { dot: "bg-warn", text: t("Agent failed to load: {error}", { error: health.agent_error }) }
        : !health.agent_ready
          ? { dot: "bg-soft pulse", text: t("Agent loading…") }
          : health.busy
            ? { dot: "bg-accent pulse", text: t("Running") }
            : { dot: "bg-accent", text: t("Ready") };


  /** Which step produced each result file: the last observation that listed it. */
  const sourceOf = useMemo(() => {
    const m = new Map<string, string>();
    for (const t of turns) for (const e of t.events) if (e.type === "observation") for (const a of e.artifacts ?? []) m.set(a.path, `ev-${t.id}-${e.seq}`);
    return m;
  }, [turns]);

  const viewSource = (a: Artifact) => {
    const el = document.getElementById(sourceOf.get(a.path) ?? "");
    if (!el) return;
    // open the folded working trace around the step, then scroll to it
    for (let n: HTMLElement | null = el; n; n = n.parentElement) if (n instanceof HTMLDetailsElement) n.open = true;
    el.querySelector("details")?.setAttribute("open", "");
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1800);
  };

  const reloadConversation = async () => {
    if (!activeId || running) return;
    try {
      const c = await getConversation(activeId);
      setTurns(c.tasks);
      refreshList();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e));
    }
  };

  // A question being edited in place (its text is kept here until it is sent again or cancelled).
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  /** Sends an edited question again. A run in progress is stopped first (it cannot be changed while it runs); then the question and the
   *  answers after it are removed, and the edited question goes as a new task. */
  const resendEdited = async (taskId: string, text: string) => {
    setFormError(null);
    const stopping = liveRef.current;
    if (stopping) {
      try {
        await cancelTask(stopping);
      } catch {}
    }
    // the removal is refused while the run is still stopping, so it is tried again until the run has stopped (about 30 seconds at most)
    let removed = false;
    for (let i = 0; i < 120 && !removed; i++) {
      if (liveRef.current === null) {
        try {
          await truncateTask(taskId);
          removed = true;
        } catch (e) {
          if (!stopping) {
            setFormError(e instanceof Error ? e.message : String(e));
            return;
          }
        }
      }
      if (!removed) await new Promise((r) => setTimeout(r, 250));
    }
    if (!removed) {
      setFormError(tr("The task is still stopping. Try again in a moment."));
      return;
    }
    setEditing(null);
    setTurns((prev) => {
      const at = prev.findIndex((x) => x.id === taskId);
      return at >= 0 ? prev.slice(0, at) : prev;
    });
    await submit(text);
  };
  const history = useMemo(() => promptHistory(turns.map((t) => t.prompt)), [turns]);

  const runCommand = (c: SlashCommand) => {
    setPrompt("");
    setSlashIndex(0);
    if (c.id === "plan") togglePlanMode();
    else if (c.id === "recipe") setRecipesOpen(true);
    else if (c.id === "debate") {
      setPrompt("/debate ");
      input.current?.focus();
    } else if (c.id === "new") newChat();
    else if (c.id === "layout") toggleRight();
    else if (c.id === "help") setHelp(true);
    else if (c.id === "review") {
      const last = [...turns].reverse().find((t) => t.events.some((e) => e.type === "answer"));
      if (last && !running) review(last.id);
      else setFormError(tr("There is no answer to review yet"));
    }
  };

  /** Files dropped or pasted into the composer go to the cloud drive and are cited in the question. */
  // Files being uploaded (or failed) show as cards above the question until they are in the drive.
  const [uploads, setUploads] = useState<UploadingFile[]>([]);
  const dismissUpload = (id: string) => setUploads((u) => u.filter((x) => x.id !== id));
  const attachFiles = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    setFormError(null);
    for (const f of list) {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      setUploads((u) => [...u, { id, name: f.name, size: f.size, status: "uploading" }]);
      try {
        const up = await uploadFile(f, uploadScope);
        setUploads((u) => u.filter((x) => x.id !== id));
        setPicked((p) => (p.some((x) => x.kind === "file" && x.id === up.path) ? p : [...p, { kind: "file", id: up.path, label: up.name, hint: "" }]));
        setPrompt((t) => `${t}${t && !t.endsWith(" ") ? " " : ""}@${up.name} `);
      } catch (e) {
        const error = e instanceof Error ? e.message : String(e);
        setUploads((u) => u.map((x) => (x.id === id ? { ...x, status: "failed", error } : x)));
      }
    }
    setDriveVersion((v) => v + 1);
    input.current?.focus();
  };



  // The conversation's tools (move, notebook, share, status, notes, help, side panel, layout): in the session header.
  const menuBar = (
    <MenuBar
      menus={buildMenus({
        t,
        hasSession: Boolean(activeId && activeConv),
        running,
        hasTurns: turns.length > 0,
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
          researchVideo: () => setVideoOpen(true),
          notesAndCompute: () => setToolsOpen(true),
          toggleSidebar: toggleLeft,
          toggleSidePanel: toggleRight,
          swapColumns: toggleSwap,
          resetColumns: () => {
            setLeftW(264);
            setRightW(440);
          },
          setPanel: (id, on) => setPanels((p) => ({ ...p, [id]: on })),
          shortcuts: () => setHelp(true),
          openSettings: (section, tab) => setSettingsOpen({ section, tab }),
        },
      })}
      right={
        <>
          <LanguageSwitch />
          <StatusChip ready={ready} text={connection.text} health={health} onOpenRuntime={() => setSettingsOpen({ section: "runtime" })} />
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

  // The header keeps only the state of the session (status, time) and the side panel switch. Its actions (move, notebook, replay,
  // share, export, notes, layout, shortcuts) are in the menu bar above.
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
                { id: "video", label: films.running ? t("Research film: being made… ({n} of {total})", { n: activeFilm(films.films)?.step ?? 1, total: activeFilm(films.films)?.steps ?? 5 }) : t("Make a research film…"), run: () => setVideoOpen(true), hidden: turns.length === 0, divider: true },
                { id: "share", label: t("Share as a web page"), run: () => setShareOpen(true), hidden: turns.length === 0, disabled: running },
                { id: "replay", label: t("Replay step by step"), run: toggleReplay, hidden: turns.length === 0, disabled: running },
                { id: "replay-file", label: t("Save the replay as a file"), run: () => window.open(replayFileUrl(activeId), "_blank", "noopener"), hidden: turns.length === 0, disabled: running },
                { id: "audit", label: t("Export audit zip"), run: () => window.open(auditExportUrl(activeId), "_blank", "noopener"), disabled: running, hidden: turns.length === 0 },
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
    <PreviewContext.Provider value={(a) => openInPanel(a)}>
    <div className="flex h-full min-h-0 flex-col">
    {menuBar}
    <div className="min-h-0 flex-1">
    <div
      ref={gridRef}
      className={`relative grid h-full grid-cols-1 lg:[grid-template-columns:var(--cols)] ${viewReady ? "" : "invisible"}`}
      style={{ "--cols": gridCols } as ComponentProps<"div">["style"]}
    >
      {leftShown && (
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label={t("Resize the sidebar")}
          onPointerDown={startColumnDrag("left")}
          className="absolute inset-y-0 z-20 hidden w-1.5 cursor-col-resize hover:bg-accent/30 lg:block"
          style={swapped ? { right: leftW - 3 } : { left: leftW - 3 }}
        />
      )}
      {rightVisible && (
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label={t("Resize the side panel")}
          onPointerDown={startColumnDrag("right")}
          className="absolute inset-y-0 z-20 hidden w-1.5 cursor-col-resize hover:bg-accent/30 lg:block"
          style={swapped ? { left: rightW - 3 } : { right: rightW - 3 }}
        />
      )}
      {help && <ShortcutHelp onClose={() => setHelp(false)} />}
      {toolsOpen && activeId && (
        <ConversationTools conversationId={activeId} events={allEvents} turns={turns} running={running} onClose={() => setToolsOpen(false)} />
      )}
      {paletteOpen && <CommandPalette items={paletteItems} onClose={() => setPaletteOpen(false)} />}
      {settingsOpen && <SettingsShell embedded initialSection={settingsOpen.section ?? "models"} initialTab={settingsOpen.tab} onClose={() => setSettingsOpen(null)} />}
      {videoOpen && activeId && <ResearchVideoDialog conversationId={activeId} films={films.films} refresh={films.refresh} onClose={() => setVideoOpen(false)} />}
      {films.finished && !videoOpen && (
        <div role="status" className="fixed bottom-4 right-4 z-40 flex max-w-sm items-center gap-3 rounded-xl border border-line bg-panel px-4 py-3 text-sm shadow-xl">
          <span className="min-w-0">
            {films.finished.state === "done" ? t("The research film is ready.") : t("The research film could not be made: {error}", { error: films.finished.error })}
          </span>
          {films.finished.state === "done" && (
            <button type="button" onClick={() => { films.clearFinished(); setVideoOpen(true); }} className="shrink-0 rounded-lg bg-accent px-3 py-1 text-xs font-medium text-on-accent hover:opacity-90">
              {t("Watch the film")}
            </button>
          )}
          <button type="button" aria-label={t("Close")} onClick={films.clearFinished} className="shrink-0 text-soft hover:text-ink">
            ×
          </button>
        </div>
      )}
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
      <SessionSidebar
          show={leftShown}
          drawer={drawer}
          projectName={projectId === "quick" ? t("Quick task") : projectId === ALL ? t("All recent tasks") : (projects.find((p) => p.id === projectId)?.name ?? "")}
          sessions={shownConvs}
          activeId={activeId}
          onOpen={openConversation}
          onNewChat={newChat}
          onBack={goHome}
          onCollapse={toggleLeft}
          onSwap={toggleSwap}
          onRename={renameFromSidebar}
          onDelete={removeConversation}
          className={swapped ? "lg:order-3" : ""}
          projectNav={projectId !== "quick" && projectId !== ALL ? { id: projectId, name: projects.find((p) => p.id === projectId)?.name ?? "" } : null}
          projects={projects}
          currentProject={projectId}
          onSelectProject={selectProject}
          onChanged={refreshList}
          onOpenSettings={(section) => setSettingsOpen({ section })}
        />

      {/* Middle column: conversation */}
      <main className={`flex min-h-0 flex-col ${swapped ? "lg:order-2" : ""}`}>
        <div className="flex items-center justify-between border-b border-line bg-panel px-3 py-2 lg:hidden">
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
          <div className="hidden lg:block">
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
            <span className="min-w-0 flex-1 truncate font-medium">{activeId ? (activeConv?.title ?? t("New task")) : homeMode === "project" ? (projects.find((p) => p.id === projectId)?.name ?? t("Quick task")) : t("New task")}</span>
            {sessionTools}
          </header>
        )}
        <div ref={scroller} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-5 py-6">
          {!onHome && shownTurns.length > 1 && (
            <MessageRail
              turns={shownTurns}
              scroller={scroller}
              onJump={(id) => {
                const index = shownTurns.findIndex((x) => x.id === id);
                const needed = shownTurns.length - 1 - index;  // the folded messages that must be opened for this one to be drawn
                if (needed > earlier) {
                  revealTo.current = id;
                  setEarlier(needed);
                } else {
                  document.getElementById(`turn-${id}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
                }
              }}
            />
          )}
          <div className={`mx-auto space-y-3 ${onHome ? "max-w-[1080px]" : "max-w-[820px]"}`} aria-label={t("Conversation")} role="log">
            {turns.length === 0 && homeMode === "projects" && (
              <div className="pt-4">
                <ProjectsHome
                  projects={projects.map((p) => ({ id: p.id, name: p.name, count: p.count, updated: p.updated, archived: p.archived }))}
                  sessions={convs.map((c) => ({ id: c.id, title: c.title, updated: c.updated, projectId: c.project_id ?? "quick", status: c.status ?? null, archived: Boolean(c.archived) }))}
                  onOpenProject={goToProject}
                  onOpenSession={openConversation}
                  onProjectsChanged={() => {
                    void refreshProjects();
                    void refreshList();
                  }}
                  onPickSkill={(skill) => {
                    setPicked((p) => (p.some((x) => x.kind === "skill" && x.id === skill.id) ? p : [...p, { kind: "skill", id: skill.id, label: skill.title, hint: skill.description }]));
                    input.current?.focus();
                    input.current?.scrollIntoView({ block: "center", behavior: "smooth" });
                  }}
                />
              </div>
            )}
            {turns.length === 0 && homeMode === "project" && (
              <div className="pt-4">
                <ProjectPage
                  projectId={projectId}
                  name={projects.find((p) => p.id === projectId)?.name ?? t("Quick task")}
                  count={projects.find((p) => p.id === projectId)?.count ?? 0}
                  sessions={convs.filter((c) => (c.project_id ?? "quick") === projectId)}
                  onBack={goHome}
                  onOpenSession={openConversation}
                />
              </div>
            )}
            {turns.length === 0 && homeMode === "chat" && !sending && (
              <div className="pt-12 text-center">
                <svg width="44" height="44" viewBox="0 0 28 28" aria-hidden="true" className="mx-auto mb-5 text-accent">
                  <circle cx="14" cy="14" r="12.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
                  <path d="M14 5.5c-4.2 2.6-5.6 7.4-3 11.2 1.6 2.3 4.6 3.4 7.2 2.2M14 5.5c3.4 1.6 5 5.2 3.8 8.4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                  <circle cx="14" cy="14" r="1.9" fill="currentColor" />
                </svg>
                <h2 className="font-serif text-3xl font-semibold tracking-tight">{t("{greeting}, what would you like to research today?", { greeting: t(hello) })}</h2>
                <p className="mx-auto mt-2 max-w-md text-sm text-soft">{t("The agent first lists a plan, then queries databases and runs code step by step, and finally gives an answer with sources.")}</p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  <button
                    type="button"
                    onClick={() => setRecipesOpen(true)}
                    className="rounded-lg border border-line bg-card px-3 py-1.5 text-xs text-ink hover:border-accent"
                  >
                    ✦ {t("Deterministic Scientific Recipes")} (/recipe)
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPrompt("/debate ");
                      input.current?.focus();
                    }}
                    className="rounded-lg border border-line bg-card px-3 py-1.5 text-xs text-ink hover:border-accent"
                  >
                    ⚖ {t("Adversarial red-team hypothesis debate & scorecard")} (/debate)
                  </button>
                </div>

                <SavedPrompts
                  items={saved.items}
                  onPick={(q) => {
                    setPrompt(q);
                    input.current?.focus();
                  }}
                  onRemove={saved.remove}
                />
                <Gallery onPick={(q) => { setPrompt(q); input.current?.focus(); }} />
              </div>
            )}
            {shownTurns.map((turn, ti) => {
              const firstShown = Math.max(0, shownTurns.length - 1 - earlier);
              if (ti < firstShown) {
                if (ti !== 0) return null;
                const hidden = firstShown;
                return (
                  <div key="earlier-messages" className="flex items-center justify-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        revealTo.current = shownTurns[firstShown - 1].id;  // the previous message
                        setEarlier(earlier + 1);
                      }}
                      className="flex items-center gap-2 rounded-full border border-line px-3 py-1 text-xs text-soft hover:border-accent hover:text-ink"
                    >
                      {t("Previous message")} · {t("{n} earlier messages", { n: hidden })} <span aria-hidden>▴</span>
                    </button>
                    {hidden > 1 && (
                      <button
                        type="button"
                        onClick={() => {
                          revealTo.current = shownTurns[firstShown].id;  // stay where the reader was
                          setEarlier(shownTurns.length - 1);
                        }}
                        className="rounded-full px-2 py-1 text-xs text-soft hover:text-ink"
                      >
                        {t("Show all")}
                      </button>
                    )}
                  </div>
                );
              }
              const isLast = ti === shownTurns.length - 1;
              const hasReview = turn.events.some((e) => e.type === "review");
              const sugg = turn.events.find((e) => e.type === "suggestions");
              const ask = turn.events.find((e) => e.type === "ask");
              const turnLedger = buildLedger(turn.events); // this answer's own sources, not the whole conversation's
              const turnSources = observationTexts(turn.events, turn.prompt); // what the tools returned in this task: the number check reads it
              const live = turn.id === liveId;
              return (
                <div key={turn.id} id={`turn-${turn.id}`} className="space-y-3" data-turn={turn.id}>
                  <div className="group ml-auto max-w-[85%]">
                    {editing?.id === turn.id ? (
                      <div className="rounded-2xl rounded-br-sm bg-accent-soft p-2.5">
                        <textarea
                          value={editing.text}
                          onChange={(e) => setEditing({ id: turn.id, text: e.target.value })}
                          rows={3}
                          aria-label={t("Edit the question")}
                          className="w-full resize-y rounded-lg border border-line bg-card px-3 py-2 text-sm outline-none focus:border-accent"
                        />
                        {running && <p className="mt-2 text-xs text-warn">{t("Sending stops the running task first, then sends this question again.")}</p>}
                        <div className="mt-2 flex justify-end gap-2 text-xs">
                          <button type="button" onClick={() => setEditing(null)} className="rounded-md px-2.5 py-1 text-soft hover:text-ink">
                            {t("Cancel")}
                          </button>
                          <button
                            type="button"
                            disabled={!editing.text.trim()}
                            onClick={() => resendEdited(turn.id, editing.text)}
                            className="rounded-md bg-accent px-3 py-1 text-white disabled:opacity-40 dark:text-black"
                          >
                            {t("Send edited question")}
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div data-prompt className="rounded-2xl rounded-br-sm bg-accent-soft px-4 py-2.5 whitespace-pre-wrap select-text">
                        {turn.prompt}
                      </div>
                    )}
                    {/* the question can be copied, edited and sent again, or put back into the input box */}
                    {editing?.id !== turn.id && (
                    <div className="mt-0.5 flex justify-end gap-1 opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
                      <CopyButton icon text={turn.prompt} label={t("Copy question")} />
                      <button
                        type="button"
                        title={t("Edit")}
                        aria-label={t("Edit")}
                        className="grid size-7 place-items-center rounded-md text-soft hover:bg-card hover:text-ink"
                        onClick={() => setEditing({ id: turn.id, text: turn.prompt })}
                      >
                        <ActionIcon name="pencil" />
                      </button>
                      <button
                        type="button"
                        title={t("Put back in input")}
                        aria-label={t("Put back in input")}
                        className="grid size-7 place-items-center rounded-md text-soft hover:bg-card hover:text-ink"
                        onClick={() => {
                          setPrompt(turn.prompt);
                          input.current?.focus();
                        }}
                      >
                        <ActionIcon name="back" />
                      </button>
                    </div>
                    )}
                  </div>
                  {groupEvents(turn.events.filter((e) => !HIDDEN.has(e.type) && !isReminder(e))).map((g) => {
                    const items = g.items.map((ev) =>
                      ev.type === "steer" ? (
                        // a message the user sent while the task ran: shown where it was sent, like the question itself
                        <div key={ev.seq} className="group ml-auto max-w-[85%]" data-steer>
                          <div className="rounded-2xl rounded-br-sm border border-accent/50 bg-accent-soft/60 px-4 py-2.5 whitespace-pre-wrap select-text">
                            {ev.text}
                          </div>
                          <div className="mt-0.5 text-right text-xs text-soft">{t("Sent while the task was running")}</div>
                        </div>
                      ) : (
                      <div key={ev.seq} id={`ev-${turn.id}-${ev.seq}`}>
                      <EventView
                        ev={ev}
                        onReview={ev.type === "answer" && !live ? () => review(turn.id) : undefined}
                        onRevise={ev.type === "review" && !live && isLast ? () => startTask(REVISE_PROMPT) : undefined}
                        reviewing={reviewing === turn.id}
                        hasReview={hasReview}
                        ledger={turnLedger}
                        sourceText={turnSources}
                        turnId={turn.id}
                        onFork={forkFrom}
                        onSaveWorldModel={
                          ev.type === "answer" && !live
                            ? async (answerText: string) => {
                                const pid = projectId || "quick";
                                const delta = await extractWorldModel(pid, {
                                  task_id: turn.id,
                                  text: answerText,
                                  question: turn.prompt,
                                });
                                const saved = await applyWorldModel(pid, { ...delta, note: `from_task_${turn.id}` });
                                return t("Saved to Research Model (v{v})", { v: saved.version });
                              }
                            : undefined
                        }
                        vote={voteOf(turn)}
                        onVote={(v) => vote(turn.id, v)}
                        rating={ratingOf(turn)}
                        onRate={(score, comment) => rate(turn.id, score, comment)}
                        callInfo={ev.type === "answer" ? callSummary(turn.events) : undefined}
                        callDetail={ev.type === "answer" ? callDetail(turn.events) : undefined}
                        media={ev.type === "answer" ? mediaOf(turn.events).filter((a) => roleOfPath.get(a.path) === "final") : undefined}
                      />
                      </div>
                      )
                    );
                    return g.process ? (
                      <ProcessGroup key={g.items[0].seq} items={g.items} live={live}>
                        <StepCards items={g.items} turnId={turn.id} live={live} />
                      </ProcessGroup>
                    ) : (
                      items
                    );
                  })}
                  {!live && isLast && (
                    <MissingPackBanner
                      events={turn.events}
                      onRetry={() => startTask(turn.prompt)}
                    />
                  )}
                  {!live && isLast && !skillFor && !skillNote?.startsWith(`${turn.id}:`) && turn.events.some((e) => e.type === "answer") && (
                    <SkillSuggestionBar
                      taskId={turn.id}
                      onOpenDraft={() => {
                        setSkillDraftMode("evolve");
                        setSkillFor(turn.id);
                      }}
                    />
                  )}
                  {skillFor === turn.id && (
                    <SkillDraftDialog
                      taskId={turn.id}
                      mode={skillDraftMode}
                      onClose={() => {
                        setSkillFor(null);
                        setSkillDraftMode("classic");
                      }}
                      onSaved={(id) => {
                        setSkillFor(null);
                        setSkillDraftMode("classic");
                        setSkillNote(`${turn.id}:${id}`);
                      }}
                    />
                  )}
                  {skillNote?.startsWith(`${turn.id}:`) && (
                    <p role="status" className="mt-2 text-xs text-accent">
                      {t("Saved to your skills: {name}", { name: skillNote.slice(turn.id.length + 1) })}
                    </p>
                  )}
                  {live && liveDraft && <LiveDraft text={liveDraft} />}
                  {live && (checking || !(liveDraft.includes("<solution>") && liveDraft.split("<solution>")[1].trim())) && (
                    <p role="status" aria-live="polite" className="flex items-center gap-2 text-sm text-soft">
                      <span className="pulse inline-block h-2 w-2 rounded-full bg-accent" />
                      {checking
                        ? liveDraft
                          ? t("Checking sources and revising the answer; the version above is the one before revision…")
                          : t("Checking the sources and specific facts in the answer; the answer will be given after the check…")
                        : t(STATE_LABEL[lastStatus] ?? "Working…")}
                    </p>
                  )}
                  {turn.status === "interrupted" && <p className="text-sm text-warn">{t("This task was interrupted when the service restarted.")}</p>}
                  {isLast && !live && sugg && sugg.type === "suggestions" && sugg.items.length > 0 && (
                    <FollowUps items={sugg.items} onPick={(q) => startTask(q)} />
                  )}
                  {isLast && !live && ask && ask.type === "ask" && ask.options.length > 0 && (
                    <AskChoices options={ask.options} onPick={(q) => startTask(q)} />
                  )}
                  {(() => {
                    // A database permission the task is waiting on: shown only while it is the newest thing the task has done.
                    const perm = [...turn.events].reverse().find((e) => e.type === "permission");
                    if (!perm || perm.type !== "permission") return null;
                    const after = turn.events.slice(turn.events.indexOf(perm) + 1);
                    if (after.some((e) => ["observation", "code", "answer", "tool", "error", "cancelled", "done"].includes(e.type))) return null;  // answered: work went on
                    return <PermissionCard taskId={turn.id} request={perm} />;
                  })()}
                </div>
              );
            })}
            {sending && !draft && (
              <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-accent-soft px-4 py-2.5 whitespace-pre-wrap">{sending}</div>
            )}
            {(drafting || sending) && !draft && (
              <p role="status" className="flex items-center gap-2 text-sm text-soft">
                <span className="pulse inline-block h-2 w-2 rounded-full bg-accent" />
                {drafting ? t("Drafting a plan…") : t("Sending…")}
              </p>
            )}
            {draft && (
              <>
                <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-accent-soft px-4 py-2.5 whitespace-pre-wrap">
                  {draft.prompt}
                </div>
                <PlanDraft
                  draft={draft}
                  onApprove={(a) => startTask(draft.prompt, a, "plan")}
                  onSkip={() => startTask(draft.prompt, undefined, "plan")}
                  onCancel={() => {
                    setPrompt(draft.prompt);
                    setDraft(null);
                  }}
                />
              </>
            )}
            <div ref={bottom} />
          </div>
        </div>

        {replay && (
          <ReplayBar
            shown={replay.shown}
            total={replayEvents.length}
            kind={replay.shown > 0 ? replayKind(replayEvents[replay.shown - 1].type) : ""}
            playing={replay.playing}
            speed={replay.speed}
            onToggle={replayPlay}
            onStep={replayStep}
            onSeek={replaySeek}
            onSpeed={replaySpeed}
            onExit={toggleReplay}
            saveUrl={activeId ? replayFileUrl(activeId) : undefined}
          />
        )}
        <RunStyleBanner conversationId={activeId} refreshKey={styleTick} />
        <ActivityBar conversationId={activeId} taskRunning={running} refreshKey={styleTick + turns.length} agents={running ? runningAgents(turns[turns.length - 1]?.events ?? []) : []} />
        <KiloConsent onAnswered={() => window.location.reload()} />
        <Composer
          projectId={projectId === ALL ? "quick" : projectId}
          setPrompt={setPrompt}
          input={input}
          picked={picked}
          setPicked={setPicked}
          menu={menu}
          setMenu={setMenu}
          slashIndex={slashIndex}
          setSlashIndex={setSlashIndex}
          runCommand={runCommand}
          recall={recall}
          setRecall={setRecall}
          history={history}
          dropping={dropping}
          setDropping={setDropping}
          attachFiles={attachFiles}
          uploadScope={uploadScope}
          submit={submit}
          steerNow={steerNow}
          running={running}
          liveId={liveId}
          cancelTask={cancelTask}
          onSaveSkill={lastFinished ? () => setSkillFor(lastFinished.id) : undefined}
          canSaveSkill={!!lastFinished}
          replaying={replay !== null}
          ready={ready}
          offline={offline}
          drafting={drafting}
          draft={draft}
          turns={turns}
          health={health}
          formError={formError}
          plan={plan}
          panels={panels}
          uploads={uploads}
          dismissUpload={dismissUpload}
          favourite={{ items: saved.items, toggle: saved.toggle }}
          mode={mode}
          setTaskMode={setTaskMode}
          delegation={delegation}
          pickDelegation={pickDelegation}
          delegateCount={delegateCount}
          pickDelegateCount={pickDelegateCount}
          runStyle={runStyle}
          setRunStyle={setRunStyle}
        />
      </main>

      {/* Right column: results / sources / compute / notes / skills / tools (components/right-column.tsx). The to-do list is above the composer. */}
      <RightColumn
        visible={rightVisible}
        activeId={activeId}
        artifacts={roledArtifacts}
        artifactGroups={taskFileGroups}
        running={running}
        ledger={ledger}
        answerText={answerText}
        knowHow={knowHow}
        hasToolsEvent={toolsEvent !== null}
        tools={tools}
        openFiles={openFiles}
        activeTab={panelTab}
        onActiveTab={setPanelTab}
        onOpenArtifact={openInPanel}
        onViewSource={viewSource}
        onDetails={openInPanel}
        onRefresh={activeId && !running ? reloadConversation : undefined}
        onCloseFile={closePanelFile}
        panels={panels}
        className={swapped ? "lg:order-1" : ""}
      />
    </div>
    </div>
    </div>
    {recipesOpen && <RecipesDialog onClose={() => setRecipesOpen(false)} onRunPrompt={(p) => startTask(p)} />}
    </PreviewContext.Provider>
  );
}
