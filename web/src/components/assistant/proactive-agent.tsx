"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactElement } from "react";
import { createPortal } from "react-dom";
import { usePathname } from "next/navigation";
import { Icon, type IconName } from "@/components/ui/icon";
import { ChatMarkdown } from "@/components/ui/markdown";
import {
  type AssistantActionName,
  cancelAssistantAction,
  commandAssistant,
  confirmAssistantAction,
  getAssistant,
  getAssistantThread,
  getProactive,
  getCompanion,
  hideCompanionWindow,
  putCompanionVoice,
  putOrbImage,
  listProjects,
  sendAssistantImage,
  sendAssistantMessage,
  uploadFile,
  apiBase,
  startAssistantThread,
  getVoice,
  putVoice,
  transcribeVoice,
  type VoiceView,
  type AssistantMessage,
  type AssistantView,
  type Artifact,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import {
  ActionTag,
  AgentMark,
  IconButton,
  ProposalCard,
  SuggestionChip,
  SuggestionPill,
  TaskCard,
  TypingDots,
  type T,
} from "@/components/assistant/agent-parts";
import { AgentSettingsPanel } from "@/components/assistant/agent-settings";
import { LiveVoice, type Phase as LivePhase } from "@/components/assistant/live-voice";
import { useSpokenTaskReports } from "@/components/assistant/task-reports";
import { VoiceChat } from "@/components/assistant/voice-chat";
import { AgentActivitySection } from "@/components/assistant/agent-activity";
import { FilePreview, PreviewContext, usePreview } from "@/components/results/file-preview";
import { BrandMark } from "@/components/ui/brand-mark";
import { orbClip, orbCssVars, PROACTIVE_EVENT, useOrb } from "@/lib/orb";
import { orbPng } from "@/lib/orb-image";
import { Listener, Speaker } from "@/lib/voice-io";

const OPEN_KEY = "agentOpen";
const POS_KEY = "agentOrb"; // where the ball was dropped
const PANEL_KEY = "agentPanel"; // where the chat window was put and how big it was
const SEEN_KEY = "agentSeenTasks"; // the finished tasks whose results the user has looked at
const READ_KEY = "agentReadAloud"; // whether the replies are read aloud (kept on this computer)

/** What the window offers to start with, and as pills once a chat has begun: each is a sentence sent as it is, or the start of one that the
 *  researcher completes (prefill). They are the things a proactive agent is for: the day, the thread of work, the literature, the plan, a draft. */
type Suggestion = { icon: IconName; label: string; text: string; prefill?: boolean };
const SUGGESTIONS: Suggestion[] = [
  { icon: "calendar", label: "What is on today?", text: "What is on my day today? Tell me what needs my attention and what you suggest I do next." },
  { icon: "history", label: "Pick up where we left off", text: "Pick up where we left off: summarise the recent work in this project and propose the next step." },
  { icon: "papers", label: "Check for new papers", text: "Look for new papers on the topics I follow and tell me which are worth reading, and why." },
  { icon: "schedules", label: "Plan this week", text: "Look at this project's plan and set out the three things that matter most this week." },
  { icon: "check", label: "Review recent results", text: "Review the recent results of this project and tell me what is solid and what needs checking." },
  { icon: "pen", label: "Draft a reminder", text: "Draft a short reminder email about: ", prefill: true },
];
const INTRO =
  "I do the work you ask for in this project and remember what matters to you. Anything that would leave your computer comes to you as a draft first, and nothing is sent until you confirm.";

/** The commands the chat offers from one menu (not as chips): they run at once. The capabilities stay reachable: memory, files, library. */
const QUICK: { name: AssistantActionName; label: string }[] = [
  { name: "files", label: "Tidy files" },
  { name: "progress", label: "Progress" },
  { name: "reading", label: "Reading plan" },
  { name: "lessons", label: "Lessons" },
];
const PROJECT_KEY = "project"; // the workspace keeps the current project here
const GLOBAL = "quick"; // the main agent has one thread of its own, under no project; the project the researcher works in is passed as its focus
const ORB = 52; // the ball's size, in px (compact so it clears bottom-right action controls)
const MARGIN = 8; // the chat window keeps this far from the edges of the page
const MIN_W = 320;
const MIN_H = 340;
const DEFAULT_W = 400;
const DEFAULT_H = 600;
const MOVE_SLACK = 5; // a press that moves less than this is a click, not a drag
const RUNNING = ["running", "queued"];

type Pos = { x: number; y: number }; // the ball's top-left corner, in px from the window's top-left
type Box = { x: number; y: number; w: number; h: number }; // the chat window


function clamp(v: number, lo: number, hi: number): number {
  return Math.min(Math.max(lo, v), Math.max(lo, hi));
}

/** The page's size. Read only in the browser: the server renders this component too, and it has no window. */
const viewport = () => (typeof window === "undefined" ? { w: 1280, h: 800 } : { w: window.innerWidth, h: window.innerHeight });

const clampBall = (p: Pos): Pos => {
  const v = viewport();
  return { x: clamp(p.x, 0, v.w - ORB), y: clamp(p.y, 0, v.h - ORB) };
};

/** On a wide screen the workspace's left column (its navigation: new task, files, library, resource centre, apps) is kept clear, so this
 *  window never covers it, wherever it was left. */
const SIDEBAR_CLEAR = 300;

const clampBox = (b: Box): Box => {
  const v = viewport();
  const w = clamp(b.w, MIN_W, v.w - 2 * MARGIN);
  const h = clamp(b.h, MIN_H, v.h - 2 * MARGIN);
  const left = v.w >= 1024 ? SIDEBAR_CLEAR : MARGIN;
  return { w, h, x: clamp(b.x, left, v.w - w - MARGIN), y: clamp(b.y, MARGIN, v.h - h - MARGIN) };
};

/** The chat window beside the ball, when the user has not put it anywhere yet. */
function defaultBox(pos: Pos | null): Box {
  const v = viewport();
  if (!pos) return clampBox({ x: v.w - DEFAULT_W - 16, y: v.h - ORB - 88 - 12 - DEFAULT_H, w: DEFAULT_W, h: DEFAULT_H });
  let y = pos.y - DEFAULT_H - 12;
  if (y < MARGIN) y = pos.y + ORB + 12;
  return clampBox({ x: pos.x + ORB - DEFAULT_W, y, w: DEFAULT_W, h: DEFAULT_H });
}

/** The browser's floating window (Document Picture-in-Picture: Chrome and Edge 116 and later). It stays above every other app and can be put anywhere
 *  on the screen, so the chat can be used while another program is in front. The same chat is drawn into it; nothing is built twice. */
type PipApi = { requestWindow: (o?: { width?: number; height?: number }) => Promise<Window> };
const pipApi = (): PipApi | null =>
  typeof window === "undefined" ? null : ((window as unknown as { documentPictureInPicture?: PipApi }).documentPictureInPicture ?? null);

/** Makes the floating window look like the page: the same style sheets, and the same theme attributes (kept in step when the theme changes). */
function mirrorPage(w: Window) {
  const src = document.documentElement;
  const dst = w.document.documentElement;
  const copyAttributes = () => {
    for (const a of Array.from(dst.attributes)) if (!src.hasAttribute(a.name)) dst.removeAttribute(a.name);
    for (const a of Array.from(src.attributes)) dst.setAttribute(a.name, a.value);
  };
  copyAttributes();
  document.querySelectorAll('link[rel="stylesheet"], style').forEach((n) => {
    const c = n.cloneNode(true) as HTMLElement;
    if (c instanceof HTMLLinkElement && n instanceof HTMLLinkElement) c.href = n.href;
    w.document.head.appendChild(c);
  });
  w.document.body.style.margin = "0";
  w.document.body.className = document.body.className;
  const watch = new MutationObserver(copyAttributes);
  watch.observe(src, { attributes: true });
  w.addEventListener("pagehide", () => watch.disconnect());
}

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {}
}

/**
 * NOTE: the desktop ball (biomni_ui/companion.py) behaves like this ball and must stay the same: read docs/FLOATING_BALL.md before changing either one.
 *
 * The proactive agent, shown as a ball on every page. A click opens its chat; the ball can be dragged anywhere. The chat window moves by its
 * header and is resized from its corner; both are remembered. In the chat you talk with the agent or give it commands: the quick buttons, or
 * a sentence that starts with a command word. It runs a commanded action at once, except one that sends words outside this computer or starts
 * a task, which waits for your click; anything it suggests itself also waits for your click. Finished tasks show here even with the chat closed.
 */
type SpeechResultEvent = { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> };
type SpeechRecognitionLike = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((e: SpeechResultEvent) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
};

/** The browser's speech recognition, when the window has one (Chromium-based windows do). */
function speechCtor(): (new () => SpeechRecognitionLike) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => SpeechRecognitionLike; webkitSpeechRecognition?: new () => SpeechRecognitionLike };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/** Reads a reply aloud in the browser's voice. Markdown marks are left out, and a long reply is cut short. */
function speak(text: string, rate = 1) {
  if (!text || typeof window === "undefined" || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/[*#`_>|]/g, "").slice(0, 1200));
  u.lang = document.documentElement.lang || "zh-CN";
  u.rate = rate;
  window.speechSynthesis.speak(u);
}

/** The text of the latest reply in a thread view. */
function lastAnswer(v: AssistantView): string {
  const replies = v.messages.filter((m) => m.role === "assistant");
  return replies.length ? replies[replies.length - 1].text : "";
}

/** The preview kind of a file, from its name (the same kinds the results use). */
function artifactKind(name: string): Artifact["kind"] {
  const ext = name.slice(name.lastIndexOf(".") + 1).toLowerCase();
  if (["png", "jpg", "jpeg", "webp", "gif", "bmp"].includes(ext)) return "image";
  if (ext === "pdf") return "pdf";
  if (["mp4", "webm", "mov"].includes(ext)) return "video";
  if (["html", "htm"].includes(ext)) return "html";
  if (["csv", "tsv"].includes(ext)) return "table";
  return "text";
}

export function ProactiveAgent() {
  const { t } = useI18n();
  // /agent: the chat in a window of its own, opened by the floating ball on the desktop (biomni_ui/companion.py). It fills the window and has no ball.
  const pathname = usePathname();
  const standalone = pathname === "/agent" || pathname === "/agent/";
  const ballRef = useRef<HTMLButtonElement>(null);
  const [mounted, setMounted] = useState(false);
  const [open, setOpen] = useState(false);
  const orb = useOrb();
  // the master switch (Settings → Proactive agent): when it is off, the ball is not shown
  const [agentOn, setAgentOn] = useState(true);
  useEffect(() => {
    getProactive().then((s) => setAgentOn(s.master)).catch(() => undefined);
    const onChange = (e: Event) => setAgentOn(Boolean((e as CustomEvent<boolean>).detail));
    window.addEventListener(PROACTIVE_EVENT, onChange);
    return () => window.removeEventListener(PROACTIVE_EVENT, onChange);
  }, []);
  const [preview, setPreview] = useState<Artifact | null>(null);  // a picture or file of the chat, opened in the preview
  const [pos, setPos] = useState<Pos | null>(null); // null: the default corner, bottom right
  const [panel, setPanelState] = useState<Box | null>(null); // null: beside the ball
  const [pip, setPip] = useState<Window | null>(null); // the chat is out in the floating window (above every app) instead of in the page
  const [canFloat, setCanFloat] = useState(false); // this browser has the floating window
  const [deskBall, setDeskBall] = useState<boolean | null>(null); // null: not asked yet, and until it is the page's ball is not drawn (it would show for a moment and then go); // Settings put the ball on the whole screen (biomni_ui/companion.py): this page, on that computer, leaves its own ball out
  const [projectId, setProjectId] = useState("quick");
  const [projectNames, setProjectNames] = useState<Record<string, string>>({});
  const [view, setView] = useState<AssistantView | null>(null);
  const [seen, setSeen] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [menuOpen, setMenuOpen] = useState(false); // the commands menu next to the voice buttons
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [voiceMode, setVoiceMode] = useState<null | "chat" | "cloud">(null); // the voice chat (offline or browser) or the cloud live voice is open
  const [livePhase, setLivePhase] = useState<LivePhase>("connecting"); // the voice conversation's state (cloud or on this computer), shown as the round icon in the toolbar
  const [voiceMuted, setVoiceMuted] = useState(false); // the microphone of the voice conversation on this computer is muted
  const [settingsOpen, setSettingsOpen] = useState(false); // what the agent may do, and where: laid over the window
  const [image, setImage] = useState<{ name: string; dataUrl: string } | null>(null); // a picture waiting to go with the next message
  const [listening, setListening] = useState(false);
  const [voiceOk, setVoiceOk] = useState(false); // the window can listen (its browser has speech recognition)
  const [readAloud, setReadAloud] = useState(false); // the replies are read aloud
  const fileRef = useRef<HTMLInputElement>(null);
  const docRef = useRef<HTMLInputElement>(null);
  const [docs, setDocs] = useState<{ name: string; rel: string }[]>([]); // files waiting to go with the next message
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const voiceTurn = useRef(false); // the message on its way was spoken: its reply is read aloud
  const readRef = useRef(false); // the read-aloud setting as the replies that come back later see it
  const [voice, setVoice] = useState<VoiceView | null>(null); // the speech settings: who speaks the replies, who hears the speech, the role
  const voiceRef = useRef<VoiceView | null>(null);
  const [recordOk, setRecordOk] = useState(false); // the window can record audio for the audio API
  const recorder = useRef<Listener | null>(null); // the voice message being recorded
  const speaker = useRef<Speaker | null>(null); // reads the replies aloud
  const pendingSpeak = useRef<string | null>(null); // a reply still being written that is to be read aloud when it is complete
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const ballDrag = useRef<{ sx: number; sy: number; ox: number; oy: number; moved: boolean } | null>(null);
  const boxDrag = useRef<{ kind: "move" | "resize"; sx: number; sy: number; box: Box } | null>(null);
  const boxRef = useRef<Box | null>(null); // the window's box as last set, for saving when a drag ends
  const threadRef = useRef<string | null>(null); // the thread on screen, so the refresh keeps it

  const setPanel = (b: Box | null) => {
    boxRef.current = b;
    setPanelState(b);
  };

  // A reply about a thread of another project (the workspace changed project while it was on its way) is not shown: it would be
  // sent back to the wrong project.
  // A reread with the same content keeps the view on screen as it is: a new object would redraw the whole chat, and the input with it.
  const applyView = (v: AssistantView, pid: string) => {
    if (v.thread && v.thread.project_id !== pid) return;
    setView((prev) => (JSON.stringify(prev) === JSON.stringify(v) ? prev : v));
  };

  // Read the saved state once the page is up (nothing is read while the page is rendered on the server).
  useEffect(() => {
    setMounted(true);
    setOpen(standalone || localStorage.getItem(OPEN_KEY) === "1");
    setProjectId(localStorage.getItem(PROJECT_KEY) ?? "quick");
    setSeen(readJson<string[]>(SEEN_KEY, []));
    const savedPos = readJson<Pos | null>(POS_KEY, null);
    if (savedPos && typeof savedPos.x === "number" && typeof savedPos.y === "number") setPos(clampBall(savedPos));
    const savedBox = readJson<Box | null>(PANEL_KEY, null);
    if (savedBox && typeof savedBox.w === "number" && typeof savedBox.h === "number") setPanel(clampBox(savedBox));
    const onResize = () => {
      setPos((p) => (p ? clampBall(p) : p));
      if (boxRef.current) setPanel(clampBox(boxRef.current));
    };
    const onFocus = () => setProjectId(localStorage.getItem(PROJECT_KEY) ?? "quick");
    window.addEventListener("resize", onResize);
    window.addEventListener("focus", onFocus);
    return () => {
      window.removeEventListener("resize", onResize);
      window.removeEventListener("focus", onFocus);
    };
  }, []);

  // Client-side Next.js <Link> navigation to /agent keeps ProactiveAgent mounted; sync open state when standalone changes.
  useEffect(() => {
    if (standalone) {
      setOpen(true);
      setMenuOpen(false);
    } else {
      setOpen(localStorage.getItem(OPEN_KEY) === "1");
    }
  }, [standalone]);

  useEffect(() => setCanFloat(pipApi() !== null), []);

  // The title of the window of its own (the desktop ball finds the window by "Biomni Agent", so that stays in it; the rest follows the language).
  useEffect(() => {
    if (!standalone) return;
    const wanted = `${t("Proactive agent")} · Micro-Planet Bioscience Agent`;
    // The framework writes the page's own title (the plain marker) again after the page has loaded: the translated one is put back whenever that happens.
    const apply = () => {
      if (document.title !== wanted) document.title = wanted;
    };
    apply();
    const head = new MutationObserver(apply);
    head.observe(document.head, { childList: true, subtree: true, characterData: true });
    return () => head.disconnect();
  }, [standalone, t]);

  // Where Settings put the ball: on the whole screen, only in the page, or nowhere. Only a page opened on the computer itself leaves its ball out for the whole screen
  // (a page opened from another computer has no ball on its desktop). It looks again when the choice is changed on this page, and every few seconds.
  useEffect(() => {
    if (standalone) return;
    const local = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(window.location.hostname);
    let alive = true;
    const look = () =>
      getCompanion()
        .then((c) => alive && setDeskBall(local && c.mode === "desktop"))
        .catch(() => alive && setDeskBall(false));
    look();
    const id = window.setInterval(look, 8000);
    window.addEventListener(PROACTIVE_EVENT, look);
    return () => {
      alive = false;
      window.clearInterval(id);
      window.removeEventListener(PROACTIVE_EVENT, look);
    };
  }, [standalone]);

  // The ball on the desktop is drawn from a picture of this ball: the same shape, colours and glyph. It is sent when the look changes, and once when the page opens.
  useEffect(() => {
    if (!mounted || !agentOn || standalone) return;
    const timer = setTimeout(() => {
      const glyph = ballRef.current?.querySelector("svg");
      if (!glyph) return; // the ball is not drawn now (Settings: off): the picture of the last time stays
      orbPng(orb, glyph)
        .then(putOrbImage)
        .catch(() => undefined);
    }, 600);
    return () => clearTimeout(timer);
  }, [mounted, agentOn, standalone, orb]);

  // Out into the floating window: the chat is drawn there (same state, same functions). Closing that window puts it back in the page.
  const popOut = async () => {
    const api = pipApi();
    if (!api) return;
    try {
      const w = await api.requestWindow({ width: Math.round(boxNow.w), height: Math.round(boxNow.h) });
      mirrorPage(w);
      w.addEventListener("pagehide", () => setPip((cur) => (cur === w ? null : cur)));
      setPip(w);
      setMenuOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const dock = () => {
    pip?.close();
    setPip(null);
  };
  const pipRef = useRef<Window | null>(null);
  useEffect(() => {
    pipRef.current = pip;
  }, [pip]);
  useEffect(() => () => pipRef.current?.close(), []);
  useEffect(() => {
    if (!agentOn) pip?.close();
  }, [agentOn, pip]);
  // the chat starts at its end again after it moved between the page and the floating window
  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [pip]);

  const setOpenTo = (v: boolean) => {
    setOpen(v);
    if (standalone) return; // the window of the desktop ball is always open, and must not change what the workspace remembers
    try {
      localStorage.setItem(OPEN_KEY, v ? "1" : "0");
    } catch {}
  };

  useEffect(() => {
    threadRef.current = view?.thread?.id ?? null;
  }, [view]);


  // The voice conversation is global: it goes on while the chat window is closed (the window stays mounted, only hidden), so the chat is kept
  // loaded and looked at then too.
  const voiceOn = voiceMode !== null;
  const active = open || voiceOn;

  // The chat of the project the workspace is in: the latest thread when the window opens or the project changes.
  useEffect(() => {
    if (!active) return;
    let alive = true;
    setView(null);
    getAssistant(GLOBAL)
      .then((v) => alive && applyView(v, GLOBAL))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    listProjects()
      .then((ps) => alive && setProjectNames(Object.fromEntries(ps.map((p) => [p.id, p.name]))))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [active]);

  // Reloads the thread on screen (or the latest one), keeping the thread the user opened.
  const refresh = useCallback(() => {
    const tid = threadRef.current;
    return (tid ? getAssistantThread(GLOBAL, tid) : getAssistant(GLOBAL))
      .then((v) => applyView(v, GLOBAL))
      .catch(() => undefined);
  }, []);
  // When the window is shown again (it was put away, or the page was behind another), the chat is read at once: a hidden window does not look.
  useEffect(() => {
    const onShow = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    document.addEventListener("visibilitychange", onShow);
    return () => document.removeEventListener("visibilitychange", onShow);
  }, [refresh]);

  const looking = useRef(false); // a look by the timer is on its way: the next tick does not pile another on top of it

  const messages: AssistantMessage[] = view?.messages ?? [];
  const taskRunning = messages.some((m) => m.meta?.task && RUNNING.includes(m.meta.task.state));
  const streaming = messages.some((m) => !!m.meta?.streaming); // an answer is being written now: the chat looks again sooner (P1-1)

  // Talking: the window is the microphone and the speaker of a voice conversation, and of a reply that is read aloud, so closing it would cut either off (a conversation ends,
  // a reply is left half read). While it is so (a conversation is on, a reply is being read or is on its way to be read), in the window of the desktop ball: the ball is told
  // (every few seconds; it stops believing it a little after the window is gone), a close with the window's own button asks "leave this page?", and the header offers "keep going
  // in the background": the ball puts the window away without closing it, and a tap on the ball brings it back.
  const [speakingNow, setSpeakingNow] = useState(false); // a reply is being read aloud, or is waiting to be
  useEffect(() => {
    const id = window.setInterval(() => setSpeakingNow(Boolean(speaker.current?.speaking || pendingSpeak.current)), 700);
    return () => window.clearInterval(id);
  }, []);
  // `?keep=1` in the address makes the window count as talking (for trying the background behaviour without a microphone: see docs/FLOATING_BALL.md)
  const keepForTest = typeof window !== "undefined" && new URLSearchParams(window.location.search).has("keep");
  const talking = keepForTest || voiceMode !== null || speakingNow || (readAloud && (busy || taskRunning || streaming));
  useEffect(() => {
    if (!standalone || !talking) return;
    const tell = () => void putCompanionVoice(true).catch(() => undefined);
    tell();
    const id = window.setInterval(tell, 4000);
    const guard = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", guard);
    return () => {
      window.clearInterval(id);
      window.removeEventListener("beforeunload", guard);
      void putCompanionVoice(false).catch(() => undefined);
    };
  }, [standalone, talking]);
  useEffect(() => {
    const id = pendingSpeak.current;
    if (!id) return;
    const reply = messages.find((m) => m.id === id);
    if (reply && !reply.meta?.streaming && reply.text.trim()) {
      pendingSpeak.current = null;
      void speaker.current?.speak(reply.text);
    }
  }, [messages]);

  const finishedUnseen = messages.filter((m) => m.meta?.task && !RUNNING.includes(m.meta.task.state) && !seen.includes(m.id)).length;
  const waiting = messages.filter((m) => m.meta?.status === "pending").length;

  // A task finishes while replies are read aloud, or in the cloud voice conversation: the agent's report of it is read out (the voice chat on this computer does it itself).
  useSpokenTaskReports(messages, voiceMode !== "chat" && (readAloud || voiceMode === "cloud"), (said) => void speaker.current?.speak(said));

  // While a task runs, the chat looks again every few seconds; otherwise it looks every fifteen seconds, so a finished task shows its badge
  // even when the chat is closed.
  useEffect(() => {
    if (!mounted) return;
    // 0.7 s while an answer is being written, 2.5 s while a task runs (it was 0.6 s: the whole thread was fetched and drawn six times as often
    // as before, and the chat felt slow), 15 s otherwise. A hidden page does not look at all.
    // The page's timers slow down once the tab is behind another app; the floating window's do not, so they are used while it is open.
    const host = pip ?? window;
    const id = host.setInterval(() => {
      if ((pip ? pip.document : document).visibilityState === "hidden" || looking.current) return;
      looking.current = true;
      void refresh().finally(() => {
        looking.current = false;
      });
    }, active && streaming ? 700 : active && taskRunning ? 2500 : 15000);
    return () => host.clearInterval(id);
  }, [mounted, active, taskRunning, streaming, refresh, pip]);

  // The results on screen count as seen: the badge drops when the user has the chat open.
  useEffect(() => {
    if (!open || !view) return;
    const ids = messages.filter((m) => m.meta?.task && !RUNNING.includes(m.meta.task.state)).map((m) => m.id);
    const fresh = ids.filter((id) => !seen.includes(id));
    if (fresh.length === 0) return;
    const next = [...seen, ...fresh].slice(-300);
    setSeen(next);
    writeJson(SEEN_KEY, next);
  }, [open, view, seen, messages]);

  useLayoutEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [view?.messages.length, busy]);

  // The message box grows with what is typed, up to five lines, and shrinks again when it is sent.
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
  }, [text, open]);

  // The voice and read-aloud settings are per-computer conveniences, read once the page is up.
  useEffect(() => {
    setVoiceOk(speechCtor() !== null);
    setRecordOk(typeof MediaRecorder !== "undefined" && typeof navigator !== "undefined" && !!navigator.mediaDevices);
    getVoice()
      .then((v) => {
        setVoice(v);
        voiceRef.current = v;
      })
      .catch(() => undefined);
    let read = false;
    try {
      read = localStorage.getItem(READ_KEY) === "1";
    } catch {
      read = false;
    }
    setReadAloud(read);
    readRef.current = read;
  }, []);

  if (speaker.current === null) speaker.current = new Speaker(() => voiceRef.current);
  const serverHearing = voice?.input === "local" || voice?.input === "api"; // speech is turned into words by the server: the offline pack or the audio API

  // A reply to be read aloud: now when it is written, or when it is complete when it is still streaming in.
  const queueSpeech = (v: AssistantView) => {
    const reply = [...v.messages].reverse().find((m) => m.role === "assistant" && !m.meta?.task);
    if (!reply) return;
    if (reply.meta?.streaming || !reply.text.trim()) pendingSpeak.current = reply.id;
    else void speaker.current?.speak(reply.text);
  };

  const reloadVoice = () => {
    void getVoice()
      .then((v) => {
        setVoice(v);
        voiceRef.current = v;
      })
      .catch(() => undefined);
  };

  const stopRecording = () => {
    recorder.current?.stop();
    recorder.current = null;
    setListening(false);
  };

  // A voice message: the microphone is heard until the researcher stops talking (or presses the button again); the words are sent as a voice
  // turn marked as spoken, and the reply is read aloud.
  const voiceMessage = async () => {
    if (recorder.current) {
      recorder.current.finish();
      return;
    }
    let waited: ReturnType<typeof setTimeout> | null = null;
    const l = new Listener({
      silenceMs: 1400,
      minSpeechMs: 250,
      onUtterance: (audio) => {
        if (waited) clearTimeout(waited);
        stopRecording();
        setBusy(true);
        transcribeVoice(audio, document.documentElement.lang === "en" ? "en" : "zh")
          .then((said) => {
            const words = said.trim();
            setBusy(false);
            if (!words) return;
            voiceTurn.current = true;
            void step(() => sendAssistantMessage(GLOBAL, `[语音] ${words}`, threadRef.current, projectId));
          })
          .catch((e) => {
            setBusy(false);
            setError(e instanceof Error ? e.message : String(e));
          });
      },
      onError: (m) => setError(m),
    });
    recorder.current = l;
    setListening(true);
    try {
      await l.start();
      waited = setTimeout(() => recorder.current === l && stopRecording(), 25000); // nothing said for 25 seconds: the recording ends
    } catch (e) {
      recorder.current = null;
      setListening(false);
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  // The microphone button: a voice message through the server when it hears speech; the browser's recognition when the researcher chose it;
  // otherwise the voice chat opens at its setup, which offers the offline pack.
  const micClick = () => {
    if (serverHearing) {
      void voiceMessage();
      return;
    }
    let browserChosen = false;
    try {
      browserChosen = localStorage.getItem("voiceBrowserOk") === "1";
    } catch {
      browserChosen = false;
    }
    if (browserChosen && voiceOk) listen();
    else setVoiceMode("chat");
  };

  // One step of the chat: it sets the view the server returned, or shows why it could not run.
  const step = async (run: () => Promise<AssistantView>) => {
    setBusy(true);
    setError(null);
    const aloud = voiceTurn.current || readRef.current;
    voiceTurn.current = false;
    try {
      const v = await run();
      applyView(v, GLOBAL);
      if (aloud) queueSpeech(v);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const send = () => {
    const message = text.trim();
    if ((!message && !image && docs.length === 0) || busy) return;
    const files = docs.map((d) => d.rel);
    setText("");
    setDocs([]);
    if (image) {
      const picture = image;
      setImage(null);
      step(() => sendAssistantImage(GLOBAL, message, view?.thread?.id ?? null, picture.dataUrl, projectId, files)).catch(() => undefined);
      return;
    }
    step(() => sendAssistantMessage(GLOBAL, message, view?.thread?.id ?? null, projectId, files)).catch(() => undefined);
  };

  // A picture for the next message: PNG, JPEG or WebP, up to 6 MB (the server checks the same).
  const pickImage = (file: File | undefined) => {
    if (fileRef.current) fileRef.current.value = "";
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      setError(t("Send a PNG, JPEG or WebP picture."));
      return;
    }
    if (file.size > 6 * 1024 * 1024) {
      setError(t("The picture is larger than 6 MB."));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => setImage({ name: file.name, dataUrl: String(reader.result) });
    reader.readAsDataURL(file);
  };

  // A file for the next message: it is copied into the uploads folder (up to 100 MB) and sent with the message. A picture goes the picture way.
  const pickDocument = async (file: File | undefined) => {
    if (docRef.current) docRef.current.value = "";
    if (!file) return;
    if (["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      pickImage(file);
      return;
    }
    if (docs.length >= 5) {
      setError(t("Up to 5 files at a time."));
      return;
    }
    try {
      const up = await uploadFile(file, "assistant");
      setDocs((prev) => [...prev, { name: up.name, rel: up.rel ?? "" }]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  // Listens through the browser's speech recognition. What is heard goes into the box as it is said; when the listening stops, the words
  // are sent, and the reply is read aloud. A second press stops it early.
  const listen = () => {
    if (recRef.current) {
      recRef.current.stop();
      return;
    }
    const Ctor = speechCtor();
    if (!Ctor || busy) return;
    const base = text.trim();
    const rec = new Ctor();
    let heard = "";
    rec.lang = document.documentElement.lang || "zh-CN";
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) heard += r[0].transcript;
        else interim += r[0].transcript;
      }
      setText([base, heard + interim].filter(Boolean).join(" "));
    };
    rec.onerror = () => {
      setListening(false);
    };
    rec.onend = () => {
      recRef.current = null;
      setListening(false);
      const said = [base, heard.trim()].filter(Boolean).join(" ");
      if (!said) return;
      setText("");
      voiceTurn.current = true;
      step(() => sendAssistantMessage(GLOBAL, said, view?.thread?.id ?? null, projectId)).catch(() => undefined);
    };
    recRef.current = rec;
    setListening(true);
    try {
      rec.start();
    } catch {
      recRef.current = null;
      setListening(false);
    }
  };

  const toggleReadAloud = () => {
    const next = !readAloud;
    setReadAloud(next);
    readRef.current = next;
    try {
      localStorage.setItem(READ_KEY, next ? "1" : "0");
    } catch {
      // the setting then lasts for this visit only
    }
    if (!next) {
      pendingSpeak.current = null;
      speaker.current?.stop();
    }
  };

  // The commands run at once; the ones that need words start the sentence for the researcher, who completes and sends it.
  const command = (name: AssistantActionName) => {
    setMenuOpen(false);
    void step(() => commandAssistant(GLOBAL, name, {}, view?.thread?.id ?? null, projectId));
  };
  const prefill = (start: string) => {
    setMenuOpen(false);
    setText(start);
    inputRef.current?.focus();
  };


  // The ball: a press that does not move is a click (it opens or closes the chat); a press that moves drags the ball.
  const onBallDown = (e: ReactPointerEvent<HTMLButtonElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    ballDrag.current = { sx: e.clientX, sy: e.clientY, ox: r.left, oy: r.top, moved: false };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onBallMove = (e: ReactPointerEvent<HTMLButtonElement>) => {
    const d = ballDrag.current;
    if (!d) return;
    const dx = e.clientX - d.sx;
    const dy = e.clientY - d.sy;
    if (!d.moved && Math.hypot(dx, dy) < MOVE_SLACK) return;
    d.moved = true;
    setPos(clampBall({ x: d.ox + dx, y: d.oy + dy }));
  };
  const onBallUp = () => {
    const d = ballDrag.current;
    ballDrag.current = null;
    if (!d) return;
    if (!d.moved) {
      if (pip) {
        // the chat is in the floating window: the ball brings it back into the page
        dock();
        setOpenTo(true);
        return;
      }
      if (!open) {
        // the workspace may have changed project while the ball was closed: the chat follows the project the workspace is in now
        setProjectId(localStorage.getItem(PROJECT_KEY) ?? "quick");
      }
      setOpenTo(!open);
      return;
    }
    if (pos) writeJson(POS_KEY, pos);
  };

  // The chat window: its header moves it, its corner resizes it. Both are kept inside the page.
  const boxNow: Box = panel ?? defaultBox(pos);
  const startBox = (kind: "move" | "resize", e: ReactPointerEvent<HTMLElement>) => {
    boxDrag.current = { kind, sx: e.clientX, sy: e.clientY, box: boxNow };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const moveBox = (e: ReactPointerEvent<HTMLElement>) => {
    const d = boxDrag.current;
    if (!d) return;
    const dx = e.clientX - d.sx;
    const dy = e.clientY - d.sy;
    setPanel(clampBox(d.kind === "move" ? { ...d.box, x: d.box.x + dx, y: d.box.y + dy } : { ...d.box, w: d.box.w + dx, h: d.box.h + dy }));
  };
  const endBox = () => {
    if (!boxDrag.current) return;
    boxDrag.current = null;
    if (boxRef.current) writeJson(PANEL_KEY, boxRef.current);
  };

  if (!mounted) return null;

  const ballStyle: CSSProperties = pos ? { left: pos.x, top: pos.y } : { right: 16, bottom: 88 };
  const fill = !!pip || standalone; // the chat fills its window (the floating window or the desktop ball's window)
  const panelStyle: CSSProperties = fill
    ? { inset: 0, width: "100%", height: "100%", borderRadius: 0, border: 0 }
    : { left: boxNow.x, top: boxNow.y, width: boxNow.w, height: boxNow.h, boxShadow: "var(--shadow-lg)", display: open ? undefined : "none" };
  // Where the chat is drawn: in the page, or in the floating window.
  const place = (node: ReactElement) => (pip ? createPortal(node, pip.document.body) : node);
  const badge = waiting + finishedUnseen;
  const working = busy || taskRunning || streaming;
  const paragraphs = (s: string) => s.split("\n\n").map((part) => t(part)).join("\n\n");
  const projectName = projectId === "quick" ? t("Quick tasks") : projectNames[projectId] || projectId;
  const offline = !view && Boolean(error);
  const statusText = offline
    ? t("Offline — backend unreachable")
    : working
      ? t("Working…")
      : waiting > 0
        ? t("{n} waiting for your OK", { n: waiting })
        : t("Ready");
  // A suggestion is sent as it is written, or (when it starts a sentence the researcher completes) put into the box.
  const suggest = (s: Suggestion) => {
    if (s.prefill) {
      setText(t(s.text));
      inputRef.current?.focus();
      return;
    }
    void step(() => sendAssistantMessage(GLOBAL, t(s.text), view?.thread?.id ?? null, projectId));
  };

  return (
    <PreviewContext.Provider value={(a) => setPreview(a)}>
    <>
      {agentOn && !standalone && (
      // with the ball on the desktop this one is not shown, but it stays in the page: the picture sent to the desktop ball is drawn from it
      <div className={`fixed z-40 size-[52px] ${deskBall !== false ? "hidden" : ""}`} style={ballStyle}>
      <button
        ref={ballRef}
        type="button"
        onPointerDown={onBallDown}
        onPointerMove={onBallMove}
        onPointerUp={onBallUp}
        onPointerCancel={() => (ballDrag.current = null)}
        aria-label={t("Proactive agent")}
        aria-expanded={open}
        title={
          badge > 0
            ? t("Proactive agent: {waiting} to confirm, {unread} unread results", { waiting, unread: finishedUnseen })
            : t("Proactive agent: click to talk to it, drag to move it")
        }
        style={{ ...orbCssVars(orb), color: "var(--orb-glyph)", clipPath: orbClip(orb.shape) }}
        className={`agent-orb relative grid size-[52px] cursor-pointer touch-none select-none place-items-center text-on-accent hover:scale-[1.04] ${orb.shape === "circle" ? "rounded-full" : orb.shape === "rounded" ? "rounded-2xl" : ""}`}
      >
        <BrandMark glyph={orb.glyph} size={orb.glyph === "star" ? 35 : 42} className="relative" />
        {badge > 0 && (
          <span className="absolute -right-1 -top-1 grid min-w-5 place-items-center rounded-full bg-warn px-1 text-micro font-semibold leading-5 text-white ring-2 ring-paper">
            {badge}
          </span>
        )}
      </button>
      {!open && (orb.motion === "always" || (orb.motion === "working" && working)) && (
        orb.pulse === "ping" ? (
          <span className="agent-ping pointer-events-none absolute inset-0 rounded-full" style={{ ...orbCssVars(orb), boxShadow: "0 0 0 var(--orb-ping-w) color-mix(in srgb, var(--orb-ring) 20%, transparent)" }} aria-hidden="true" />
        ) : (
          <span className="agent-ring pointer-events-none absolute -inset-2 rounded-full border-[3px]" style={{ ...orbCssVars(orb), borderColor: "var(--orb-ring)", borderWidth: "var(--orb-ring-w)" }} aria-hidden="true" />
        )
      )}
      </div>
      )}

      {voiceOn && !open && agentOn && !standalone && (
        // The chat is closed but the voice conversation is on: a small round mark on the ball shows its state; a click on the ball opens the chat.
        <span
          aria-hidden="true"
          style={{ ...ballStyle, width: ORB, height: ORB }}
          className="pointer-events-none fixed z-40"
        >
          <span
            className={`absolute -left-1 -top-1 size-4 rounded-full ring-2 ring-paper ${
              livePhase === "speaking" ? "animate-pulse bg-accent" : livePhase === "hearing" ? "animate-ping bg-accent" : livePhase === "thinking" || livePhase === "working" ? "animate-pulse bg-accent/70" : livePhase === "error" ? "bg-warn" : "bg-accent/70"
            }`}
          />
        </span>
      )}

      {(open || voiceOn) && agentOn && place(
        <section
          aria-label={t("Proactive agent")}
          style={panelStyle}
          className={`${standalone ? "agent-still rounded-none border-0" : "agent-rise rounded-2xl border border-line"} fixed z-40 flex flex-col overflow-hidden bg-card`}
          onClickCapture={(e) => {
            // In the desktop ball's window a link (the task, a result) would replace the chat; it opens in a window of its own instead.
            if (!standalone) return;
            const a = (e.target as HTMLElement).closest("a[href]");
            if (!a) return;
            e.preventDefault();
            window.open((a as HTMLAnchorElement).href, "_blank", "noopener");
          }}
        >
          <header
            onPointerDown={(e) => {
              if (fill || (e.target as HTMLElement).closest("button, select, input, textarea, a")) return;
              startBox("move", e);
            }}
            onPointerMove={moveBox}
            onPointerUp={endBox}
            onPointerCancel={endBox}
            title={fill ? undefined : t("Drag to move the chat")}
            className={`agent-wash flex items-center gap-3 border-b border-line px-3.5 ${standalone ? "py-2" : "py-3"} ${fill ? "" : "cursor-move touch-none"}`}
          >
            <AgentMark size={standalone ? 28 : 34} />
            <div className="min-w-0 flex-1">
              {/* In the window of its own the title bar already says "Proactive agent": the header repeats neither the title nor a close button. */}
              {!standalone && <p className="text-sm font-semibold leading-tight">{t("Proactive agent")}</p>}
              <p className={`flex items-center gap-1.5 ${standalone ? "text-sm text-ink" : "mt-0.5 text-xs text-soft"}`}>
                <span className={`size-1.5 shrink-0 rounded-full ${offline ? "bg-warn" : working ? "pulse bg-accent" : waiting > 0 ? "bg-warn" : "bg-accent/60"}`} aria-hidden="true" />
                <span className="truncate" title={t("Current project: {project}", { project: projectName })}>
                  {projectName} · {statusText}
                </span>
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-0.5">
              {standalone && !pip && (
                <button
                  type="button"
                  onClick={() => {
                    window.location.assign("/");
                  }}
                  className="mr-1 inline-flex items-center gap-1 rounded-md border border-line bg-paper px-2 py-1 text-xs font-medium text-ink transition hover:border-accent"
                  title={t("Back to the workspace")}
                >
                  ← {t("Back to the workspace")}
                </button>
              )}
              <IconButton icon="settings" label={t("What the agent may do")} onClick={() => setSettingsOpen((v) => !v)} size={15} />
              <IconButton icon="plus" label={t("New conversation")} onClick={() => step(() => startAssistantThread(GLOBAL))} size={15} />
              {standalone && talking && (
                <IconButton icon="dock" label={t("Keep going in the background")} onClick={() => void hideCompanionWindow().catch(() => undefined)} size={15} />
              )}
              {(canFloat || pip) && !standalone && (
                <IconButton
                  icon={pip ? "dock" : "popout"}
                  label={pip ? t("Back into the page") : t("Float above all apps")}
                  onClick={() => (pip ? dock() : void popOut())}
                  size={15}
                />
              )}
              {!standalone && <IconButton icon="close" label={t("Minimise")} onClick={() => (pip ? dock() : setOpenTo(false))} size={15} />}
            </div>
          </header>

          <div ref={listRef} className="min-h-0 flex-1 space-y-3.5 overflow-y-auto px-3.5 py-4">
            {view !== null && messages.length === 0 && (
              <div className="space-y-4">
                <div className="flex items-start gap-2.5">
                  <AgentMark size={28} />
                  <p className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-line bg-paper px-3.5 py-2.5 text-[13px] leading-relaxed text-ink">{t(INTRO)}</p>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {SUGGESTIONS.map((s) => (
                    <SuggestionChip key={s.label} icon={s.icon} label={t(s.label)} disabled={busy} onClick={() => suggest(s)} />
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) => (
              <MessageView
                key={m.id}
                m={m}
                t={t}
                paragraphs={paragraphs}
                showAvatar={m.role === "assistant" && messages[i - 1]?.role !== "assistant"}
                onChanged={(v) => setView(v)}
                onError={(msg) => setError(msg)}
              />
            ))}
            {busy && (
              <div className="flex items-start gap-2.5">
                <AgentMark size={24} />
                <div className="rounded-2xl rounded-tl-md border border-line bg-paper px-3.5 py-1">
                  <TypingDots label={t("Thinking…")} />
                </div>
              </div>
            )}
            {error && (
              <p role="alert" className="rounded-xl border border-warn/30 bg-warn/10 px-3 py-2 text-xs leading-relaxed text-warn">
                {error}
              </p>
            )}
          </div>

          <AgentActivitySection projectId={projectId} />

          <div className="border-t border-line bg-panel px-3.5 pb-3 pt-2">
            {messages.length > 0 && (
              <div className="-mx-0.5 mb-2 flex gap-1.5 overflow-x-auto px-0.5 pb-0.5 pr-6 [mask-image:linear-gradient(to_right,#000_86%,transparent)] [scrollbar-width:none]">
                {SUGGESTIONS.map((s) => (
                  <SuggestionPill key={s.label} icon={s.icon} label={t(s.label)} disabled={busy} onClick={() => suggest(s)} />
                ))}
              </div>
            )}
            {docs.map((d, i) => (
              <div key={`${d.rel}-${i}`} className="mb-2 flex items-center gap-2 rounded-xl border border-line bg-card px-2 py-1.5 text-xs text-soft">
                <Icon name="files" size={13} />
                <span className="min-w-0 flex-1 truncate">{d.name}</span>
                <button type="button" onClick={() => setDocs((prev) => prev.filter((_, j) => j !== i))} aria-label={t("Remove the file")} className="grid size-6 place-items-center rounded-md hover:bg-paper hover:text-ink">
                  <Icon name="close" size={12} />
                </button>
              </div>
            ))}
            {image && (
              <div className="mb-2 flex items-center gap-2 rounded-xl border border-line bg-card px-2 py-1.5 text-xs text-soft">
                <img src={image.dataUrl} alt="" className="size-8 rounded-lg object-cover" />
                <span className="min-w-0 flex-1 truncate">{image.name}</span>
                <button type="button" onClick={() => setImage(null)} aria-label={t("Remove the picture")} className="grid size-6 place-items-center rounded-md hover:bg-paper hover:text-ink">
                  <Icon name="close" size={12} />
                </button>
              </div>
            )}
            <form
              className="rounded-2xl border border-line bg-paper p-2 focus-within:border-accent focus-within:ring-4 focus-within:ring-accent/15"
              onSubmit={(e) => {
                e.preventDefault();
                send();
              }}
            >
              <textarea
                ref={inputRef}
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    send();
                  }
                }}
                rows={1}
                maxLength={2000}
                placeholder={t("Write a message…")}
                aria-label={t("Write a message…")}
                className="block max-h-32 min-h-7 w-full resize-none bg-transparent px-2 py-1 text-[13.5px] leading-6 outline-none placeholder:text-soft/70"
              />
              <div className="mt-1 flex items-center justify-between gap-2">
                <div className="flex items-center gap-0.5">
                  <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => pickImage(e.target.files?.[0])} />
                  <IconButton icon="image" label={t("Attach a picture")} disabled={busy} onClick={() => fileRef.current?.click()} />
                  <input ref={docRef} type="file" className="hidden" onChange={(e) => void pickDocument(e.target.files?.[0])} />
                  <IconButton icon="files" label={t("Attach a file")} disabled={busy} onClick={() => docRef.current?.click()} />
                  <IconButton
                    icon={listening ? "stop" : "mic"}
                    label={listening ? t("Stop listening") : t("Voice input")}
                    on={listening}
                    hot={listening}
                    disabled={busy && !listening}
                    onClick={micClick}
                  />
                  {voiceMode !== null ? (
                    // The voice conversation is on (it takes place in this chat, there is no page of its own): a round icon that moves with it. A click ends it.
                    <button type="button" onClick={() => setVoiceMode(null)} title={t("End voice chat")} aria-label={t("End voice chat")} className="relative grid size-8 shrink-0 place-items-center rounded-lg">
                      <span
                        aria-hidden="true"
                        className={`absolute inset-1.5 rounded-full ${
                          livePhase === "speaking" ? "animate-pulse bg-accent/50" : livePhase === "hearing" ? "animate-ping bg-accent/60" : livePhase === "thinking" || livePhase === "working" ? "animate-pulse bg-accent/40" : livePhase === "error" ? "bg-warn/50" : "bg-accent/25"
                        }`}
                      />
                      <span aria-hidden="true" className="relative size-3.5 rounded-full bg-accent" />
                    </button>
                  ) : (
                    <IconButton icon="wave" label={t("Voice chat")} on={voiceMode === "chat"} onClick={() => {
                      setLivePhase("connecting");
                      setVoiceMuted(false);
                      setVoiceMode(voice?.live_keys_set?.[voice.live_provider] && voice.live_mode === "cloud" ? "cloud" : "chat");
                    }} />
                  )}
                  {voiceMode === "chat" && (
                    <IconButton icon={voiceMuted ? "speaker_off" : "mic"} label={voiceMuted ? t("Unmute the microphone") : t("Mute the microphone")} on={voiceMuted} hot={voiceMuted} onClick={() => setVoiceMuted((v) => !v)} />
                  )}
                  <IconButton icon={readAloud ? "speaker" : "speaker_off"} label={t("Read the replies aloud")} on={readAloud} onClick={toggleReadAloud} />
                  <div className="relative">
                    <IconButton icon="skills" label={t("Commands")} expanded={menuOpen} disabled={busy} onClick={() => setMenuOpen((v) => !v)} />
                    {menuOpen && (
                      <div role="menu" className="agent-rise absolute bottom-full left-0 z-10 mb-1.5 w-48 space-y-0.5 rounded-xl border border-line bg-card p-1">
                        {QUICK.map((c) => (
                          <button key={c.name} type="button" role="menuitem" onClick={() => command(c.name)} className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-ink hover:bg-accent-soft">
                            {t(c.label)}
                          </button>
                        ))}
                        <div className="my-1 border-t border-line" />
                        <button type="button" role="menuitem" onClick={() => prefill(t("Note: "))} className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-ink hover:bg-accent-soft">
                          {t("Take a note")}
                        </button>
                        <button type="button" role="menuitem" onClick={() => prefill(t("Find new papers about: "))} className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-ink hover:bg-accent-soft">
                          {t("Find papers")}
                        </button>
                        <button type="button" role="menuitem" onClick={() => prefill(t("Start a task: "))} className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-ink hover:bg-accent-soft">
                          {t("Start a task")}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={busy || (!text.trim() && !image && docs.length === 0)}
                  aria-label={t("Send")}
                  title={t("Send")}
                  className="grid size-8 shrink-0 place-items-center rounded-full bg-accent text-on-accent shadow-sm disabled:opacity-35"
                >
                  <Icon name="send" size={15} />
                </button>
              </div>
            </form>
          </div>

          {/* The voice conversation on this computer draws nothing either (but a setup note when hearing is not set up): what is said is in the chat. */}
          {voiceMode === "chat" && (
            <VoiceChat
              voice={voice}
              threadId={view?.thread?.id ?? null}
              focus={projectId}
              messages={messages}
              muted={voiceMuted}
              onClose={() => setVoiceMode(null)}
              onThread={() => void refresh()}
              onChanged={() => void refresh()}
              onVoiceChanged={reloadVoice}
              onStatus={(p, err) => {
                setLivePhase(p);
                if (err) setError(err);
              }}
            />
          )}

          {/* The cloud live voice draws nothing: it runs in the background, and its state is the round icon in the toolbar. */}
          {voiceMode === "cloud" && view !== null && (
            <LiveVoice
              projectId={GLOBAL}
              threadId={view?.thread?.id ?? ""}
              onChanged={() => void refresh()}
              onStatus={(p, err) => {
                setLivePhase(p);
                if (err) setError(err);
              }}
            />
          )}

          {settingsOpen && (
            <div className="absolute inset-0 z-10 bg-card">
              <AgentSettingsPanel onClose={() => setSettingsOpen(false)} />
            </div>
          )}

          {!fill && <div
            role="separator"
            aria-label={t("Resize the chat")}
            title={t("Resize the chat")}
            onPointerDown={(e) => startBox("resize", e)}
            onPointerMove={moveBox}
            onPointerUp={endBox}
            onPointerCancel={endBox}
            className="absolute bottom-0 right-0 z-20 grid size-3.5 cursor-nwse-resize touch-none place-items-end p-0.5 text-soft/50"
          >
            <svg width="9" height="9" viewBox="0 0 10 10" aria-hidden="true">
              <path d="M9 1 1 9M9 5 5 9" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" fill="none" />
            </svg>
          </div>}
        </section>
      )}
    </>
    {preview && place(<FilePreview files={[preview]} index={0} onIndex={() => undefined} onClose={() => setPreview(null)} />)}
    </PreviewContext.Provider>
  );
}

/** One message. The researcher's words are a green bubble; the agent's are a paper bubble, then what it did: a task card, a confirmation card
 *  (nothing happens before the click), or a short tag for an action that ran. */
function MessageView({
  m,
  t,
  paragraphs,
  showAvatar,
  onChanged,
  onError,
}: {
  m: AssistantMessage;
  t: T;
  paragraphs: (s: string) => string;
  showAvatar: boolean;
  onChanged: (v: AssistantView) => void;
  onError: (msg: string) => void;
}) {
  const meta = m.meta ?? {};
  const action = meta.action ?? null;
  const status = meta.status ?? "none";
  const task = meta.task ?? null;
  const previewOpen = usePreview();  // the panel's preview (see ProactiveAgent)
  const act = (fn: () => Promise<AssistantView>) =>
    fn()
      .then(onChanged)
      .catch((e) => onError(e instanceof Error ? e.message : String(e)));

  if (m.role === "user") {
    const attached = Array.isArray(meta.attachments) ? (meta.attachments as { name: string; path: string; kind: string }[]) : [];
    const words = (typeof meta.shown === "string" ? meta.shown : m.text).replace(/^\[语音\]\s*/, "");
    const url = (p: string, download = false) => `${apiBase()}/api/files?p=${encodeURIComponent(p)}${download ? "&download=true" : ""}`;
    const openFile = (a: { name: string; path: string; kind: string }) => {
      const file: Artifact = { name: a.name, path: a.path, kind: artifactKind(a.name) };
      if (previewOpen) previewOpen(file);
      else window.open(url(a.path), "_blank", "noopener");
    };
    return (
      <div className="agent-rise flex flex-col items-end gap-1.5">
        {attached.length > 0 && (
          <div className="flex max-w-[86%] flex-wrap justify-end gap-1.5">
            {attached.map((a) =>
              a.kind === "picture" ? (
                <button key={a.path} type="button" onClick={() => openFile(a)} className="block" title={a.name}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={url(a.path)} alt={a.name} className="max-h-48 max-w-[260px] rounded-xl border border-line object-cover" />
                </button>
              ) : (
                <button key={a.path} type="button" onClick={() => openFile(a)} className="inline-flex max-w-[260px] items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-accent hover:underline">
                  <Icon name="files" size={12} />
                  <span className="truncate">{a.name}</span>
                </button>
              ),
            )}
          </div>
        )}
        {words && (
          <div className="max-w-[86%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent px-3.5 py-2 text-[13.5px] leading-relaxed text-on-accent">{t(words)}</div>
        )}
      </div>
    );
  }

  // A task (commanded, or the agent's own turn in the chat) shows its card: the state, then the answer. The sentence written before it is left out.
  const hideText = ((action?.by === "user" && (action.name === "task" || action.name === "digest")) || !!task) && status !== "failed";
  const speech = /^【([^】]+)】/.exec(m.text ?? "");
  const writing = meta.streaming && !m.text;
  const showText = Boolean(m.text) && !hideText;
  return (
    <div className="agent-rise flex items-start gap-2.5">
      {showAvatar ? <AgentMark size={24} /> : <span className="w-6 shrink-0" aria-hidden="true" />}
      <div className="min-w-0 flex-1 space-y-2">
        {(writing || showText) && (
          <div className="rounded-2xl rounded-tl-md border border-line bg-paper px-3.5 py-2.5 text-[13.5px] leading-relaxed text-ink">
            {writing ? (
              <TypingDots label={t("Writing the answer")} />
            ) : speech ? (
              // a discussion speech ("【role】 text") shows its role as a label, then its text
              <div className="space-y-1.5">
                <span className="inline-block rounded-full bg-accent-soft px-2 py-0.5 text-micro font-semibold text-accent">{speech[1]}</span>
                <div className="[&_.md]:text-[13.5px] [&_.md]:leading-[1.7]">
                  <ChatMarkdown>{paragraphs(m.text.replace(/^【[^】]+】\s*/, ""))}</ChatMarkdown>
                </div>
              </div>
            ) : (
              <div className="[&_.md]:text-[13.5px] [&_.md]:leading-[1.7]">
                <ChatMarkdown>{paragraphs(m.text)}</ChatMarkdown>
              </div>
            )}
          </div>
        )}
        {action && status === "done" && <ActionTag ok>{t(action.label)}</ActionTag>}
        {action && status === "failed" && <ActionTag ok={false}>{t(action.label)}</ActionTag>}
        {(status === "done" || status === "failed") && meta.result && meta.result !== m.text && (
          <p className={`whitespace-pre-wrap px-1 text-xs leading-relaxed ${status === "failed" ? "text-warn" : "text-soft"}`}>{paragraphs(meta.result)}</p>
        )}
        {task && <TaskCard task={task} title={meta.title} link={meta.link} t={t} paragraphs={paragraphs} />}
        {!task && meta.link && status === "done" && (
          <a href={meta.link} className="inline-flex items-center gap-1 px-1 text-xs font-medium text-accent hover:underline">
            {t("Open the task")}
            <Icon name="arrow" size={12} />
          </a>
        )}
        {action && status === "pending" && (
          <ProposalCard action={action} t={t} onConfirm={() => act(() => confirmAssistantAction(m.id))} onCancel={() => act(() => cancelAssistantAction(m.id))} />
        )}
        {status === "cancelled" && <p className="px-1 text-xs text-soft">{t("Cancelled")}</p>}
      </div>
    </div>
  );
}
