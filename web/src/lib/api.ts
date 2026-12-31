import { tr } from "@/lib/i18n";

/** Where the backend is. On this computer it is 127.0.0.1; when the page was opened from another device (remote access, Settings → Connections),
 *  the backend is on the same address the page came from, on port 8765. NEXT_PUBLIC_API overrides both. */
export function apiBase(): string {
  if (typeof window !== "undefined") {
    const runtimeApi = (window as unknown as { __MPB_API__?: string }).__MPB_API__;
    if (runtimeApi) return runtimeApi;
  }
  if (process.env.NEXT_PUBLIC_API) return process.env.NEXT_PUBLIC_API;
  if (typeof window === "undefined") return "http://127.0.0.1:8765";
  const h = window.location.hostname;
  if (h === "" || h === "localhost" || h === "127.0.0.1" || h === "[::1]" || h === "::1") return "http://127.0.0.1:8765";
  return `http://${h}:8765`;
}

/** The access token for remote access. It is typed once on each other device and kept in that browser. */
export const ACCESS_TOKEN_KEY = "biomniAccessToken";
export function accessToken(): string | null {
  try {
    return localStorage.getItem(ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
}
export function setAccessToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(ACCESS_TOKEN_KEY, token);
    else localStorage.removeItem(ACCESS_TOKEN_KEY);
  } catch {}
}
function authHeaders(): Record<string, string> {
  const t = accessToken();
  return t ? { "X-Biomni-Token": t } : {};
}
/** A URL a browser loads by itself (an image, a file, a download) cannot send headers, so the token goes in the address. */
export function withToken(url: string): string {
  const t = accessToken();
  if (!t) return url;
  return `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(t)}`;
}
/** A fetch that always sends the access token. */
function http(url: string, init: RequestInit = {}): Promise<Response> {
  return fetch(url, { ...init, headers: { ...authHeaders(), ...((init.headers as Record<string, string>) ?? {}) } });
}

export type ToolResult = { title: string; url: string; domain: string; snippet: string };
export type PlanStep = { text: string; status: "todo" | "done" | "failed" };
export type Artifact = { name: string; path: string; kind: "image" | "video" | "pdf" | "table" | "html" | "text"; mtime?: number; size?: number; /** result or working material (lib/artifact-role.ts); set where the answer is known */ role?: "final" | "intermediate" };

type Base = { seq: number; ts: number; /** set on the steps a sub-agent made: the id of its "subagent" card */ sub?: string };
export type AgentEvent = Base &
  (
    | { type: "status"; state: "starting" | "retrieving" | "running" }
    | { type: "notice"; text: string; check?: boolean; kind?: "verification" | "delivery" | "plan_check" | "routing" | "tier" | "internal"; problems?: (string | DeliveryProblem)[]; checked?: CheckedCounts; plan_check?: { met: number; total: number; open: string[] } }
    | { type: "tools"; tools: string[]; libraries: string[]; data_lake: string[]; know_how?: string[] }
    | { type: "plan"; steps: PlanStep[]; file?: string; artifacts?: Artifact[] } // the plan file it is written to
    | { type: "reasoning"; text: string }
    | { type: "tool"; tool: string; query?: string; results?: ToolResult[]; text?: string }
    | { type: "code"; language: string; code: string; elapsed?: number }
    | { type: "observation"; text: string; files: string[]; artifacts?: Artifact[]; elapsed?: number }
    | { type: "answer"; text: string; fallback?: boolean; quick?: boolean; checks?: AnswerChecks }
    | { type: "review"; text: string }
    | { type: "feedback"; vote: "up" | "down" | null }
    | { type: "rating"; score: number | null; comment: string }
    | { type: "llm"; model: string; effort: string | null; seconds: number; input_tokens: number | null; output_tokens: number | null; reasoning_tokens: number | null; cached_tokens?: number | null; calls?: number; context?: LlmContext | null }
    | { type: "suggestions"; items: string[] }
    | { type: "ask"; question: string; options: string[] }
    | { type: "permission"; id: string; tool: string; title: string; choices: string[]; impact?: string }
    | { type: "subagent"; id: string; status: "running" | "done" | "failed"; task?: string; title?: string; steps?: number; seconds?: number; answer?: string }
    | { type: "steer"; text: string }
    | { type: "deliver"; files: string[]; artifacts?: Artifact[] } // the files the task hands over as its result
    | { type: "attachments"; files: { name: string; path: string; kind?: string; size?: number }[] } // files attached by the user when submitting the prompt
    | { type: "error"; message: string }
    | { type: "cancelled" }
    | { type: "done" }
    | { type: "draft"; text: string }
  );

/** What one model call carried, in estimated tokens by part (see context_breakdown in agent/native_agent.py). */
export type LlmContext = {
  system: number;
  tools: number;
  messages: number;
  tool_calls: number;
  tool_results: number;
  /** what the conversation would take without the shortening of the view: the compression is full_history against the parts above */
  full_history: number;
  tokenizer: string;
};

export type Health = {
  /** Changes with every start of the backend (the workspace opens on its home after a start). */
  boot?: string;
  version?: string;
  ok: boolean;
  setup?: string | null;
  agent_ready: boolean;
  agent_error: string | null;
  busy: boolean;
  source: string | null;
  model: string;
  tool_retriever: boolean;
  commercial_mode: boolean;
  r_available?: boolean;  // the `r` tool can run: Rscript was found (the PATH, or under Program Files)
  data_schema?: number;
  schema?: number;
};

export type ConversationSummary = { id: string; title: string; created: number; updated: number; project_id?: string; status?: string | null; archived?: number; pinned?: number; unread?: number };
export type TaskRecord = { id: string; prompt: string; created: number; status: string; events: AgentEvent[] };
export type Conversation = ConversationSummary & { tasks: TaskRecord[] };

async function json<T>(r: Response): Promise<T> {
  if (r.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event("biomni:auth"));
  if (!r.ok) {
    let detail = `HTTP ${r.status}`;
    try {
      detail = (await r.json()).detail ?? detail;
    } catch {}
    throw new Error(detail);
  }
  return r.json();
}

const get = <T,>(path: string) => http(`${apiBase()}${path}`, { cache: "no-store" }).then((r) => json<T>(r));
const send = <T,>(method: string, path: string, body?: unknown) =>
  http(`${apiBase()}${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  }).then((r) => json<T>(r));

export const getHealth = () => get<Health>("/api/health");
export type DoctorCheck = {
  id: string;
  label: string;
  status: "ok" | "warn" | "fail";
  detail: string;
  fix: string;
  /** The translation key of the detail, and its values. */
  key: string;
  vars: Record<string, string | number>;
  /** The pip names this row can install, when some are missing. */
  install: string[];
};
export type DoctorReport = { status: "ok" | "warn" | "fail"; checks: DoctorCheck[] };
export const getDoctor = () => get<DoctorReport>("/api/doctor");
export type StorageItem = { key: string; label: string; bytes: number; files: number };
export type StoragePath = { key: string; label: string; path: string };
export type StorageUsage = { total_bytes: number; items: StorageItem[]; paths?: StoragePath[] };
export const getStorage = () => get<StorageUsage>("/api/storage");
export type LogFile = { name: string; bytes: number; modified: number };
export const listLogs = () => get<{ logs: LogFile[] }>("/api/logs");
export const readLog = (name: string, lines = 200) =>
  get<{ name: string; bytes: number; truncated: boolean; lines: string[] }>(`/api/logs/${encodeURIComponent(name)}?lines=${lines}`);
export const listConversations = () => get<ConversationSummary[]>("/api/conversations");
export const getConversation = (id: string) => get<Conversation>(`/api/conversations/${id}`);
export const deleteConversation = (id: string) => send<{ ok: boolean }>("DELETE", `/api/conversations/${id}`);
export const renameConversation = (id: string, title: string) =>
  send<{ ok: boolean }>("PATCH", `/api/conversations/${id}`, { title });
export type PlanDraftResult = { simple: boolean; questions: string[]; plan: string[] };
export const draftPlan = (prompt: string, conversationId: string | null, mode?: "plan" | "auto") =>
  send<PlanDraftResult>("POST", "/api/plan", { prompt, conversation_id: conversationId, mode });
export const createTask = (
  prompt: string,
  conversationId: string | null,
  approval?: { plan: string[]; answers: [string, string][] },
  mentions?: { kind: string; id: string }[],
  projectId?: string,
  mode?: "plan" | "auto",
  agentId?: string | null,
  subagents?: "off" | "auto" | "fast",
  subagentCount?: number,
  draftScope?: string,
) =>
  send<{ id: string; conversation_id: string }>("POST", "/api/tasks", {
    prompt,
    conversation_id: conversationId,
    draft_scope: conversationId ? null : draftScope ?? null,
    approval,
    mentions: mentions ?? [],
    project_id: projectId,
    mode: mode ?? "plan",
    agent_id: agentId || null,
    subagents: subagents ?? "auto",
    subagent_count: subagentCount ?? null,
  });
export const cancelTask = (id: string) => send<{ ok: boolean }>("POST", `/api/tasks/${id}/cancel`);
/** Removes this question and the answers after it, so the question can be sent again edited. Refused (409) while a task is running. */
export const truncateTask = (id: string) => send<{ ok: boolean; removed: number }>("POST", `/api/tasks/${id}/truncate`);
/** A message to the task that is running now; the agent reads it at its next step. Rejects (409) when the task is not running. */
export const steerTask = (id: string, text: string) => send<{ ok: boolean }>("POST", `/api/tasks/${id}/steer`, { text });
export const reviewTask = (id: string) => send<AgentEvent>("POST", `/api/tasks/${id}/review`);
export const suggestTask = (id: string) => send<AgentEvent>("POST", `/api/tasks/${id}/suggest`);
/** A reusable skill drafted from a finished task. It is saved only after the user reviews it (createSkill). */
export const skillDraft = (id: string) =>
  send<{ title: string; description: string; category: string; when_to_use: string; avoid: string; body: string }>("POST", `/api/tasks/${id}/skill-draft`);
export const fileUrl = (path: string) => withToken(`${apiBase()}/api/files?p=${encodeURIComponent(path)}`);
/** The whole conversation as a zip for audit and repeat (manifest, transcript, every event, the code steps and their outputs, the result files). */
export const auditExportUrl = (conversationId: string) => withToken(`${apiBase()}/api/conversations/${encodeURIComponent(conversationId)}/audit`);

// ---- research films (made in the background by the backend; see lib/research-video.ts) ----
export const startFilm = (conversationId: string, kind: "explain" | "replay", variant: "adapted" | "standard", language: "en" | "zh", voice = "auto") =>
  send<import("@/lib/research-video").FilmJob>("POST", `/api/conversations/${conversationId}/film`, { kind, variant, language, voice });
export const listFilms = (conversationId: string) => get<{ films: import("@/lib/research-video").FilmJob[] }>(`/api/conversations/${conversationId}/films`);
export const filmVoices = () => get<{ voices: Record<string, boolean> }>("/api/films/voices");
/** Stops a film that is being made, or deletes a finished one. */
export const cancelOrDeleteFilm = (id: string) => send<{ ok: boolean; state: string }>("DELETE", `/api/films/${id}`);
export const filmUrl = (id: string, what: "player" | "sources", download = false) =>
  withToken(`${apiBase()}/api/films/${id}/${what}${download ? "?download=true" : ""}`);
/** The step-by-step replay of a session as one HTML file that plays by itself (to send to someone). */
export const replayFileUrl = (conversationId: string, lang: "" | "en" | "zh" = "", download = true) =>
  withToken(`${apiBase()}/api/conversations/${conversationId}/replay-file?${lang ? `lang=${lang}&` : ""}${download ? "download=true" : ""}`);
/** The film component: its libraries and the narration voice, downloaded on request (it is not part of the app, so that the app stays small). */
export const getFilmComponent = () => get<import("@/lib/research-video").FilmComponent>("/api/film-component");
export const installFilmComponent = () => send<import("@/lib/research-video").FilmComponent["job"]>("POST", "/api/film-component/install");
export const cancelFilmComponentInstall = () => send<{ cancelled: boolean }>("DELETE", "/api/film-component/install");
export const removeFilmComponent = () => send<import("@/lib/research-video").FilmComponent>("DELETE", "/api/film-component");
/** A few seconds of a voice, as a blob URL to play, and the voice that really spoke (the one chosen may have been unavailable). */
export async function filmVoiceSample(engine: string, language: string): Promise<{ url: string; voice: string }> {
  const r = await http(`${apiBase()}/api/films/voice-sample`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ engine, language }) });
  if (!r.ok) {
    let detail = `HTTP ${r.status}`;
    try {
      detail = (await r.json()).detail ?? detail;
    } catch {}
    throw new Error(detail);
  }
  return { url: URL.createObjectURL(await r.blob()), voice: r.headers.get("X-Voice") ?? engine };
}

const TERMINAL = new Set(["done", "error", "cancelled"]);

/** Subscribe to a task's events. EventSource reconnects with Last-Event-ID on its own. */
export function subscribe(
  id: string,
  onEvent: (e: AgentEvent) => void,
  onConnectionLost: () => void,
  from = 0,
): () => void {
  const es = new EventSource(withToken(`${apiBase()}/api/tasks/${id}/events${from ? `?from=${from}` : ""}`));
  es.onmessage = (m) => {
    const ev = JSON.parse(m.data) as AgentEvent;
    onEvent(ev);
    if (TERMINAL.has(ev.type)) es.close();
  };
  es.onerror = () => {
    if (es.readyState === EventSource.CLOSED) onConnectionLost();
  };
  return () => es.close();
}

/** After a stream fails: is the task still known to the backend? The backend answers 404 for a task that has finished,
 *  was evicted, or was lost in a restart. A network failure counts as "still there", so the caller keeps the connection message. */
export async function taskStillKnown(id: string): Promise<boolean> {
  const ctl = new AbortController();
  try {
    const r = await fetch(withToken(`${apiBase()}/api/tasks/${id}/events?from=0`), { signal: ctl.signal, cache: "no-store" });
    ctl.abort();
    return r.status !== 404;
  } catch {
    return true;
  }
}

export { collectSources, type Source } from "./citations";

export type Skill = {
  id: string;
  source: "builtin" | "mine";
  enabled: boolean;
  title: string;
  description: string;
  category: string;
  when_to_use: string;
  avoid: string;
  uses: string;
  chain: string;
  /** "" or "active" (in use), "candidate" (drafted from a well-rated task, waiting to prove itself). Retired skills are not listed. */
  status?: string;
  source_task?: string;
  body: string;
};
export type SkillInput = Partial<Omit<Skill, "source" | "enabled">>;

export const listSkills = () => get<Skill[]>("/api/skills");
/** How often each skill was loaded by the agent (counts only). */
export const skillCallCounts = () => get<{ items: { name: string; count: number }[] }>("/api/call-counts?kind=skill&limit=100");
export const getSkill = (id: string) => get<Skill>(`/api/skills/${id}`);
export const createSkill = (s: SkillInput) => send<Skill>("POST", "/api/skills", s);
export const updateSkill = (id: string, s: SkillInput) => send<Skill>("PUT", `/api/skills/${id}`, s);
export const deleteSkill = (id: string) => send<{ ok: boolean }>("DELETE", `/api/skills/${id}`);
export const toggleSkill = (id: string, enabled: boolean) =>
  send<{ ok: boolean }>("PATCH", `/api/skills/${id}`, { enabled });
export const importSkill = (url: string) => send<Skill>("POST", "/api/skills/import", { url });
export const uploadSkill = (filename: string, text: string) => send<Skill>("POST", "/api/skills/upload", { filename, text });

/** The curated community library: skill collections (installable), tools and reference lists (for reference only). */
export type CommunityEntry = {
  id: string;
  kind: "skills" | "tools" | "lists";
  name: string;
  repo: string;
  url: string;
  branch?: string;
  description: string;
  license: string;
  last_changed: string;
  archived: boolean;
  skill_count?: number;
  keywords: string[];
  note: string;
};
export type CommunityFile = { path: string; folder: string; url: string };
export const githubTokenState = () => get<{ set: boolean }>("/api/credentials/github");
export const setGithubToken = (token: string | null) => send<{ set: boolean }>("PUT", "/api/credentials/github", { token });
export type SkillUpdate = { skill_id: string; title: string; current_commit: string | null; latest_commit: string | null; changed: boolean };
export const checkSkillUpdates = () => get<{ updates: SkillUpdate[] }>("/api/skill-updates");
export const applySkillUpdates = (ids: string[]) => send<{ updated: string[] }>("POST", "/api/skill-updates/apply", { ids });

export type ScheduleKind = "every" | "daily" | "weekly" | "monthly" | "once";
export type ScheduleSpec = {
  kind: ScheduleKind;
  minutes?: number;
  time?: string;
  weekdays?: number[];
  day?: number;
  date?: string;
  until?: string;
};
export type ScheduleRun = { time: number; status: "started" | "test" | "failed" | "missed"; task_id?: string; conversation_id?: string; detail?: string; late_seconds?: number };
/** Where a schedule's runs are kept: a project of its own (the default), a project the user chose, or the one Scheduled project several tasks share. */
export type ScheduleProjectMode = "own" | "existing" | "shared";
export type Schedule = {
  id: string;
  name: string;
  prompt: string;
  project_id: string;
  project_mode?: ScheduleProjectMode;
  /** The name of the project the runs go to; empty when it is made at the next run. */
  project_name?: string;
  own_project?: string;
  schedule: ScheduleSpec;
  enabled: boolean;
  next_run: number | null;
  last_run: number | null;
  last_task_id: string | null;
  last_conversation_id: string | null;
  last_status: string;
  fail_streak?: number;
  history?: ScheduleRun[];
};
export type ScheduleInput = {
  name: string;
  prompt: string;
  project_id?: string | null;
  project_mode?: ScheduleProjectMode | null;
  kind: ScheduleKind;
  minutes?: number | null;
  time?: string | null;
  weekdays?: number[] | null;
  day?: number | null;
  date?: string | null;
  until?: string | null;
  enabled: boolean;
};
export const listSchedules = () => get<Schedule[]>("/api/schedules");
/** When the switched-on schedules will run in the next days, soonest first. */
export const upcomingScheduleRuns = (days = 14) => get<{ runs: { job_id: string; name: string; at: number }[] }>(`/api/schedules/upcoming?days=${days}`);
export type SchedulerStatus = { running: boolean; started: number | null; checked: number | null; error: string | null; waiting: string | null; overdue: { id: string; name: string; due: number }[] };
/** Whether the scheduler is looking, when it last did, and which jobs are overdue. */
export const schedulerStatus = () => get<SchedulerStatus>("/api/schedules/status");
export const createSchedule = (s: ScheduleInput) => send<Schedule>("POST", "/api/schedules", s);
export const updateSchedule = (id: string, s: ScheduleInput) => send<Schedule>("PUT", `/api/schedules/${id}`, s);
export const deleteSchedule = (id: string) => send<{ ok: boolean }>("DELETE", `/api/schedules/${id}`);
export const runScheduleNow = (id: string) => send<{ id: string; conversation_id: string }>("POST", `/api/schedules/${id}/run`);
/** Give a schedule a project of its own and move its earlier runs there (nothing is deleted). */
export const moveScheduleToOwnProject = (id: string) => send<{ project_id: string; moved: number }>("POST", `/api/schedules/${id}/own-project`);

export type SettingsValues = {
  source: string | null;
  model: string;
  use_tool_retriever: boolean;
  commercial_mode: boolean;
};
export type SettingsView = { values: SettingsValues; sources: Record<string, string>; custom_ready: boolean };
export const getSettings = () => get<SettingsView>("/api/settings");
export const putSettings = (s: Partial<SettingsValues>) => send<SettingsView>("PUT", "/api/settings", s);

export type Mention = { kind: "skill" | "tool" | "data" | "file" | "session"; id: string; label: string; hint: string };
export const searchMentions = (q: string) => get<Mention[]>(`/api/mentions?q=${encodeURIComponent(q)}`);

export type Cost = "member" | "free" | "paid" | "local";
export type ModelEntry = {
  id: string;
  label: string;
  source: "Codex" | "Custom";
  model: string;
  note: string;
  builtin: boolean;
  cost: Cost;
  hidden?: boolean;
  provider: string;
  provider_name: string;
  /** false: the provider has no usable key yet */
  provider_ready: boolean;
  /** the reasoning efforts this model really accepts (empty: it cannot be adjusted) and the one in use */
  effort_options: string[];
  effort: string | null;
  /** false: no longer on OpenRouter; null: not checked yet */
  available: boolean | null;
  price: { prompt: number; completion: number; context: number } | null;
  /** The tokens the model takes in, when the model list says so (ChatGPT models do); null when not known. */
  /** The working window: the size the service keeps a conversation within (ChatGPT models list it). */
  context_window?: number | null;
  /** The most the model takes in (ChatGPT models list it); larger than the working window. */
  max_context_window?: number | null;
};
export type ModelsView = {
  models: ModelEntry[];
  active: { id: string | null; source: string | null; model: string; reasoning_effort: string; effort_options: string[] };
  removed: number;
  providers: Provider[];
  custom_ready: boolean;
  efforts: string[];
  /** the models for the helper roles (null: the main model), the reasoning level for each, and the sub-agent and memory settings */
  roles: ModelRoles;
};
/** Which model and level each helper role uses. Null means the main model (or the model's own default level). */
export type ModelRoles = {
  planner_model_id: string | null;
  subagent_model_id: string | null;
  reviewer_model_id: string | null;
  image_model_id: string | null;
  planner_effort: string | null;
  subagent_effort: string | null;
  reviewer_effort: string | null;
  checker_model_id: string | null;
  checker_effort: string | null;
  details_model_id: string | null;
  details_effort: string | null;
  prompt_model_id: string | null;
  prompt_effort: string | null;
  /** 主动模型: the model the proactive agent's background work runs on (null: the fast helper or the main model). */
  proactive_model_id: string | null;
  proactive_effort: string | null;
  /** The model for the turn that follows mechanical browser or Office steps (null: off, the main model takes every turn). */
  step_model_id: string | null;
  step_effort: string | null;
  subagent_max: number;
  memory_recall_chars: number;
  memory_auto: boolean;
  result_check: boolean;
  browser_control: boolean;
  computer_control: boolean;
  library_access: boolean;
};
export const getModels = () => get<ModelsView>("/api/models");
/** 提示词优化: the question rewritten by the prompt-optimisation model. Nothing is sent to the agent. */
export const optimizePrompt = (text: string) => send<{ text: string }>("POST", "/api/prompt/optimize", { text });
/** 会话详情: a summary of a session, written by the session-details model. */
export const sessionDetails = (cid: string) => send<{ text: string }>("POST", `/api/conversations/${cid}/details`);
/** Only the fields given are changed; a model or level sent as null goes back to the main model's. */
export const setModelRoles = (body: Partial<ModelRoles>) => send<ModelsView>("PUT", "/api/model-roles", body);
export const setActive = (body: { id?: string; reasoning_effort?: string; confirm_paid?: boolean }) => send<ModelsView>("PUT", "/api/active", body);
export const addModel = (m: { model: string; label?: string; note?: string; provider?: string }) =>
  send<ModelsView & { added: ModelEntry }>("POST", "/api/models", m);
export const deleteModel = (id: string) => send<ModelsView>("DELETE", `/api/models/${id}`);
export const testModel = (id: string, confirmPaid = false) =>
  send<{ ok: boolean; seconds: number; reply?: string; error?: string }>("POST", `/api/models/${id}/test?confirm_paid=${confirmPaid}`);

export type ChatGPTStatus = { logged_in: boolean; pending: { user_code: string; verification_url: string } | null; error: string | null };
export const chatgptStatus = () => get<ChatGPTStatus>("/api/chatgpt");
export const chatgptLogin = () => send<ChatGPTStatus>("POST", "/api/chatgpt/login");
export const chatgptLogout = () => send<ChatGPTStatus>("POST", "/api/chatgpt/logout");

export type RefMeta = { kind: "paper" | "web"; title?: string; authors?: string; journal?: string; year?: string; doi?: string; site?: string };
export const resolveRefs = (items: { kind: string; id: string }[]) =>
  send<Record<string, RefMeta>>("POST", "/api/refs/resolve", { items });

export type Upload = Artifact & { mtime?: number; size?: number; rel?: string; scope?: string };
/** Uploads of one conversation (or of a chat not started yet: a draft id). Without a scope: every upload, for the Settings lists. */
export const listUploads = (scope?: string) => get<Upload[]>(scope ? `/api/uploads?scope=${encodeURIComponent(scope)}` : "/api/uploads");
export const deleteUpload = (name: string, scope: string) =>
  send<{ ok: boolean }>("DELETE", `/api/uploads/${encodeURIComponent(name)}?scope=${encodeURIComponent(scope)}`);
export async function uploadFile(file: File, scope: string): Promise<Upload> {
  const fd = new FormData();
  fd.append("file", file);
  return json<Upload>(await http(`${apiBase()}/api/uploads?scope=${encodeURIComponent(scope)}`, { method: "POST", body: fd }));
}
export const sendFeedback = (taskId: string, vote: "up" | "down" | null) =>
  send<AgentEvent>("POST", `/api/tasks/${taskId}/feedback`, { vote });

/** The user's 1-5 score and optional comment for a finished task. The server learns from it (see learning.py). */
export const rateTask = (taskId: string, score: number | null, comment: string) =>
  send<{ rating: { score: number | null; comment: string }; learned: { notes: string[]; skills: string[] } }>(
    "POST",
    `/api/tasks/${taskId}/rating`,
    { score, comment },
  );
export const downloadUrl = (path: string) => withToken(`${apiBase()}/api/files?p=${encodeURIComponent(path)}&download=true`);

/** Open a result file with the default program of this computer, or show it in its folder. */
export const openOnHost = (path: string, action: "open" | "folder" = "open") => send<{ ok: boolean }>("POST", "/api/open", { path, action });

export type Project = { id: string; name: string; created: number; default: boolean; count: number; updated?: number; archived?: boolean };
export const listProjects = () => get<Project[]>("/api/projects");
export const createProject = (name: string) => send<Project>("POST", "/api/projects", { name });
export const renameProject = (id: string, name: string) => send<Project[]>("PATCH", `/api/projects/${id}`, { name });
/** Archive or restore a project: it is only listed apart, nothing in it changes. */
export const archiveProject = (id: string, archived: boolean) => send<Project[]>("PATCH", `/api/projects/${id}`, { archived });
/** One zip of the whole project: settings, notes, plan, every session and its result files. */
export const projectExportUrl = (id: string) => withToken(`${apiBase()}/api/projects/${encodeURIComponent(id)}/export`);
/** "keep": the sessions move to the quick-task area. "cascade": the project and everything in it is deleted. */
export const deleteProject = (id: string, mode: "keep" | "cascade" = "keep") => send<Project[]>("DELETE", `/api/projects/${id}?mode=${mode}`);
export type ProjectSummary = { sessions: number; tasks: number; published: number; notes: number; files: number; skills: string[]; tools_off: string[] };
export const getProjectSummary = (id: string) => get<ProjectSummary>(`/api/projects/${id}/summary`);
export type SearchHit = { id: string; title: string; updated: number; project_id: string; snippet: string };
export const searchSessions = (q: string, project?: string) =>
  get<{ results: SearchHit[] }>(`/api/search?q=${encodeURIComponent(q)}${project ? `&project=${encodeURIComponent(project)}` : ""}`);
// ---- checks the app makes on a finished answer: delivered files, cited identifiers, reported statistics, disclosed methods ----
export type DeliveryProblem = { file: string; problem: string };
export type CheckedCounts = { identifiers?: number; unchecked?: number; statistics?: number; methods?: number };
/** What is still wrong with an answer after the one correction round (the answer text also carries it as a note, for readers that do not know this field). */
export type AnswerChecks = { delivery?: DeliveryProblem[]; verification?: string[]; /** planned steps still open after the answer was held against the plan */ plan?: string[] };

// ---- versions, provenance and comments on result files (per session) ----
export type FileVersion = { version: number; sha256: string; size: number; task_id: string; time: number; reason: string; receipt_id?: string };
/** One row of the version check: each versioned file against the disk and its stored copy. */
export type VersionCheck = {
  path: string;
  version: number;
  recorded_sha256: string;
  disk_sha256: string;
  status: "same" | "changed" | "missing" | "blob_missing" | "blob_corrupt";
  note: string;
};
export const verifyVersions = (cid: string, fix = false) =>
  get<{ files: VersionCheck[]; synced: (FileVersion & { path: string })[] }>(`/api/conversations/${cid}/versions/verify${fix ? "?fix=true" : ""}`);
/** Bring this conversation's result files that have no history into the version list (nothing is moved or changed). */
export const adoptVersions = (cid: string) => send<{ adopted: string[] }>("POST", `/api/conversations/${cid}/versions/adopt`);
export const adoptAllVersions = () => send<{ folders: number; adopted: Record<string, string[]>; files: number }>("POST", "/api/versions/adopt-all");

/** The settings and environment a task ran under, kept when it started and never changed (biomni_ui/store/recipes.py). Holds no key. */
export type Recipe = {
  schema: number;
  task_id: string;
  conversation_id: string;
  created_text: string;
  prompt: string;
  task: { mode: string; delegation: string; delegate_count: number | null; tools_off: string[]; origin: string; effort_override: string | null; allow_ask: boolean | null };
  model: { name: string; effort: string; effort_ceiling: string; kind: string; host: string; protocol: string };
  roles: Record<string, string | number | boolean | null>;
  permissions: { action_tier: "manual" | "auto" | "full" | "system"; network: { mode: "off" | "allowlist" | "strict"; hosts: string[] }; grants: { scope: string; key: string; tool: string }[]; answer_checks: { verify: boolean } };
  switches: Record<string, string>;
  style: string;
  instructions: { sha256: string; chars: number };
  environment: { app_version: string; python: string; platform: string; machine: string; packages: Record<string, string>; r: string };
};
export type RecipeEnd = { ended_text: string; steps: number; answer: { sha256: string; chars: number }; receipts: number; files: string[]; verification_problems: string[]; model_switches: string[][] };
export type TaskRecipe = { recipe: Recipe; end: RecipeEnd | null; differs_now: string[] };
export const getTaskRecipe = (taskId: string) => get<TaskRecipe>(`/api/tasks/${encodeURIComponent(taskId)}/recipe`);
export type RecipeRow = { task_id: string; created: number; created_text: string; prompt: string; model: string; effort: string; action_tier: string; finished: boolean };
export const listRecipes = (cid: string) => get<{ recipes: RecipeRow[] }>(`/api/conversations/${cid}/recipes`);
export type VersionedFile = { path: string; latest: FileVersion; count: number };
export type Provenance = {
  path: string;
  version: FileVersion;
  task: { id: string; prompt: string; created: number | null };
  messages: { question: string; answer: string };
  inputs: { kind: "file" | "data" | "session" | "project_file"; id: string }[];  // what the task was given (offered, not necessarily opened)
  code: { title: string; language: string; code: string; produced?: boolean }[];  // produced: this step wrote the file
  execution_log: { tool: string; time: string; summary: string; result_sha256: string | null; failed: boolean }[];
  environment: { python: string; platform: string; model: string | null; effort: string | null };
  review: string | null;
  /** The exact step that wrote this version, when it was recorded (older versions have none). */
  produced_by?: { tool: string; time: string; arguments: string; result_sha256: string | null } | null;
  /** The settings and environment of the task that wrote it, when that task kept a recipe. */
  recipe?: { recipe: Recipe; end: RecipeEnd | null } | null;
};
export type Comment = { id: string; path: string; quote: string; text: string; created: number; sent_in_task: string | null; sent_at: number | null };
export const listVersionedFiles = (cid: string) => get<{ files: VersionedFile[] }>(`/api/conversations/${cid}/files`);

/** Save an edited .md or .txt result of this session. The text it replaced is kept as a version first (biomni_ui/server.py). */
export const saveFileText = (cid: string, path: string, text: string) =>
  send<{ ok: boolean; version: { version: number } | null }>("PUT", `/api/conversations/${cid}/file-text`, { path, text });

/** One block of 2D molecule drawings from a .smi/.smiles result (biomni_ui/chem_view.py). */
export type ChemItem = { smiles: string; name: string; svg: string | null; error: string | null };
export type ChemPage = { total: number; items: ChemItem[]; next: number | null };
export const chemPage = (path: string, offset: number, limit: number) =>
  get<ChemPage>(`/api/files/chem?p=${encodeURIComponent(path)}&offset=${offset}&limit=${limit}`);
export const listVersions = (cid: string, path: string) =>
  get<{ versions: FileVersion[] }>(`/api/conversations/${cid}/versions?path=${encodeURIComponent(path)}`);
export const versionFileUrl = (cid: string, sha256: string, name: string, download = false) =>
  `${apiBase()}/api/conversations/${cid}/version-file?sha=${sha256}&name=${encodeURIComponent(name)}${download ? "&download=true" : ""}`;
export const restoreVersion = (cid: string, path: string, version: number) =>
  send<{ version: FileVersion; versions: FileVersion[] }>("POST", `/api/conversations/${cid}/versions/restore`, { path, version });
export const getProvenance = (cid: string, path: string, version: number) =>
  get<Provenance>(`/api/conversations/${cid}/provenance?path=${encodeURIComponent(path)}&version=${version}`);
export type NotebookCell =
  | { kind: "question"; task_id: string; text: string }
  | { kind: "code"; task_id: string; language: string; code: string; output: string; files: string[]; elapsed: number | null }
  | { kind: "tool"; task_id: string; tool: string; query: string }
  | { kind: "answer"; task_id: string; text: string };
export type Notebook = { title: string; environment: { python: string; platform: string }; cells: NotebookCell[] };
export const getNotebook = (cid: string) => get<Notebook>(`/api/conversations/${cid}/notebook`);
/** Background jobs: one shell command run in the conversation's folder while the app keeps going (biomni_ui/jobs.py). */
export type Job = {
  id: string;
  title: string;
  command: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled" | "lost";
  exit_code: number | null;
  started: number;
  ended: number | null;
  host?: string;
  log?: string;
  /** "slurm": handed to a cluster scheduler (biomni_ui/automation/slurm.py); absent for a command run directly. */
  kind?: "slurm";
  slurm_id?: string;
  slurm_state?: string;
  remote_dir?: string;
  options?: { name: string; partition: string; time: string; cpus: number; mem: string; gpus: number };
  results?: { folder: string; files: string[]; fetched: number };
};
export const listJobs = (cid: string) => get<{ jobs: Job[] }>(`/api/jobs?conversation_id=${encodeURIComponent(cid)}`);
/** Start a command in the background: here, or on the remote host `hostId` (see remote.py). */
export const startJob = (cid: string, command: string, title = "", hostId = "") =>
  send<Job>("POST", "/api/jobs", { command, title, conversation_id: cid, host_id: hostId });

/** A remote host the user has set up: reached over ssh with their own key (biomni_ui/remote.py). No secret is stored in it. */
export type RemoteHost = { id: string; name: string; host: string; user: string; port: number; key_file: string; base_dir: string };
export const listRemoteHosts = () => get<{ hosts: RemoteHost[] }>("/api/remote-hosts");
export const addRemoteHost = (body: Omit<RemoteHost, "id">) => send<{ hosts: RemoteHost[] }>("POST", "/api/remote-hosts", body);
export const deleteRemoteHost = (id: string) => send<{ hosts: RemoteHost[] }>("DELETE", `/api/remote-hosts/${encodeURIComponent(id)}`);
export const getJob = (id: string) => get<Job>(`/api/jobs/${encodeURIComponent(id)}`);

// ---- Slurm: submit to the scheduler of a remote host, follow the job, bring the results back (not tested against a real cluster) ----
export type SlurmOptions = { name?: string; partition?: string; time?: string; cpus?: number; mem?: string; gpus?: number };
export const submitSlurmJob = (cid: string, hostId: string, command: string, title = "", options: SlurmOptions = {}) =>
  send<Job>("POST", "/api/slurm/jobs", { command, title, conversation_id: cid, host_id: hostId, ...options });
/** Ask the scheduler where the job is (the server answers from its record when asked again within ten seconds, unless `force`). */
export const refreshSlurmJob = (id: string, force = false) => send<Job>("POST", `/api/jobs/${encodeURIComponent(id)}/refresh${force ? "?force=true" : ""}`);
export const slurmJobLog = (id: string, lines = 200) => get<{ log: string }>(`/api/jobs/${encodeURIComponent(id)}/remote-log?lines=${lines}`);
export const fetchSlurmResults = (id: string) => send<Job>("POST", `/api/jobs/${encodeURIComponent(id)}/fetch`);
export type SlurmProbe = { ok: boolean; partitions: { name: string; default: boolean; state: string; limit: string; nodes: string }[]; message: string };
export const probeSlurmHost = (hostId: string) => get<SlurmProbe>(`/api/remote-hosts/${encodeURIComponent(hostId)}/slurm`);
export const cancelJob = (id: string) => send<Job>("POST", `/api/jobs/${encodeURIComponent(id)}/cancel`);
export const listComments = (cid: string) => get<{ items: Comment[] }>(`/api/conversations/${cid}/annotations`);
export const addComment = (cid: string, path: string, text: string, quote = "") =>
  send<{ items: Comment[] }>("POST", `/api/conversations/${cid}/annotations`, { path, text, quote });
export const deleteComment = (cid: string, id: string) => send<{ items: Comment[] }>("DELETE", `/api/conversations/${cid}/annotations/${id}`);

export const moveConversation = (id: string, projectId: string) =>
  send<{ ok: boolean }>("PATCH", `/api/conversations/${id}`, { project_id: projectId });

/** U6: archive or restore a session. Nothing is deleted. */
export const setArchived = (id: string, archived: boolean) => send<{ ok: boolean }>("PATCH", `/api/conversations/${id}`, { archived });
/** G7: a conversation whose answer finished and was not opened yet. Opening it calls this with false. */
export const setUnread = (id: string, unread: boolean) => send<{ ok: boolean }>("PATCH", `/api/conversations/${id}`, { unread });

/** S6-4: pin or unpin a session; the pin is kept on the server. */
export const setPinned = (id: string, pinned: boolean) => send<{ ok: boolean }>("PATCH", `/api/conversations/${id}`, { pinned });

/** U10: the text of an office, PDF or CSV result, for the preview. `start` continues a long file. */
export const getOfficeText = (path: string, start = 0) =>
  get<{ name: string; text: string }>(`/api/office-text?p=${encodeURIComponent(path)}&start=${start}`);

export const getNotes = (id: string) => get<{ text: string }>(`/api/conversations/${id}/notes`);
export const putNotes = (id: string, text: string) => send<{ ok: boolean }>("PUT", `/api/conversations/${id}/notes`, { text });

export type Published = { id: string; title: string; created: number; task_id: string };
export const listPublished = () => get<Published[]>("/api/published");
export const publishResult = (b: { title: string; html: string; task_id?: string }) => send<{ id: string; title: string }>("POST", "/api/published", b);
export const deletePublished = (id: string) => send<{ ok: boolean }>("DELETE", `/api/published/${id}`);
export const publishedUrl = (id: string) => withToken(`${apiBase()}/api/published/${id}/html`);

export type Runtime = { python: string; platform: string; executable: string; workdir: string; data_path: string; timeout_seconds: number | null; model: string; source: string };
export const getRuntime = () => get<Runtime>("/api/runtime");

/** Several result files as one zip download. */
export async function downloadZip(paths: string[]): Promise<void> {
  const r = await http(`${apiBase()}/api/files/zip`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ paths }) });
  if (!r.ok) throw new Error(tr("Download failed (HTTP {status})", { status: r.status }));
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = "results.zip";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export type Usage = {
  tasks_total: number;
  status: Record<string, number>;
  series: { day: string; tasks: number }[];
  code_runs: number;
  code_seconds: number;
  conversations: number;
};
export const getUsage = () => get<Usage>("/api/usage");

export type Quartiles = { p10: number | null; p50: number | null; p90: number | null };
export type Metrics = {
  tasks_total: number;
  statuses: Record<string, number>;
  failed_or_interrupted_share: number | null;
  done_timed: number;
  duration_seconds: Quartiles;
  first_visible_seconds: Quartiles;
  model_rounds_per_task: Quartiles;
  input_tokens_per_task: Quartiles;
  input_share_of_all_tokens: number | null;
  cached_tokens_per_task: Quartiles | string;
  ratings: { count: number; low_1_or_2: number };
};
export const getMetrics = (days = 30) => get<Metrics>(`/api/metrics?days=${days}`);

export type ResourceItem = {
  name: string;
  description: string;
  module?: string;
  status?: string;
  note?: string;
  stats?: MountStats;
  /** Software and data: whether it is on this computer (undefined: not checked), and what can be done about a missing one. */
  kind?: "python" | "r" | "cli" | "data";
  installed?: boolean;
  method?: "pip" | "r" | "download" | "link" | "";
  url?: string;
  platform?: "" | "windows" | "linux" | "check";
};
export type Resources = { ready: boolean; tools: ResourceItem[]; data: ResourceItem[]; libraries: ResourceItem[]; tool_summary?: Record<string, number> };
export const getResources = () => get<Resources>("/api/resources");
export type SoftwarePlan = { name: string; method: string; ok: boolean; adds: string[]; changes: string[]; size_bytes: number; why: string };
export type SoftwareBatchState = { total: number; done: number; current: string; succeeded: string[]; failed: { name: string; error: string }[]; mirror?: string };
export type SoftwareStatus = { name: string; running: boolean; ok: boolean | null; log: string[]; batch?: SoftwareBatchState | null };
export const previewSoftware = (name: string) => send<SoftwarePlan>("POST", "/api/resources/preview", { name });
export const installSoftware = (name: string) => send<SoftwareStatus>("POST", "/api/resources/install", { name });
export const installSoftwareBatch = (names: string[], mirror = "official") => send<SoftwareStatus>("POST", "/api/resources/install-batch", { names, mirror });
export const getSoftwareStatus = () => get<SoftwareStatus>("/api/resources/install");

export type Profile = { first_name: string; last_name: string; institution: string; position: string; scholar: string; website: string; orcid: string; areas: string[]; custom_sections?: CustomSection[] };
/** A module the user added to the profile: a title and its own list of items. */
export type CustomSection = { title: string; items: string[] };
export type Prefs = {
  language: "any" | "python" | "r";
  ui_lang?: "en" | "zh";
  image_format: "any" | "png" | "svg";
  style: "classic" | "modern";
  appearance: "auto" | "light" | "dark";
  /** the colour palette: "default" is the original look; the others change the accent and the paper tones (globals.css) */
  palette: "default" | "white" | "sage" | "sea" | "rose" | "sand" | "slate" | "teal" | "plum" | "indigo";
  instructions: string[];
  use_last_results: boolean;
  remove_failed_downloads?: boolean;  // delete a download that saved an error message under a file's name (default: keep it)
  auto_review: boolean;
  verify_answers?: boolean;  // check cited identifiers, reported statistics and the disclosure of methods, and send a problem back once (Settings → Agent → Answer review)
  proactive?: boolean;  // one switch for everything the app does on its own (Settings → Proactive agent)
  notify?: { done: boolean; failed: boolean };  // desktop notices for finished and failed tasks (Settings → Notifications)
  history_keep?: "forever" | "30" | "60" | "90";  // S6-3: older tasks are archived after this many days (never deleted)
  action_tier?: "manual" | "auto" | "full" | "system";  // T19 + v0.2.0 OS System Operator tier
  close_action?: "ask" | "tray" | "quit";  // desktop window close behavior: ask every time, minimize to system tray, or quit completely
  welcome_completed?: boolean;
};
export type PrefsView = { profile: Profile; prefs: Prefs; areas: string[] };
export const getPrefs = () => get<PrefsView>("/api/prefs");
export const setUiLang = (ui_lang: "en" | "zh") => send<PrefsView>("PUT", "/api/prefs", { profile: {}, prefs: { ui_lang } });
export const setWelcomeCompleted = (welcome_completed: boolean) =>
  send<PrefsView>("PUT", "/api/prefs", { profile: {}, prefs: { welcome_completed } });
export const setCloseAction = (close_action: "ask" | "tray" | "quit") =>
  send<PrefsView>("PUT", "/api/prefs", { profile: {}, prefs: { close_action } });
/** Switch the proactive agent on or off: the only field this sends, and the rest of the preferences are kept. */
export const setProactive = (on: boolean) => send<PrefsView>("PUT", "/api/prefs", { profile: {}, prefs: { proactive: on } });

/** A background job of the proactive agent: its switch, its daily cap where it writes to the inbox, and what it reads and writes. */
export type ProactiveJob = {
  id: string;
  title: string;
  what: string;
  reads: string;
  /** "no": stays on this computer. "model": only your own model is called. "optional": search words go out when literature is on. "yes": search words go out. */
  outside: "no" | "model" | "optional" | "yes";
  writes: string;
  on: boolean;
  cap: number | null;
  default_cap: number | null;
  /** Items the job wrote to the inbox today; null for a job that does not write to the inbox. */
  today: number | null;
};
export type ProactiveLogRow = { job: string; title: string; subject: string; result: string; started: number };
export type ProactiveStatus = {
  master: boolean;
  /** Whether the idle work (digests, progress, reviews, date checks) is switched on under Schedules. */
  idle_enabled: boolean;
  jobs: ProactiveJob[];
  log: ProactiveLogRow[];
};
export const getProactive = () => get<ProactiveStatus>("/api/proactive");
/** S8-4: starting the background service at sign-in (Windows only; off by default). */
export const setProactiveJob = (id: string, body: { on?: boolean; cap?: number }) =>
  send<ProactiveStatus>("PUT", `/api/proactive/jobs/${id}`, body);

/** The proactive agent: a chat of its own, per project, separate from the tasks, that can also be given commands (see biomni_ui/agent/assistant.py). */
export type AssistantActionName = "files" | "progress" | "reading" | "lessons" | "note" | "digest" | "task" | "draft";
export type AssistantAction = { name: AssistantActionName; args: Record<string, string>; label: string; by: "user" | "agent" };
export type AssistantMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  created: number;
  meta: {
    action?: AssistantAction | null;
    status?: "none" | "pending" | "done" | "failed" | "cancelled";
    result?: string;
    /** The model's answer is still being written; its words are in the text so far (P1-1). */
    streaming?: boolean;
    shown?: string; // what the researcher wrote, when the words sent to the agent carry attached files
    attachments?: { name: string; path: string; kind: string }[]; // files sent with the message (a picture is drawn, a file is a link)
    link?: string | null;
    /** A task the main agent dispatched: its short title and the project it runs in, shown on its card. */
    title?: string;
    project_id?: string;
    /** The task the agent started: its state (running until it ends, then the task's own state) and its answer once it has ended. */
    task?: { id: string; conversation_id: string; state: string; answer?: string; /** The agent's own second report of the answer (the chat shows this, not the answer); "lead" is the plain start of the answer, "model" what the model wrote. */ summary?: string; summary_by?: "lead" | "model"; progress?: { steps: number; last: string; draft?: string; seconds?: number | null; waiting?: { id: string; title: string; choices: string[] } | null }; files?: { name: string; path: string }[] } | null;
  };
};
export type AssistantThread = { id: string; project_id: string; title: string; created: number; updated: number };
export type AssistantView = { thread: AssistantThread | null; messages: AssistantMessage[]; threads: AssistantThread[] };
export const getAssistant = (projectId: string) => get<AssistantView>(`/api/assistant?project_id=${encodeURIComponent(projectId)}`);
export const getAssistantThread = (projectId: string, threadId: string) =>
  get<AssistantView>(`/api/assistant/thread?project_id=${encodeURIComponent(projectId)}&thread_id=${encodeURIComponent(threadId)}`);
export const sendAssistantMessage = (projectId: string, text: string, threadId: string | null = null, focus: string | null = null, files: string[] = []) =>
  send<AssistantView>("POST", "/api/assistant/messages", { project_id: projectId, text, thread_id: threadId, focus, files });
/** A picture with the words that go with it: the picture model reads it, and the chat answers with its description. */
export const sendAssistantImage = (projectId: string, text: string, threadId: string | null, image: string, focus: string | null = null, files: string[] = []) =>
  send<AssistantView>("POST", "/api/assistant/images", { project_id: projectId, text, thread_id: threadId, image, focus, files });
export const commandAssistant = (projectId: string, name: AssistantActionName, args: Record<string, string> = {}, threadId: string | null = null, focus: string | null = null) =>
  send<AssistantView>("POST", "/api/assistant/command", { project_id: projectId, name, args, thread_id: threadId, focus });
export const confirmAssistantAction = (messageId: string) => send<AssistantView>("POST", `/api/assistant/actions/${messageId}/confirm`);
export const cancelAssistantAction = (messageId: string) => send<AssistantView>("POST", `/api/assistant/actions/${messageId}/cancel`);
export const startAssistantThread = (projectId: string) => send<AssistantView>("POST", "/api/assistant/threads", { project_id: projectId });

/** What the proactive agent may do: each action auto (runs by itself), ask (asks first) or off; and the scope: all projects, or the ids picked. */
export type AgentLevel = "auto" | "ask" | "off";
export type AgentSettings = {
  permissions: Record<string, AgentLevel>;
  scope: "all" | string[];
  projects: { id: string; name: string }[];
  actions: { name: string; label: string }[];
  levels: AgentLevel[];
  /** Actions that are never automatic (searching outside this computer). */
  always_ask: string[];
  /** Actions that are never proposed for a yes (a reminder to a task is either sent or off). */
  no_ask: string[];
  /** How a stuck task is handled: off, remind, ask (remind, then offer a restart), auto (remind, then restart), or custom (set per action). */
  stuck: "off" | "remind" | "ask" | "auto" | "custom";
  stuck_modes: ("off" | "remind" | "ask" | "auto")[];
  /** The actions the stuck-task option sets: they are shown as that one option, not row by row. */
  stuck_actions: string[];
};
export const getAgentSettings = () => get<AgentSettings>("/api/agent/settings");
/** Restore the default permissions. By default only what is missing is filled in and every choice made is kept; `overwrite` puts every action back to its default. */
export type RestoreResult = AgentSettings & { restored: { overwrite: boolean; added: string[]; kept: string[]; reset: string[] } };
export const restoreAgentDefaults = (overwrite = false) => send<RestoreResult>("POST", "/api/agent/settings/restore", { overwrite });
export const putAgentSettings = (body: { permissions?: Record<string, AgentLevel>; scope?: "all" | string[]; stuck?: "off" | "remind" | "ask" | "auto" }) =>
  send<AgentSettings>("PUT", "/api/agent/settings", body);

/** The background work around a project: its tasks (running ones first) and the runs of the agent's jobs. */
export type AgentTaskProgress = { steps: number; last_type: string; last_text: string; last_ts: number; quiet_s: number };
export type AgentActivityItem = {
  id: string;
  kind: "task" | "job";
  title: string;
  state: string;
  started: number;
  running: boolean;
  conversation_id?: string;
  /** For a job: the job's name (a background job's kind, or "command" for one the researcher gave in the chat). */
  source?: string;
  elapsed?: number;
  /** For a task: how far it has got, and how long since its last step. */
  progress?: AgentTaskProgress;
  /** For a task that has gone quiet or failed: what the agent has done about it. */
  intervention?: { nudged: boolean; nudge_sent: boolean; proposed: boolean; restarted_as: string | null };
};
export type AgentActivity = { items: AgentActivityItem[]; running: number };
export type AgentActivityDetail =
  | {
      id: string;
      kind: "task";
      title: string;
      state: string;
      started: number;
      conversation_id: string;
      answer: string;
      counts: { steps: number; tools: number; code: number };
      recent: { type: string; text: string }[];
      progress: AgentTaskProgress;
    }
  | { id: string; kind: "job"; source: string; title: string; started: number; elapsed: number; subject: string };
export const getAgentActivity = (projectId: string) => get<AgentActivity>(`/api/agent/activity?project_id=${encodeURIComponent(projectId)}`);
export const getAgentActivityItem = (projectId: string, kind: "task" | "job", id: string) =>
  get<AgentActivityDetail>(`/api/agent/activity/${kind}/${encodeURIComponent(id)}?project_id=${encodeURIComponent(projectId)}`);

/** always: allowed in every task, automatic ones included (automatic tasks cannot ask, so this is the consent they need). */
export type Connector = { id: string; title: string; tools: string[]; enabled: boolean; always: boolean };
export const setConnectorAlways = (id: string, allowed: boolean) =>
  send<{ connectors: Connector[] }>("PUT", `/api/connectors/${id}/always`, { allowed });
/** source: you (typed by you), agent (proposed by the agent during a task), auto (suggested after a finished task). */
export type MemoryNote = { id: string; text: string; created: number; status: "approved" | "proposed"; project_id: string | null; category: string; source: "you" | "agent" | "auto" };
export const getConnectors = () => get<{ connectors: Connector[] }>("/api/connectors");

/** Software updates: check, download, apply and roll back (docs/UPDATES.md). Applying needs confirm: true. */
export type UpdateInfo = {
  channel: string; repo: string; current: string; latest: string; tag: string; available: boolean; name: string; published_at: string | null;
  notes: string; page: string; zip_url: string; manifest_url: string; checked_at: number; /** The repository has no release yet: nothing newer, which is not an error. */ no_release?: boolean;
  installer_name?: string; installer_url?: string; installer_size?: number; installer_sha256_url?: string;
};
export type AutoUpdateState = {
  phase: "idle" | "checking" | "available" | "downloading" | "paused" | "ready_to_install" | "installing" | "up_to_date" | "error";
  current: string;
  latest: string;
  name: string;
  notes: string;
  page: string;
  installer_name: string;
  installer_path: string;
  sha256: string;
  verified: boolean;
  downloaded_bytes: number;
  total_bytes: number;
  percent: number;
  speed_bps?: number;
  eta_seconds?: number | null;
  resumable?: boolean;
  retries?: number;
  checked_at: number | null;
  last_backup: { name: string; bytes: number; files_count: number; created_at: number } | null;
  error: string;
  prefs: { auto_check: boolean; auto_download: boolean };
};
export type UpdateStatus = {
  version: string; schema: number; api: number; data_schema: number | null; source: { repo: string; channel: string };
  last_check: UpdateInfo | null; pending: { from: string; to: string; deps_changed: boolean; web_changed: boolean; state: string } | null;
  snapshots: string[]; backups?: string[]; history: { at: number; event: string; from?: string; to?: string }[];
  auto?: AutoUpdateState;
};
/** The project's public GitHub repository: its address and its stars (null when GitHub cannot be reached). */
export const getGithub = () => get<{ repo: string; url: string; stars: number | null }>("/api/github");
export const updateStatus = () => get<UpdateStatus>("/api/update/status");
export const getAutoUpdate = () => get<AutoUpdateState>("/api/update/auto");
export const saveUpdatePrefs = (prefs: { auto_check?: boolean; auto_download?: boolean }) =>
  send<{ ok: boolean; prefs: { auto_check: boolean; auto_download: boolean }; auto: AutoUpdateState }>("PUT", "/api/update/prefs", prefs);
export const updateBackupNow = () =>
  send<{ ok: boolean; backup: { name: string; bytes: number; files_count: number } }>("POST", "/api/update/backup");
export const updateDownloadInstaller = (force = false) =>
  send<{ started: boolean; already_running?: boolean; auto: AutoUpdateState }>("POST", `/api/update/download-installer${force ? "?force=true" : ""}`);
export const updatePauseDownload = () =>
  send<{ ok: boolean; auto: AutoUpdateState }>("POST", "/api/update/pause-download");
export const updateResumeDownload = () =>
  send<{ started: boolean; already_running?: boolean; auto: AutoUpdateState }>("POST", "/api/update/resume-download");
export const updateCancelDownload = () =>
  send<{ ok: boolean; auto: AutoUpdateState }>("POST", "/api/update/cancel-download");
export const updateInstallAndRestart = () =>
  send<{ ok: boolean; mode: string; installer: string; backup: { name: string } | null }>("POST", "/api/update/install-and-restart", { confirm: true });
export const restartApp = () => send<{ ok: boolean; mode: string }>("POST", "/api/app/restart");
export const updateCheck = () => send<UpdateInfo>("POST", "/api/update/check");
export const updateDownload = () => send<{ version: string; staged: string; downloaded: { verified: boolean; bytes: number } }>("POST", "/api/update/download");
export const updateApply = (acceptUnverified: boolean) =>
  send<{ pending: UpdateStatus["pending"]; restart: boolean }>("POST", "/api/update/apply", { confirm: true, accept_unverified: acceptUnverified });
export const updateRollback = () => send<{ restored_from: string; version: string }>("POST", "/api/update/rollback", { confirm: true });
export const setConnector = (id: string, enabled: boolean) => send<{ connectors: Connector[] }>("PUT", `/api/connectors/${id}`, { enabled });
export const getMemoryNotes = () => get<{ items: MemoryNote[] }>("/api/memory-notes");
export const deleteMemoryNote = (id: string) => send<{ items: MemoryNote[] }>("DELETE", `/api/memory-notes/${id}`);
export const addMemoryNote = (text: string, projectId: string | null, category = "General") =>
  send<{ items: MemoryNote[] }>("POST", "/api/memory-notes", { text, project_id: projectId, category });
export const approveMemoryNote = (id: string) => send<{ items: MemoryNote[] }>("POST", `/api/memory-notes/${id}/approve`);
/** The community hub: skills (from the index), tools, databases and software (curated, for reference). */
export type HubRating = { score: number | null; note: string; updated: number | null };
export type HubItem = {
  id: string;
  rating?: HubRating;
  warnings?: string[];
  kind: "skills" | "tools" | "lists" | "databases" | "software";
  name: string;
  description?: string;
  repo?: string;
  path?: string;
  url?: string;
  source?: string;
  trust: "community" | "trusted" | "reference";
  license?: string;
  archived?: boolean;
  last_changed?: string;
  keywords?: string[];
  note?: string;
  installed?: boolean;
  skill_count?: number;
};
export type HubFinding = { line: number; severity: string; rule: string; text: string };
export const hubSearch = (q: string, kind: string, trust: string) =>
  get<{ items: HubItem[]; count: number; built_on: string; indexed: number; skipped: number; checked_on: string }>(
    `/api/hub/search?q=${encodeURIComponent(q)}&kind=${encodeURIComponent(kind)}&trust=${encodeURIComponent(trust)}`,
  );
export const hubRefresh = () => send<{ started: boolean; status: { state: string; message: string } }>("POST", "/api/hub/refresh");
export const hubStatus = () => get<{ state: string; message: string }>("/api/hub/status");
export const hubInspect = (url: string) => send<{ verdict: string; findings: HubFinding[]; text: string }>("POST", "/api/hub/inspect", { url });
/** Install through the policy. A refusal comes back as a result (not an error) so the findings can be shown. */
export async function hubInstall(url: string, force: boolean): Promise<{ ok: boolean; status: number; body: any }> {
  const r = await http(`${apiBase()}/api/hub/install`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url, force }) });
  const body = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, body };
}

/** What a project's finished tasks did (kept automatically): the question and the start of the answer. */
export type WorkItem = { id: string; project_id: string; conversation_id: string; task_id: string; question: string; answer: string; created: number };
export const getWorkLog = (limit = 15) => get<{ items: WorkItem[] }>(`/api/work-log?limit=${limit}`);
export const clearWorkLog = () => send<{ removed: number }>("DELETE", "/api/work-log");
export const updateMemoryNote =(id: string, patch: { text?: string; category?: string; project_id?: string | null }) =>
  send<{ item: MemoryNote; items: MemoryNote[] }>("PATCH", `/api/memory-notes/${id}`, patch);
export const putPrefs = (v: { profile: Profile; prefs: Prefs }) => send<PrefsView>("PUT", "/api/prefs", v);

export type ProjectSettings = {
  context: string;
  instructions: string[];
  skills: string[];
  files: string[];
  tools_off: string[];
  memory_on: boolean;
  /** The mode new tasks in this project start in; "" follows the Settings choice. */
  task_mode?: "" | "plan" | "ask" | "auto";
  /** Sub-agents at once by default in this project; null follows the Settings value. */
  subagent_count?: number | null;
  /** The reasoning level for this project's tasks; "" follows the page. */
  effort?: "" | "low" | "medium" | "high" | "xhigh" | "max";
};
export type GeneratedFile = { name: string; path: string; kind: string | null; size: number | null; session_id: string; session_title: string; time: number; /** the answer of the task names this file */ mentioned?: boolean; /** the answer names some files: the others are working material */ task_named?: boolean };
export type SessionUpload = Upload & { session_id: string; session_title: string };
export const getProjectSessionUploads = (id: string) => get<{ files: SessionUpload[] }>(`/api/projects/${id}/session-uploads`);
export const getProjectGenerated = (id: string) => get<{ files: GeneratedFile[] }>(`/api/projects/${id}/generated`);
export const clearProjectMemory = (id: string) => send<{ removed: number; items: MemoryNote[] }>("DELETE", `/api/projects/${id}/memory`);

/** The optional tools an agent profile or a project can switch off. */
export const OPTIONAL_TOOLS: { id: string; label: string }[] = [
  { id: "web_search", label: "Web search" },
  { id: "delegate_task", label: "Sub-agents (delegate_task)" },
  { id: "propose_memory", label: "Memory suggestions (propose_memory)" },
  { id: "ask_user", label: "Questions to the user (ask_user)" },
];

export type Agent = {
  id: string;
  name: string;
  model_id: string | null;
  effort: string | null;
  mode: "plan" | "auto" | "ask";  // "ask": a task from before the two-mode change
  tools_off: string[];
  skills: string[];
  instructions: string;
};
export type AgentInput = Omit<Agent, "id">;
export const listAgents = () => get<Agent[]>("/api/agents");
export const createAgent = (a: AgentInput) => send<Agent>("POST", "/api/agents", a);
export const updateAgent = (id: string, a: AgentInput) => send<Agent>("PUT", `/api/agents/${id}`, a);
export const deleteAgent = (id: string) => send<{ ok: boolean }>("DELETE", `/api/agents/${id}`);

// ---- the network rules of the Python session (biomni_ui/core/network_policy.py) ----
export type NetworkMode = "off" | "allowlist" | "strict";
export type NetworkPolicy = {
  mode: NetworkMode;
  hosts: string[];
  modes: NetworkMode[];
  /** Research data sources and package sites the allowlist mode already contains. */
  builtin: string[];
  /** Model services, always allowed. */
  models: string[];
  /** Hosts refused lately, newest first. */
  blocked: { ts: number; host: string; mode: string }[];
};
export const getNetworkPolicy = () => get<NetworkPolicy>("/api/network-policy");
export const putNetworkPolicy = (mode: NetworkMode, hosts: string[]) => send<{ mode: NetworkMode; hosts: string[] }>("PUT", "/api/network-policy", { mode, hosts });

// ---- which protocol each model endpoint speaks (biomni_ui/agent/turn.py); a host not listed uses chat completions ----
export type ModelProtocol = "chat" | "messages" | "responses";
export type ModelProtocols = { protocols: Record<string, ModelProtocol>; choices: ModelProtocol[]; suggested: Record<string, ModelProtocol> };
export const getModelProtocols = () => get<ModelProtocols>("/api/model-protocols");
export const putModelProtocols = (protocols: Record<string, ModelProtocol>) => send<ModelProtocols>("PUT", "/api/model-protocols", { protocols });

// ---- what the Python and R sessions of a conversation hold ----
export type KernelVariable = { name: string; type: string; size: string };
export type KernelVariables = { python: KernelVariable[]; r: KernelVariable[]; r_available: boolean; running: { python: boolean; r: boolean } };
export const getKernelVariables = (cid: string) => get<KernelVariables>(`/api/conversations/${cid}/kernel-variables`);

// ---- the structure of a saved paper's PDF: sections, tables with captions, figure captions, text in reading order ----
export type PaperStructure = {
  pages: number;
  title: string;
  sections: { title: string; level: number; page: number }[];
  tables: { label: string; caption: string; page: number; bbox: number[]; rows: string[][]; n_rows: number; n_cols: number }[];
  figures: { label: string; caption: string; page: number; bbox: number[] | null }[];
  text: string;
  warnings: string[];
};
export const getPaperStructure = (paperId: string) => get<PaperStructure>(`/api/papers/${encodeURIComponent(paperId)}/structure`);
export const paperStructureMarkdownUrl = (paperId: string) => `${apiBase()}/api/papers/${encodeURIComponent(paperId)}/structure?format=markdown`;

export const answerPermission = (taskId: string, id: string, choice: string) =>
  send<{ ok: boolean }>("POST", `/api/tasks/${taskId}/permission`, { id, choice });
export type Grant = { scope: "conversation" | "project" | "global"; key: string; tool: string };
export type GrantList = { grants: Grant[]; revision: string };
export const listGrants = () => get<GrantList>("/api/grants");
/** The list changed after the page read it (another window, or a later answer on a card): nothing was revoked, and the current list comes with it. */
export class GrantConflict extends Error {
  constructor(public current: GrantList) {
    super("The permissions changed since you opened this list.");
  }
}
export const revokeGrant = async (g: Grant, revision: string): Promise<GrantList> => {
  const r = await http(
    `${apiBase()}/api/grants?scope=${g.scope}&tool=${encodeURIComponent(g.tool)}&key=${encodeURIComponent(g.key)}&revision=${encodeURIComponent(revision)}`,
    { method: "DELETE" },
  );
  if (r.status === 409) {
    const body = await r.json();
    throw new GrantConflict({ grants: body.detail.grants, revision: body.detail.revision });
  }
  return json<GrantList>(r);
};
export const getProjectSettings = (id: string) => get<ProjectSettings>(`/api/projects/${id}/settings`);
export const putProjectSettings = (id: string, v: ProjectSettings) => send<ProjectSettings>("PUT", `/api/projects/${id}/settings`, v);

// The project's plan (store/plans.py): every change answers with the whole plan.
export type PlanKind = "goal" | "milestone" | "task" | "criterion";
export type PlanStatus = "todo" | "doing" | "done" | "blocked";
export type PlanItem = {
  id: string;
  parent_id: string;
  after_id: string;
  kind: PlanKind;
  title: string;
  detail: string;
  start: string;
  due: string;
  status: PlanStatus;
  progress: number;
  effective: number;
  overdue: boolean;
  children: PlanItem[];
};
export type PlanSuggestion =
  | { kind: "overdue"; titles: string[] }
  | { kind: "slip"; days: number; forecast: string; planned: string }
  | { kind: "behind"; title: string; progress: number; expected: number }
  | { kind: "blocked"; titles: string[] }
  | { kind: "stale"; titles: string[] }
  | { kind: "due_soon"; titles: string[] };
export type PlanScheduleItem = {
  id: string;
  title: string;
  status: PlanStatus;
  progress: number;
  start: string;
  end: string;
  forecast_start: string;
  forecast_end: string;
  expected: number;
  after_id: string;
  done: boolean;
  overdue: boolean;
  late: boolean;
  behind: boolean;
  blocked: boolean;
  stale: boolean;
  due_soon: boolean;
};
export type PlanSchedule = {
  today: string;
  risk: "no_items" | "on_track" | "at_risk" | "late";
  forecast_end: string;
  planned_end: string;
  slip_days: number;
  critical_path: string[];
  velocity_per_week: number;
  items: PlanScheduleItem[];
  suggestions: PlanSuggestion[];
};
export type PlanRetro = { id: string; kind: "worked" | "improve" | "lesson"; text: string; created: number };
export type ProjectPlan = {
  start_date: string;
  end_date: string;
  accepted_at: number | null;
  accept_note: string;
  today: string;
  items: PlanItem[];
  retros: PlanRetro[];
  progress: { percent: number; total: number; done: number; overdue: number; criteria_total: number; criteria_done: number; all_criteria_met: boolean };
  schedule: PlanSchedule;
};
const planPath = (id: string) => `/api/projects/${id}/plan`;
export const getProjectPlan = (id: string) => get<ProjectPlan>(planPath(id));
export const setProjectPlanDates = (id: string, v: { start_date: string; end_date: string }) => send<ProjectPlan>("PUT", planPath(id), v);
export const addPlanItem = (
  id: string,
  v: { kind: PlanKind; title: string; parent_id?: string; detail?: string; start?: string; due?: string; status?: PlanStatus; progress?: number; after_id?: string },
) => send<ProjectPlan>("POST", `${planPath(id)}/items`, v);
export const updatePlanItem = (
  id: string,
  itemId: string,
  v: Partial<{ title: string; detail: string; start: string; due: string; status: PlanStatus; progress: number; parent_id: string; after_id: string }>,
) =>
  send<ProjectPlan>("PATCH", `${planPath(id)}/items/${itemId}`, v);
export const deletePlanItem = (id: string, itemId: string) => send<ProjectPlan>("DELETE", `${planPath(id)}/items/${itemId}`);
export const acceptProjectPlan = (id: string, note: string) => send<ProjectPlan>("POST", `${planPath(id)}/accept`, { note });
export const reopenProjectPlan = (id: string) => send<ProjectPlan>("POST", `${planPath(id)}/reopen`);
export const addPlanRetro = (id: string, v: { kind: PlanRetro["kind"]; text: string }) => send<ProjectPlan>("POST", `${planPath(id)}/retros`, v);
export const deletePlanRetro = (id: string, retroId: string) => send<ProjectPlan>("DELETE", `${planPath(id)}/retros/${retroId}`);

// Messaging apps (biomni_ui/connect/channels.py). Tokens and addresses come back masked.
export type MessagingProvider = {
  id: "telegram" | "feishu" | "wecom" | "wechat";
  label: string;
  enabled: boolean;
  configured: boolean;
  hint: string;
  inbound: boolean;
  verify_set: boolean;
  error: string;
  paired: number;
  /** Feishu app: an App ID and App Secret are saved (the secret is never sent back). */
  app_saved?: boolean;
  app_id_hint?: string;
  /** Feishu group bot: its signing secret is saved. */
  secret_saved?: boolean;
};
export type MessagingState = {
  providers: MessagingProvider[];
  pair_code: string;
  pair_expires: number;
  chats: { provider: string; chat: string; name: string; project: string; paired: number }[];
  push: boolean;
};
export const getMessaging = () => get<MessagingState>("/api/messaging");
export const saveMessagingProvider = (
  id: string,
  v: {
    enabled?: boolean;
    token?: string;
    webhook?: string;
    verify_token?: string;
    secret?: string;
    app_id?: string;
    app_secret?: string;
    clear?: boolean;
  },
) => send<MessagingState>("PUT", `/api/messaging/${id}`, v);
export const testMessaging = () => send<{ results: Record<string, string>; state: MessagingState }>("POST", "/api/messaging/test");
export const newMessagingPairing = () => send<MessagingState>("POST", "/api/messaging/pairing");
export const unpairMessagingChat = (provider: string, chat: string) =>
  send<MessagingState>("DELETE", `/api/messaging/chats/${provider}/${encodeURIComponent(chat)}`);
export const setMessagingPush = (on: boolean) => send<MessagingState>("PUT", "/api/messaging/options", { push: on });

// Speech (biomni_ui/core/voice_settings.py): where replies are spoken and speech is heard, and the voice roles.
export type VoiceRole = { id: string; name: string; voice: string; speed: number; style: string };
/** A live voice service: a built-in one, or one the researcher added. `auth` is how its key is sent; `dialect` is which event names it uses. */
export type LiveProvider = {
  id: string;
  label: string;
  models: string[];
  default_model: string;
  voices: string[];
  default_voice: string;
  auth: "bearer" | "api-key";
  dialect: "ga" | "beta";
  url: string;
  url_required: boolean;
  custom: boolean;
  note: string;
};
export type LiveService = {
  id: string;
  label: string;
  url: string;
  auth: "bearer" | "api-key";
  dialect: "ga" | "beta";
  models: string[];
  default_model: string;
  voices: string[];
  default_voice: string;
  transcribe: string;
  note: string;
};
export type VoiceView = {
  output: "browser" | "api" | "system" | "edge" | "volc";
  /** The Microsoft Edge voice that reads the replies (no key; needs the network). */
  edge_voice: string;
  edge_voices: { id: string; label: string }[];
  /** The Doubao (Volcengine) voice that reads the replies: the live voice's own voices, with the key of the live voice. */
  volc_voice: string;
  volc_voices: { id: string; label: string }[];
  input: "browser" | "api" | "local";
  api_base: string;
  api_key_hint: string;
  api_key_set: boolean;
  tts_model: string;
  stt_model: string;
  role: string;
  roles: VoiceRole[];
  read_aloud: boolean;
  voices: string[];
  tts_models: string[];
  stt_models: string[];
  // The live voice conversation (ChatGPT / Grok voice style): the provider, its model, the pause that ends a turn, and each provider's key.
  live_provider: string;
  live_model: string;
  live_vad_ms: number;
  /** The voice conversation of the chat: the live cloud voice when its key is set ("cloud"), or the voice on this computer ("local"). */
  live_mode: "cloud" | "local";
  live_base: string;
  live_key_hints: Record<string, string>;
  live_keys_set: Record<string, boolean>;
  live_providers: LiveProvider[];
  /** The services the researcher added (the same fields as the built-in ones). */
  live_custom: LiveService[];
};
export const getVoice = () => get<VoiceView>("/api/voice");
export const putVoice = (
  v: Partial<Pick<VoiceView, "output" | "input" | "edge_voice" | "volc_voice" | "api_base" | "tts_model" | "stt_model" | "role" | "roles" | "read_aloud" | "live_provider" | "live_model" | "live_vad_ms" | "live_mode" | "live_base" | "live_custom">> & {
    api_key?: string;
    live_keys?: Record<string, string>;
  },
) => send<VoiceView>("PUT", "/api/voice", v);
/** Tries a live voice service with its saved key and address: whether it accepts the session. Nothing is spoken or recorded. */
export const testLiveVoice = (provider?: string) => send<{ ok: boolean; message: string }>("POST", "/api/voice/live/test", { provider: provider ?? null });
/** A reply read aloud in the voice the settings choose: the audio (WAV from the system voice, MP3 from the audio API). Rejects with the reason the server gives. */
export const speakVoice = (text: string, role?: string) =>
  http(`${apiBase()}/api/voice/speak`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, role }) }).then(
    async (r) => {
      if (!r.ok) await json<never>(r);
      return r.blob();
    },
  );
/** What speech can be used on this computer now (see voice/engines.py): the offline recognition pack and the system voices. */
export type VoicePack = {
  id: string;
  label: string;
  size_mb: number;
  installed: boolean;
  library: boolean;
  model: boolean;
  converter: boolean;
  silk_decoder: boolean;
  install: { state: "idle" | "running" | "done" | "error"; step: "" | "library" | "decoder" | "model"; done: number; total: number; error: string; warning?: string };
};
export type VoiceEngines = {
  recognition: VoicePack;
  system_voice: { available: boolean; voices: { name: string; culture: string }[]; platform: string };
};
export const getVoiceEngines = () => get<VoiceEngines>("/api/voice/engines");
/** Starts installing the offline speech recognition pack. Only the researcher's click calls it. */
export const installVoicePack = () => send<VoicePack>("POST", "/api/voice/packs/install");
export const cancelVoicePack = () => send<VoicePack>("POST", "/api/voice/packs/cancel");
export const removeVoicePack = () => send<VoicePack>("POST", "/api/voice/packs/remove");
/** One recording turned into text by the offline pack or the audio API (whichever the settings choose). */
export const transcribeVoice = (file: Blob, language = "") => {
  const body = new FormData();
  body.append("file", file, "speech.webm");
  return http(`${apiBase()}/api/voice/transcribe?language=${encodeURIComponent(language)}`, { method: "POST", body })
    .then((r) => json<{ text: string }>(r))
    .then((x) => x.text);
};

export const setModelHidden = (id: string, hidden: boolean) => send<ModelsView>("PUT", `/api/models/${id}/hidden`, { hidden });

export type Connections = {
  chatgpt: { logged_in: boolean };
  providers: Provider[];
  data_path: string;
  workdir: string;
};
export const getConnections = () => get<Connections>("/api/connections");

export type DataInfo = { conversations: number; tasks: number; events: number; published: number; db_bytes: number; uploads_bytes: number; published_bytes: number };
export const getDataInfo = () => get<DataInfo>("/api/data/info");
export const clearAllData = () => send<{ deleted: number }>("POST", "/api/data/clear", { confirm: "clear" });
export async function downloadExport(): Promise<void> {
  const r = await http(`${apiBase()}/api/data/export`);
  if (!r.ok) throw new Error(tr("Export failed (HTTP {status})", { status: r.status }));
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = "biomni-lite-export.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export type CatalogModel = {
  id: string;
  name: string;
  context: number | null;
  prompt_per_m: number | null;
  completion_per_m: number | null;
  free: boolean;
  efforts: string[];
  default_effort: string | null;
};
export type CatalogResult = { available: boolean; results: CatalogModel[]; have: string[] };
export const searchCatalog = (q: string, freeOnly: boolean) =>
  get<CatalogResult>(`/api/catalog?q=${encodeURIComponent(q)}&free=${freeOnly}&limit=30`);
export const restoreModels = () => send<ModelsView & { restored: number }>("POST", "/api/models/restore");
export const setModelEffort = (id: string, effort: string) => send<ModelsView>("PUT", `/api/models/${id}/effort`, { effort });

export type Provider = { id: string; name: string; base_url: string; local: boolean; builtin: boolean; has_key: boolean; ready: boolean; keyless?: boolean; consent?: string };
export type ProviderPreset = { id: string; name: string; base_url: string; local: boolean; note: string; keyless?: boolean };
export const listProviders = () => get<{ providers: Provider[]; presets: ProviderPreset[] }>("/api/providers");
export const addProvider = (b: { name: string; base_url: string; api_key: string; preset?: string }) => send<Provider>("POST", "/api/providers", b);
export const updateProvider = (id: string, b: { name?: string; base_url?: string; api_key?: string }) => send<Provider>("PATCH", `/api/providers/${id}`, b);
export const deleteProvider = (id: string) => send<{ ok: boolean; models_removed: number } & ModelsView>("DELETE", `/api/providers/${id}`);
export const setProviderConsent = (id: string, value: "yes" | "no") => send<Provider>("POST", `/api/providers/${id}/consent`, { value });
export const testProvider = (id: string) => send<{ ok: boolean; count?: number; error?: string; seconds: number }>("POST", `/api/providers/${id}/test`);

export type ProviderModels = { available: boolean; error?: string; results: CatalogModel[]; have: string[]; rich?: boolean; total?: number };
export const providerModels = (id: string, q: string, freeOnly: boolean) =>
  get<ProviderModels>(`/api/providers/${id}/models?q=${encodeURIComponent(q)}&free=${freeOnly}&limit=40`);

/** One consolidation pass (see biomni_ui/dream.py): what it merged, judged and approved, and the suggestions still waiting. */
export type DreamRun = {
  id: string;
  started: number;
  finished: number;
  summary: {
    reason: string;
    merged: { kept: string; archived: string; text: string }[];
    suggestions: { approved: number };
    user_notes_with_twins: string[];
    skills: string[];
    waiting: number;
    skipped?: string;
    version_before?: string;
    changes?: { kind: string; id?: string; text?: string; from?: string; to?: string }[];
    model_pass?: { sessions?: number; changed?: number; note?: string; error?: string };
  };
};
export const getDreamRuns = (limit = 5) => get<{ runs: DreamRun[] }>(`/api/dream/runs?limit=${limit}`);
export const runDream = () => send<DreamRun["summary"]>("POST", "/api/dream/run");

/** The ToolUniverse collection: installed version, tool count and its largest families. */
export type ToolUniverseStatus = { version: string; count: number; families: { name: string; count: number }[]; error?: string };
export const getToolUniverse = () => get<ToolUniverseStatus>("/api/tooluniverse");
export const searchToolUniverse = (q: string, limit = 10) =>
  get<{ text: string }>(`/api/tooluniverse/search?q=${encodeURIComponent(q)}&limit=${limit}`);

/** One page of the ToolUniverse tools, filtered by keywords (name or description). */
export type ToolUniverseTool = { name: string; description: string; required: string[] };
export const listToolUniverse = (q: string, offset = 0, limit = 50) =>
  get<{ total: number; offset: number; items: ToolUniverseTool[] }>(
    `/api/tooluniverse/tools?q=${encodeURIComponent(q)}&offset=${offset}&limit=${limit}`,
  );

/** MCP servers (see biomni_ui/mcp_client.py). A key is sent once, on add, and never returned in full. */
export type McpServer = { id: string; name: string; url: string; header: string; key_hint: string; enabled: boolean; note: string };
export type McpPreset = { id: string; name: string; url: string; header: string; note: string; added: boolean };
export const getMcp = () => get<{ servers: McpServer[]; presets: McpPreset[] }>("/api/mcp");
export const addMcp = (body: { name: string; url: string; key: string; header?: string; note?: string; preset_id?: string | null }) =>
  send<{ id: string }>("POST", "/api/mcp", body);
export const setMcpEnabled = (id: string, enabled: boolean) => send<{ servers: McpServer[] }>("PUT", `/api/mcp/${id}/enabled`, { enabled });
export const removeMcp = (id: string) => send<{ servers: McpServer[] }>("DELETE", `/api/mcp/${id}`);
export const testMcp = (id: string) => send<{ ok: boolean; tools: { name: string; description: string }[] }>("POST", `/api/mcp/${id}/test`);

/** File libraries: folders on this computer that the agent can search and read (see biomni_ui/libraries.py). */
export type FileLibrary = { import_target?: number; id: string; name: string; path: string; added: number; indexed: number | null; files: number; category: string };
export type LibrarySearchHit = { library: string; library_id: string; path: string; kind: string; size: number; mtime: number; score: number; snippet: string; in_name: boolean };
export type LibraryCategory = { id: string; name: string; builtin: boolean; folders: number; files?: number; top?: boolean };
export type LibraryFile = { rel: string; kind: string; size: number; mtime: number; starred: boolean; note: string; has_text: boolean };
/** The main library folder and the folder of each sub-library (where its imported files go): Library home edits them, the agent is told them. */
export type LibraryPaths = {
  root: string;
  default_root: string;
  categories: { id: string; name: string; builtin: boolean; path: string; default_path: string; custom: boolean }[];
  /** The two sub-libraries that are not folders of files: the websites (a copy is kept in the folder) and the research templates (kept in it). */
  extras: { id: "sites" | "research_templates"; name: string; path: string; default_path: string; custom: boolean }[];
};
export const getLibraryPaths = () => get<LibraryPaths>("/api/library/paths");
export type SavedFile = { name: string; path: string; rel: string; library: string; category: string; existing: boolean };
export type SavedToLibrary = { status: "saved" | "existing" | "link_only"; category: string; title: string; files: SavedFile[]; attachments: { url: string; name: string }[]; message: string };
export type WordRun = { t?: string; img?: { src: string; kind?: string }; b?: 1; i?: 1; u?: 1; s?: 1; v?: "sup" | "sub"; change?: "ins" | "del"; id?: string; by?: string; c?: string[] };
export type WordBlock =
  | { type: "p"; n: number; runs: WordRun[]; heading?: number; list?: number; align?: "center" | "right" | "both" }
  | { type: "table"; rows: { blocks: WordBlock[]; span: number; continued?: boolean }[][] };
export type WordDoc = {
  name: string;
  version: string;
  blocks: WordBlock[];
  comments: { id: string; author: string; date: string; text: string }[];
  changes: { id: string; type: "ins" | "del" | "format"; author: string; date: string; text: string; para: number }[];
};
export type WordChange = { op: "comment" | "replace" | "accept" | "reject" | "accept_all" | "reject_all" | "delete_comment"; version: string; para?: number; start?: number; quote?: string; text?: string; id?: string };
/** A Word file as the page reviews it, and one change to it (a comment, a tracked edit, accepting or rejecting changes). */
export const getWordDoc = (path: string) => get<WordDoc>(`/api/files/docx?p=${encodeURIComponent(path)}`);
export const changeWordDoc = (path: string, change: WordChange) => send<WordDoc>("POST", "/api/files/docx", { p: path, ...change });
/** A PDF to read and annotate: a result or library file (`path`) or a paper of the paper library (`paper`). */
export type PdfSource = { path?: string; paper?: string };
export type PdfDoc = { name: string; version: string; pages: [number, number][]; annotations: { page: number; xref: number; type: string; author: string; text: string; quote: string; rect: number[] }[] };
export type PdfChange = { op: "add" | "delete"; version: string; page: number; first?: number; last?: number; kind?: "highlight" | "underline" | "strikeout" | "note"; text?: string; point?: [number, number]; xref?: number };
const pdfQuery = (s: PdfSource) => (s.paper ? `paper=${encodeURIComponent(s.paper)}` : `p=${encodeURIComponent(s.path ?? "")}`);
export const getPdfDoc = (s: PdfSource) => get<PdfDoc>(`/api/pdf-review?${pdfQuery(s)}`);
export const pdfPageUrl = (s: PdfSource, page: number, zoom: number, version: string) => withToken(`${apiBase()}/api/pdf-review/page?${pdfQuery(s)}&n=${page}&zoom=${zoom}&v=${version}`);
export const getPdfWords = (s: PdfSource, page: number) => get<{ words: [number, number, number, number, string, number][] }>(`/api/pdf-review/words?${pdfQuery(s)}&n=${page}`);
export const changePdf = (s: PdfSource, change: PdfChange) => send<PdfDoc>("POST", "/api/pdf-review", { p: s.path ?? "", paper: s.paper ?? "", ...change });
export type SheetPage = {
  sheets: { name: string; rows: number; cols: number; hidden: boolean }[];
  sheet: string;
  start: number;
  total_rows: number;
  total_cols: number;
  page_rows: number;
  widths: Record<number, number>;
  frozen: { row: number; col: number };
  styles: import("./sheet-grid").SheetStyle[];
  rows: import("./sheet-grid").SheetCell[][];
  merges: number[][];
  hits: [number, number][];
};
/** A page of rows of a spreadsheet, and where a search text appears in the whole sheet. */
export const getSheet = (path: string, sheet = "", start = 0, q = "") =>
  get<SheetPage>(`/api/files/sheet?p=${encodeURIComponent(path)}&sheet=${encodeURIComponent(sheet)}&start=${start}&q=${encodeURIComponent(q)}`);
/** Keep a web page, a regulation or a document from the web in the library, with its address and date. */
export const saveUrlToLibrary = (body: { url: string; category?: string; title?: string; note?: string; attachments?: boolean }) => send<SavedToLibrary>("POST", "/api/libraries/save-url", body);
/** Copy a file on this computer into a category of the library. */
export const importFileToLibrary = (category: string, source: string) => send<{ category: string; path: string; rel: string; existing: boolean }>("POST", "/api/libraries/import", { category, source });
export const putLibraryPaths = (body: { root?: string; category?: string; extra?: "sites" | "research_templates"; path?: string }) => send<LibraryPaths>("PUT", "/api/library/paths", body);
/** Opens the system folder dialog on this computer; the folder chosen, or "" when it was closed. */
export const pickFolder = (start: string, title: string) => send<{ path: string }>("POST", "/api/system/pick-folder", { start, title });
export const paperCountsByProject = () => get<Record<string, number>>("/api/papers/project-counts");
/** What a project uses of the master library (level 1 of the library): the ids of its folders and websites. */
export type ProjectLinks = { library: string[]; site: string[] };
export const getProjectLinks = (project: string) => get<ProjectLinks>(`/api/project-links?project=${encodeURIComponent(project)}`);
export const setProjectLink = (kind: "library" | "site", ref: string, project: string, on: boolean) => send<ProjectLinks>("PUT", "/api/project-links", { kind, ref, project, on });
export type ImportTarget = { category: string; name: string; target: FileLibrary | null; default_path: string };
export const getImportTargets = () => get<{ targets: ImportTarget[] }>("/api/library-import-targets");
export const setImportTarget = (libId: string) => send<{ ok: boolean }>("PUT", `/api/libraries/${encodeURIComponent(libId)}/import-target`);
export const getLibraries = () => get<{ libraries: FileLibrary[] }>("/api/libraries");
/** Adds a folder to a category. With `create`, a folder that does not exist is made, and a plain name becomes a new folder inside the category's own folder. */
export const addLibrary = (path: string, name = "", category = "other", create = false) => send<FileLibrary>("POST", "/api/libraries", { path, name, category, create });
export const renameLibrary = (id: string, name: string) => send<{ libraries: FileLibrary[] }>("PUT", `/api/libraries/${encodeURIComponent(id)}/name`, { name });
/** Reads every folder of the library again so that the home shows what is on disk now. */
export const syncLibraries = () => send<{ libraries: FileLibrary[]; categories: LibraryCategory[] }>("POST", "/api/libraries/sync");
/** Deletes a file of a library folder: it goes to the trash and can be brought back. */
export const deleteLibraryFile = (id: string, rel: string) => send<{ trash_id: string; rel: string }>("DELETE", `/api/libraries/${encodeURIComponent(id)}/file?rel=${encodeURIComponent(rel)}`);
export const getLibraryCategories = () => get<{ categories: LibraryCategory[] }>("/api/library/categories");
export const addLibraryCategory = (name: string) => send<{ category: LibraryCategory; categories: LibraryCategory[] }>("POST", "/api/library/categories", { name });
export const renameLibraryCategory = (id: string, name: string) => send<{ categories: LibraryCategory[] }>("PUT", `/api/library/categories/${id}`, { name });
export const deleteLibraryCategory = (id: string) => send<{ categories: LibraryCategory[]; libraries: FileLibrary[] }>("DELETE", `/api/library/categories/${id}`);
/** A file dragged onto the library or chosen with Add file: saved into the category's import folder (under `subdir` for a dropped folder) and indexed. */
export async function uploadToLibrary(category: string, file: File, subdir = ""): Promise<{ category: string; library: string; path: string; rel: string; existing: boolean }> {
  const fd = new FormData();
  fd.append("file", file);
  return json(await http(`${apiBase()}/api/libraries/upload?category=${encodeURIComponent(category)}&subdir=${encodeURIComponent(subdir)}`, { method: "POST", body: fd }));
}
/** The order of the categories in the library's left column. */
export const reorderLibraryCategories = (ids: string[]) => send<{ categories: LibraryCategory[] }>("PUT", "/api/library/categories-order", { ids });
export const moveLibrary = (id: string, category: string) => send<{ libraries: FileLibrary[] }>("PUT", `/api/libraries/${id}`, { category });
export const getLibraryFiles = (id: string) => get<{ files: LibraryFile[] }>(`/api/libraries/${id}/files`);
export const reindexLibrary = (id: string) => send<{ counts: { files: number; removed: number }; libraries: FileLibrary[] }>("POST", `/api/libraries/${id}/reindex`);
export const removeLibrary = (id: string) => send<{ libraries: FileLibrary[] }>("DELETE", `/api/libraries/${id}`);
export const searchLibraries = (q: string, scope: { category?: string; library_id?: string; limit?: number } = {}) =>
  get<{ results: LibrarySearchHit[] }>(
    `/api/libraries/search?q=${encodeURIComponent(q)}&limit=${scope.limit ?? 20}${scope.category ? `&category=${encodeURIComponent(scope.category)}` : ""}${scope.library_id ? `&library_id=${encodeURIComponent(scope.library_id)}` : ""}`,
  );
/** A file of a library folder, to open in a tab or (with download) to save. */
export const libraryFileUrl = (id: string, rel: string, download = false) =>
  withToken(`${apiBase()}/api/libraries/${id}/file?rel=${encodeURIComponent(rel)}${download ? "&download=true" : ""}`);
/** The start of a file's text, for the preview (not readable for scans and other files without text). */
export const libraryFileText = (id: string, rel: string) =>
  get<{ text: string; truncated: boolean; readable: boolean }>(`/api/libraries/${id}/text?rel=${encodeURIComponent(rel)}`);
/** Star a file or write a note on it. */
export const setLibraryFileMeta = (id: string, rel: string, meta: { starred?: boolean; note?: string }) =>
  send<{ rel: string; starred: boolean; note: string }>("PUT", `/api/libraries/${id}/meta`, { rel, ...meta });

/** The knowledge base: the saved papers and the files of the folders, searched, read and scoped together. */
export type KbKind = "paper" | "file" | "page" | "site";
export type KbItem = { id: string; kind: KbKind; title: string; subtitle: string; ref?: string; source?: string; updated?: number; snippet?: string; score?: number };
export type KbCounts = { paper: number; file: number; page: number; site?: number; all: number };
export type KbScope = { level: "project" | "conversation"; ref_id: string } | null;
const kbScopeQs = (scope: KbScope) => (scope ? `&level=${scope.level}&ref_id=${encodeURIComponent(scope.ref_id)}` : "");
export const kbSearch = (q: string, kind: KbKind | "" = "", scope: KbScope = null) =>
  get<{ results: KbItem[] }>(`/api/kb/search?q=${encodeURIComponent(q)}&kind=${kind}&limit=40${kbScopeQs(scope)}`);
export const kbItems = (kind: KbKind | "" = "", scope: KbScope = null) =>
  get<{ items: KbItem[]; counts: KbCounts }>(`/api/kb/items?kind=${kind}&limit=200${kbScopeQs(scope)}`);
export const kbItem = (id: string) => get<KbItem & { links: { level: string; ref_id: string }[] }>(`/api/kb/item?id=${encodeURIComponent(id)}`);
export const kbTextUrl = (id: string) => withToken(`${apiBase()}/api/kb/text?id=${encodeURIComponent(id)}`);
export const kbLink = (id: string, level: "project" | "conversation", ref_id: string) =>
  send<{ links: { level: string; ref_id: string }[] }>("POST", "/api/kb/links", { id, level, ref_id });
export const kbUnlink = (id: string, level: string, ref_id: string) =>
  send<{ links: { level: string; ref_id: string }[] }>("DELETE", `/api/kb/links?id=${encodeURIComponent(id)}&level=${level}&ref_id=${encodeURIComponent(ref_id)}`);
export const kbRebuild = () => send<{ papers: number; files: number; pages: number }>("POST", "/api/kb/rebuild");

/** Notion: the pages the user shares with an integration they created. The token is kept on this computer and never sent back. */
export type NotionSyncResult = {
  found: number;
  added: number;
  updated: number;
  unchanged: number;
  removed: number;
  failed: { id: string; title: string; error: string }[];
  complete: boolean;
  synced: number;
};
export type NotionStatus = {
  connected: boolean;
  token_hint: string;
  workspace: string;
  pages: number;
  last_sync: number;
  last_result: NotionSyncResult | null;
  running: boolean;
  done: number;
  total: number;
  phase: string;
  error: string;
};
export const notionStatus = () => get<NotionStatus>("/api/notion");
export const notionConnect = (token: string) => send<NotionStatus>("PUT", "/api/notion/token", { token });
export const notionSync = () => send<NotionStatus>("POST", "/api/notion/sync");
export const notionDisconnect = () => send<NotionStatus>("DELETE", "/api/notion");

/** The paper library: papers saved by PMID, DOI or link, with reading status, tags and a note. */
export type PaperStatus = "to_read" | "reading" | "done";
export type SavedPaper = {
  id: string;
  key: string;
  title: string;
  authors: string;
  journal: string;
  year: string;
  doi: string;
  url: string;
  status: PaperStatus;
  tags: string[];
  note: string;
  added: number;
  updated: number;
  has_pdf: boolean;
  has_text: boolean;
  pdf_source: string;
  pdf_note: string;
  /** the file name of the PDF in the PDF folder */
  pdf_path?: string;
  /** when the full text was last looked for (seconds; 0 never), and the paper's own page */
  ft_checked?: number;
  ft_landing?: string;
  pmcid: string;
  zotero_key: string;
  abstract: string;
  volume: string;
  issue: string;
  pages: string;
  /** 0 to 5 stars */
  rating: number;
  /** The authors split into family name, particle ("van den"), given names and suffix. */
  author_list: Author[];
  /** How many names were split from text and may be wrong: the detail pane asks the user to confirm them. */
  authors_unsure: number;
  /** The kind of reference (a journal article, a book, a thesis…): the citation styles format each kind differently. */
  doc_type: DocType;
  publisher: string;
  /** What the retraction check found (Crossref): retracted, under an expression of concern or corrected; null when nothing was found. */
  retraction: Retraction | null;
  /** When it was last checked (seconds since 1970); 0 when never. */
  retraction_checked: number;
};
export type DocType = "article-journal" | "paper-conference" | "article" | "book" | "chapter" | "thesis" | "report" | "patent" | "webpage" | "dataset";
/** The kinds of reference, with the name of the “container” field each one has (journal, proceedings, book title, university…). */
export const DOC_TYPES: { id: DocType; label: string; container: string }[] = [
  { id: "article-journal", label: "Journal article", container: "Journal" },
  { id: "paper-conference", label: "Conference paper", container: "Proceedings" },
  { id: "article", label: "Preprint", container: "Server or journal" },
  { id: "book", label: "Book", container: "Series" },
  { id: "chapter", label: "Book chapter", container: "Book title" },
  { id: "thesis", label: "Thesis", container: "University" },
  { id: "report", label: "Report", container: "Institution" },
  { id: "patent", label: "Patent", container: "Patent office" },
  { id: "webpage", label: "Web page", container: "Website" },
  { id: "dataset", label: "Dataset", container: "Repository" },
];
export type Retraction = { state: "retracted" | "concern" | "corrected"; notices: { type: string; doi: string; source: string }[] };
export type Author = { family: string; particle: string; given: string; suffix: string; literal: string; guess: boolean };
export type PaperCounts = { to_read: number; reading: number; done: number; all: number };
/** Where papers are shown: the whole library, one project, or one conversation. */
export type PaperScope = { level: "project" | "conversation"; ref_id: string } | null;
const scopeQs = (scope: PaperScope) => (scope ? `&level=${scope.level}&ref_id=${encodeURIComponent(scope.ref_id)}` : "");
export const listPapers = (status?: PaperStatus | "", q = "", scope: PaperScope = null, fulltext = false) => {
  const qs = new URLSearchParams();
  if (status) qs.set("status", status);
  if (q.trim()) qs.set("q", q.trim());
  if (fulltext && q.trim()) qs.set("fulltext", "true");
  const extra = scopeQs(scope);
  return get<{ papers: SavedPaper[]; counts: PaperCounts }>(`/api/papers?${qs}${extra}`);
};
export const savePaper = (identifier: string, conversation_id = "", project_id = "") =>
  send<{ paper: SavedPaper; existed: boolean }>("POST", "/api/papers", { identifier, conversation_id, project_id });
export type BatchResult = { identifier: string; status: "added" | "existed" | "error"; paper: SavedPaper | null; error: string };
export const savePapersBatch = (text: string, conversation_id = "", project_id = "") =>
  send<{ results: BatchResult[]; added: number; counts: PaperCounts }>("POST", "/api/papers/batch", { text, conversation_id, project_id });
export type PaperFields = Partial<Record<"title" | "authors" | "journal" | "year" | "doi" | "abstract" | "volume" | "issue" | "pages" | "publisher" | "doc_type", string>>;
/** What saving these identifiers would add (nothing is saved): one entry per identifier, with the papers the library already has marked. */
export type PaperPreview = { identifier: string; ok: boolean; existing: string | null; title: string; authors: string; journal: string; year: string; doi: string; error: string };
export const previewPapers = (text: string) => send<{ items: PaperPreview[] }>("POST", "/api/papers/preview", { text });
export type CheckResult = { id: string; status: "checked" | "skipped" | "failed" | "updated" | "same" | "mismatch" | "no_source"; state?: string; message: string };
/** Ask Crossref whether papers were retracted or corrected (by DOI), and replace guessed author names by the ones the DOI gives. */
export const checkRetractions = (ids: string[]) => send<{ results: CheckResult[] }>("POST", "/api/papers/check-retractions", { ids });
/** Fill in the abstract, volume, issue, pages and publisher the papers are missing, from their DOI or PMID (nothing present is changed). */
export const completeDetails = (ids: string[]) => send<{ results: (CheckResult & { fields: string[] })[] }>("POST", "/api/papers/complete-details", { ids });
export const verifyAuthors = (ids: string[]) => send<{ results: CheckResult[] }>("POST", "/api/papers/verify-authors", { ids });
export type PaperPatch = { status?: PaperStatus; tags?: string; note?: string; rating?: number; fields?: PaperFields };
export const updatePaper = (id: string, patch: PaperPatch) =>
  send<SavedPaper>("PUT", `/api/papers/${id}`, patch);
export const deletePaper = (id: string) => send<{ ok: boolean }>("DELETE", `/api/papers/${id}`);
export const linkPaper = (id: string, level: "project" | "conversation", ref_id: string) =>
  send<{ links: { level: string; ref_id: string }[] }>("POST", `/api/papers/${id}/links`, { level, ref_id });
export const unlinkPaper = (id: string, level: string, ref_id: string) =>
  send<{ links: { level: string; ref_id: string }[] }>("DELETE", `/api/papers/${id}/links?level=${level}&ref_id=${encodeURIComponent(ref_id)}`);
export type FullTextTry = { source: string; result: string };
export const fetchPaperPdf = (id: string) =>
  send<{ ok: boolean; source: string; source_name?: string; kind?: "pdf" | "text" | ""; message: string; tried?: FullTextTry[]; landing_url?: string; paper: SavedPaper }>("POST", `/api/papers/${id}/pdf/fetch`);
/** The person found the PDF's address on the publisher's page: it is downloaded and kept for the paper. */
export const attachPaperPdfUrl = (id: string, url: string) => send<SavedPaper>("POST", `/api/papers/${id}/pdf/url`, { url });
export type FullTextBatch = { running: boolean; total: number; done: number; found: number; failed: number; current: string; missing: number };
/** Look for the full text of every paper that has none, in the background. */
export const startFulltextBatch = () => send<FullTextBatch>("POST", "/api/papers/fulltext/batch");
export const getFulltextBatch = () => get<FullTextBatch>("/api/papers/fulltext/batch");
export type PdfMatch = { file: string; name: string; by: string; doi: string; title: string; paper_id: string; paper_title: string; error?: string };
export type PdfScan = { folder: string; matched: PdfMatch[]; created: PdfMatch[]; unmatched: PdfMatch[]; kept: number };
/** Match the PDFs of a folder to the papers of the library (the PDF folder when none is given); with `create`, a PDF carrying a DOI the library lacks adds that paper. */
export const scanPdfFolder = (folder: string, create: boolean) => send<PdfScan>("POST", "/api/papers/pdfs/scan", { folder, create });
/** A PDF dragged onto the paper library: attached to its paper, or the paper is added from the DOI in it. */
export async function dropPdf(file: File): Promise<{ status: "attached" | "created" | "has_pdf" | "unmatched" | "error"; paper: SavedPaper | null; by: string; doi: string; title: string; error?: string }> {
  const fd = new FormData();
  fd.append("file", file);
  return json(await http(`${apiBase()}/api/papers/pdfs/drop`, { method: "POST", body: fd }));
}
/** The user's own PDF, sent as the body of the request. */
export const uploadPaperPdf = (id: string, file: File) =>
  http(`${apiBase()}/api/papers/${id}/pdf`, { method: "POST", headers: { "Content-Type": "application/pdf" }, body: file })
    .then((r) => json<SavedPaper>(r));
/** The PDF shown in place (the page's own reader); `download` saves the file instead. */
export const paperPdfUrl = (id: string, download = false) => withToken(`${apiBase()}/api/papers/${id}/pdf${download ? "?download=1" : ""}`);
export type PdfNaming = { rule: string; folder: string; index: string; renames: { id: string; title: string; old: string; new: string }[] };
export const getPdfNaming = () => get<PdfNaming>("/api/paper-files/naming");
export const renamePdfs = () => send<{ renamed: { id: string; old: string; new: string }[]; failed: { old: string; error: string }[]; index: string }>("POST", "/api/paper-files/rename");
export const paperTextUrl = (id: string) => withToken(`${apiBase()}/api/papers/${id}/text`);
export type PaperSettings = {
  unpaywall_email: string;
  auto_fulltext: boolean;
  pdf_dir: string;
  zotero: { library_id: string; library_type: "user" | "group"; api_key_set: boolean; api_key_hint: string };
  paperqa: { enabled: boolean; base_url: string; model: string; api_key_set: boolean; api_key_hint: string; env_endpoint: boolean };
};
export const getPaperSettings = () => get<PaperSettings>("/api/paper-settings");
export const savePaperSettings = (patch: {
  unpaywall_email?: string;
  auto_fulltext?: boolean;
  zotero?: { library_id?: string; library_type?: "user" | "group"; api_key?: string };
  paperqa?: { enabled?: boolean; base_url?: string; model?: string; api_key?: string };
}) =>
  send<PaperSettings>("PUT", "/api/paper-settings", patch);
export const testZotero = () => send<{ ok: boolean; info: Record<string, unknown> }>("POST", "/api/papers/zotero/test");
export type ZoteroResult = { id: string; status: "pushed" | "exists" | "failed"; message: string };
export const pullFromZotero = (limit = 200, project_id = "", with_pdfs = false) =>
  send<ImportResult>("POST", "/api/papers/zotero/pull", { limit, project_id, with_pdfs });
export const pushToZotero = (body: { paper_ids?: string[]; level?: string; ref_id?: string }) =>
  send<{ results: ZoteroResult[]; pushed: number }>("POST", "/api/papers/zotero/push", body);
/** The export is a file: the caller turns the response into a download. */
export type CitationNode = { id: string; title: string; year: number | string; doi: string; pmid: string; cited_by: number; authors: string; venue: string; in_library: boolean };
export type CitationGraph = {
  center: CitationNode | null;
  references: CitationNode[];
  cited_by: CitationNode[];
  edges: { from: string; to: string }[];
  counts: { references: number; cited_by: number };
  message: string;
};
/** What a paper cites and what cites it (OpenAlex), one hop each way. Ask again with another node's id to make it the centre. */
export const getCitationGraph = (id: string, limit = 15) => get<CitationGraph>(`/api/papers/graph?id=${encodeURIComponent(id)}&limit=${limit}`);
export type ExportFormat = "csv" | "bibtex" | "ris" | "csl" | "gbt" | "apa" | "ieee" | "vancouver" | "harvard" | `csl:${string}`;
export const paperExportUrl = (format: ExportFormat, status?: PaperStatus | "", scope: PaperScope = null, ids: string[] = [], inline = false) =>
  withToken(`${apiBase()}/api/papers/export?format=${format}${status ? `&status=${status}` : ""}${scopeQs(scope)}${ids.length ? `&ids=${ids.map(encodeURIComponent).join(",")}` : ""}${inline ? "&inline=true" : ""}`);
/** A citation style of the Citation Style Language project (about 10,000: APA, Nature, GB/T 7714, a journal’s own…). */
export type CslStyle = { id: string; title: string; kind: "independent" | "journal" | "mine" };
export type CslStyles = { available: boolean; common: CslStyle[]; mine: CslStyle[]; results: CslStyle[]; total: number };
export const getCslStyles = (q = "", limit = 40) => get<CslStyles>(`/api/library/csl-styles?q=${encodeURIComponent(q)}&limit=${limit}`);
export const addCslStyle = (xml: string) => send<CslStyle>("POST", "/api/library/csl-styles", { xml });
export const deleteCslStyle = (id: string) => send<{ ok: boolean }>("DELETE", `/api/library/csl-styles/${encodeURIComponent(id)}`);
/** The references of the chosen papers in a style, as plain text and as HTML (italics kept, for pasting into Word). */
export const paperCitation = (ids: string[], style: string) =>
  get<{ style: string; count: number; text: string; html: string }>(`/api/papers/cite?ids=${ids.map(encodeURIComponent).join(",")}&style=${encodeURIComponent(style)}`);
/** The references of the chosen papers as text in a style (APA, IEEE, Vancouver, Harvard, GB/T) or format, to copy into a manuscript. */
export const paperCitationText = (format: ExportFormat, ids: string[]) =>
  http(paperExportUrl(format, "", null, ids, true)).then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))));

/** Memory versions: one saved before each consolidation pass, and before each restore. */
export type DreamVersion = { id: string; created: number; reason: string; size: number };
export type DreamVersions = { versions: DreamVersion[]; trigger: { min_hours: number; min_tasks: number; last_pass: number; due: boolean } };
export const getDreamVersions = () => get<DreamVersions>("/api/dream/versions");
export const restoreDreamVersion = (id: string) =>
  send<{ restored_from: string; undo_version: string; restored: number; archived: number }>("POST", `/api/dream/versions/${id}/restore`);

/** The inbox: what the agent noticed between sessions (see biomni_ui/proactive.py). */
export type InboxItem = { id: string; created: number; kind: string; title: string; body: string; link: Record<string, string>; seen: number };
export const getInbox = (limit = 40) => get<{ items: InboxItem[] }>(`/api/inbox?limit=${limit}`);
export const markInboxSeen = (id: string) => send<{ items: InboxItem[] }>("POST", `/api/inbox/${id}/seen`);
export const markAllInboxSeen = () => send<{ items: InboxItem[] }>("POST", "/api/inbox/seen");

/** Round 2: key-facts cards, importing and merging papers, and the idle work (biomni_ui/paper_cards.py, paper_import.py, idle.py). */
export type CardFacts = { question?: string; method?: string; data?: string; results?: string; limitations?: string; takeaway?: string };
export type PaperCard = { paper_id: string; facts: CardFacts; source: "fulltext" | "edited" | ""; made_by: string; updated: number };
export const getPaperCard = (id: string) => get<{ card: PaperCard | null }>(`/api/papers/${id}/card`);
export const makePaperCard = (id: string) => send<{ card: PaperCard }>("POST", `/api/papers/${id}/card`);
export const editPaperCard = (id: string, facts: CardFacts) => send<{ card: PaperCard }>("PUT", `/api/papers/${id}/card`, facts);
export const deletePaperCard = (id: string) => send<{ ok: boolean }>("DELETE", `/api/papers/${id}/card`);
export type ImportFormat = "auto" | "ris" | "bibtex" | "endnote" | "csljson";
export type ImportResult = {
  /** With Zotero's PDFs: how many came across and how many could not be downloaded. */
  pdfs?: { saved: number; failed: number };
  added: number;
  existed: number;
  skipped: number;
  total: number;
  results: { title: string; status: "added" | "existed" | "skipped"; paper_id: string | null; reason: string }[];
};
export const importPapers = (format: ImportFormat, text: string, label = "", project_id = "", conversation_id = "") =>
  send<ImportResult>("POST", "/api/papers/import", { format, text, label, project_id, conversation_id });
export const paperDuplicates = () => get<{ groups: SavedPaper[][] }>("/api/papers/duplicates");
export const mergePapers = (keep: string, drop: string) => send<{ paper: SavedPaper }>("POST", "/api/papers/merge", { keep, drop });
export type IdleWatch = { project_id: string; query: string; last_run: number };
export type IdleRun = { kind: string; subject: string; started: number; result: string };
export type IdleState = { enabled: boolean; daily_budget: number; spent_today: number; budget_left: number; watches: IdleWatch[]; last_runs: IdleRun[] };
export const getIdle = () => get<IdleState>("/api/idle");
export const saveIdle = (patch: { enabled?: boolean; daily_budget?: number }) => send<IdleState>("PUT", "/api/idle", patch);
export const watchProject = (project_id: string, query: string) => send<IdleState>("PUT", "/api/idle/watch", { project_id, query });
export const unwatchProject = (project_id: string) => send<IdleState>("DELETE", `/api/idle/watch/${encodeURIComponent(project_id)}`);
export const runIdleNow = () => send<{ status: string; digests?: number; reviewed?: number }>("POST", "/api/idle/run");

/** Patent sources with the user's own account (biomni_ui/patents.py): only a short hint of a saved token is ever returned. */
export type PatentKeysState = { lens: { set: boolean; hint: string } };
export const getPatentKeys = () => get<PatentKeysState>("/api/patent-keys");
export const setLensToken = (lens_token: string | null) => send<PatentKeysState>("PUT", "/api/patent-keys", { lens_token });

// Plugins: every connector the app uses, from plugins/<id>/plugin.json (see docs/PLUGINS_2026-11-12.md)
export type PluginCheck = { ok: boolean | null; detail: string; checked: number; seconds: number };
/** One adjustable setting of a capability plugin, with the user's current value (see plugins.py). */
export type PluginSetting = {
  key: string;
  label: string;
  type: "bool" | "int" | "choice" | "text" | "secret";
  default: string | number | boolean;
  options: string[];
  min: number | null;
  max: number | null;
  hint: string;
  /** null for a secret: its value is never sent to the page, only whether it is set */
  value: string | number | boolean | null;
  set?: boolean;
};
export type PluginItem = {
  always?: boolean;
  custom?: boolean;
  key_hint?: string;
  id: string;
  kind: "database" | "mcp" | "knowledge" | "capability";
  version?: string;
  skill?: boolean;
  settings?: PluginSetting[];
  kb_kind?: string;
  count?: number;
  title: string;
  order: number;
  description: string;
  tools: string[];
  enabled: boolean;
  added?: boolean;
  key_set?: boolean;
  checkable: boolean;
  check: PluginCheck | null;
  probe?: string | null;
  requires?: string;
  requirement_met?: boolean;
  url?: string;
  note?: string;
  /** mcp: the vendor's address is not in the app, so the user enters it */
  needs_address?: boolean;
  /** mcp: the query parameter the key travels in, when the server wants it in its address (PatSnap: apikey) */
  key_param?: string;
};
export type PluginsState = { plugins: PluginItem[]; errors: string[] };
export const getPlugins = () => get<PluginsState>("/api/plugins");
export const setPluginEnabled = (id: string, enabled: boolean) => send<PluginsState>("PUT", `/api/plugins/${id}/enabled`, { enabled });
/** Save the user's values for a capability's settings; the server checks each one against the plugin's manifest. */
export const savePluginSettings = (id: string, values: Record<string, unknown>) => send<PluginsState>("PUT", `/api/plugins/${id}/settings`, { values });
// Community: remote connectors the vendors publish (biomni_ui/community_connectors.json). Adding one stores only its address.
export type CommunityConnector = {
  id: string;
  name: string;
  vendor: string;
  url: string;
  description: string;
  key?: string;
  transport?: string;
  status?: string;
  source: string;
  checked_on: string;
  added: boolean;
  enabled?: boolean;
  key_set?: boolean;
};
export type CommunityConnectors = { note: string; entries: CommunityConnector[] };
// P1-7: how long and how structured the proactive agent's answers are
export type AnswerStyle = "concise" | "standard" | "detailed";
export const getAnswerStyle = () => get<{ style: AnswerStyle; styles: AnswerStyle[] }>("/api/assistant/answer-style");
export const setAnswerStyle = (style: AnswerStyle) => send<{ style: AnswerStyle }>("PUT", "/api/assistant/answer-style", { style });
export type CommunityConnectResult = { id: string; connected: boolean; needs_key: boolean; error: string; tools?: number };
export const getCommunityConnectors = () => get<CommunityConnectors>("/api/community/connectors");
/** One click: adds the connector and tries it; it is switched on when its server answers, or reports that it needs a key. */
export const addCommunityConnector = (id: string) => send<CommunityConnectResult & { added: boolean }>("POST", `/api/community/connectors/${id}/add`);
/** The key the server asked for (saved encrypted on this computer), then the connection is tried again. */
export const connectCommunityConnector = (id: string, key: string) => send<CommunityConnectResult>("POST", `/api/community/connectors/${id}/connect`, { key });
// P3-1: sign in to an MCP server with OAuth (the secret is saved encrypted and is never sent back to the page)
export type McpOAuthStatus = { configured: boolean; connected: boolean; auth_url: string; token_url: string; client_id: string; scope: string; secret_set: boolean };
export const getMcpOAuth = (id: string) => get<McpOAuthStatus>(`/api/mcp/${id}/oauth`);
export const putMcpOAuth = (id: string, body: { auth_url: string; token_url: string; client_id: string; client_secret: string; scope: string }) =>
  send<{ id: string; configured: boolean }>("PUT", `/api/mcp/${id}/oauth`, body);
export const startMcpOAuth = (id: string) => get<{ url: string }>(`/api/mcp/${id}/oauth/start`);
export const disconnectMcpOAuth = (id: string) => send<{ id: string; connected: boolean }>("DELETE", `/api/mcp/${id}/oauth`);
// P9: the connected-apps store (vendors' own remote servers; one step where the server allows it)
export type AppStoreState = "not_added" | "needs_client" | "needs_sign_in" | "needs_key" | "connected" | "added_off";
export type AppStoreItem = { id: string; name: string; vendor: string; category: string; auth: "dcr" | "client" | "none" | "key"; url: string;
  description: string; note?: string; checked: string; source: string; state: AppStoreState;
  capabilities?: string; sends_outside?: boolean; changes_data?: boolean };
export type AppStorePack = { id: string; title: string; what: string; skill: string; members: string[] };
/** Where to find more apps: an official page (its status says how far the address was checked) or a community directory (check by hand). */
export type AppStoreSource = { id: string; name: string; url: string; kind: "official" | "community"; status: "" | "verified" | "pending" | "none";
  what: string; checked: string };
export type AppStore = { checked_on: string; note: string; categories: { id: string; title: string; kind?: "app" | "database" }[]; packs: AppStorePack[]; items: AppStoreItem[];
  sources: AppStoreSource[] };
export type AppStoreConnect = { status: "connected" | "sign_in" | "needs_client" | "needs_key" | "failed"; url?: string; message: string };
export const getAppStore = () => get<AppStore>("/api/store");
export type McpProbeResult = {
  id: string;
  auth: string;
  reachable: boolean;
  status: "verified_live" | "auth_required" | "key_required" | "unreachable";
  http_status: number;
  latency_ms: number;
  error?: string;
};
export const probeAppStore = () =>
  send<{ total: number; reachable: number; verified_zero_auth_live: number; results: McpProbeResult[] }>("POST", "/api/store/probe", {});
export const connectFreeMcpServers = () =>
  send<{ total: number; connected: number; results: { id: string; name: string; status: string }[] }>("POST", "/api/store/connect-free", {});
export const connectAppStore = (id: string, key = "") => send<AppStoreConnect>("POST", `/api/store/${id}/connect`, { key });
export const checkPlugin = (id: string) => send<{ check: PluginCheck; plugins: PluginItem[] }>("POST", `/api/plugins/${id}/check`);

// Your profile, what the app learns, and the morning brief (profile.py, brief.py)
export type ProfileDeadline = { id?: string; date: string; what: string };
export type BriefSettings = { enabled: boolean; time: string; quiet_start: string; quiet_end: string; cap: number; prepare_literature: boolean };
export type ProposedDate = { id: string; what: string; date: string; task_id: string };
export type LearnedTopic = { topic: string; count: number; sources: Record<string, number> };
export type UserProfile = {
  first_name: string;
  last_name: string;
  institution: string;
  position: string;
  scholar: string;
  website: string;
  orcid: string;
  areas: string[];
  goals: string;
  languages: string;
  interests: string[];
  projects: string[];
  skills: string[];
  background: string[];
  /** The papers the person wrote, each as "Title. Journal, year." (its own, longer limit). */
  publications: string[];
  /** modules the user added (their title and items) */
  custom_sections: CustomSection[];
  deadlines: ProfileDeadline[];
  brief: BriefSettings;
  learned: LearnedTopic[];
  dismissed: string[];
  learned_at: number;
  updated: number;
  proposed: ProposedDate[];
  rejected: string[];
};
export type ResumeProposal = {
  name: string;
  first_name: string;
  last_name: string;
  position: string;
  institution: string;
  languages: string;
  scholar: string;
  orcid: string;
  website: string;
  interests: string[];
  projects: string[];
  skills: string[];
  background: string[];
  publications?: string[];
  /** where the proposal came from: "resume", "resume_local", "orcid", "website" or "search" */
  source: string;
  sources_used?: string[];
  auto_saved?: boolean;
  profile?: UserProfile;
};
/** The ORCID iD's public record, as a proposal (or merged & saved directly when autoSave=true). */
export const importOrcid = (orcid: string, autoSave = false) =>
  send<ResumeProposal>("POST", `/api/profile/import/orcid?auto_save=${autoSave ? "true" : "false"}`, { orcid });
/** The fields a personal or lab web page gives, read with the model (or local heuristic fallback). */
export const importWebsite = (url: string, autoSave = false) =>
  send<ResumeProposal>("POST", `/api/profile/import/website?auto_save=${autoSave ? "true" : "false"}`, { url });
/** Smart multi-source academic search (OpenAlex + ORCID + PubMed + Exa). Works with or without an LLM. */
export const importNameSearch = (name: string, institution: string, autoSave = false) =>
  send<ResumeProposal>("POST", `/api/profile/import/search?auto_save=${autoSave ? "true" : "false"}`, { name, institution });
export type FocusTopic = { topic: string; score: number; from: string };
export type BriefTuning = { cap: number; configured_cap: number; too_many: number; suppressed: string[]; useful: Record<string, number>; not_useful: Record<string, number> };
export const getProfile = () => get<UserProfile>("/api/profile");
export const saveProfile = (patch: Partial<UserProfile>) => send<UserProfile>("PUT", "/api/profile", patch);
export const readResume = (text: string, autoSave = false) =>
  send<ResumeProposal>("POST", `/api/profile/resume?auto_save=${autoSave ? "true" : "false"}`, { text });
/** The fields again, from the CV kept for the agent (after a reload the form is empty, the kept CV is not). */
export const readKeptCv = () => send<ResumeProposal>("POST", "/api/profile/resume/kept");

/** A CV file read on this computer (with local heuristic fallback): its text, and the fields proposed from it. */
export type ResumeFileResult = ResumeProposal & { text: string; file: string; chars: number };
export const readResumeFile = async (file: File, signal?: AbortSignal, keep = false, autoSave = false) => {
  const fd = new FormData();
  fd.append("file", file);
  return json<ResumeFileResult & { saved?: KeptCv | null }>(
    await http(`${apiBase()}/api/profile/resume/file?keep=${keep ? "true" : "false"}&auto_save=${autoSave ? "true" : "false"}`, { method: "POST", body: fd, signal }),
  );
};
/** The CV the user chose to keep for the agent (its name, size and date; the text is not sent back). */
export type KeptCv = { name: string; chars: number; saved_at: number };
export const getKeptCv = () => get<{ cv: KeptCv | null }>("/api/profile/cv");
export const removeKeptCv = () => send<{ ok: boolean }>("DELETE", "/api/profile/cv");
export const keptCvFileUrl = () => withToken(`${apiBase()}/api/profile/cv/file`);
export const learnNow = () => send<{ topics: LearnedTopic[]; focus: FocusTopic[] }>("POST", "/api/profile/learn");
export const forgetLearned = (topic: string) => send<UserProfile>("DELETE", `/api/profile/learned/${encodeURIComponent(topic)}`);
export const getBrief = () => get<{ tuning: BriefTuning; focus: FocusTopic[] }>("/api/brief");
export const scanDatesNow = () => send<{ read: number; suggested: number }>("POST", "/api/profile/commitments/scan");
export const acceptDate = (id: string) => send<UserProfile>("POST", `/api/profile/proposals/${id}/accept`);
export const rejectDate = (id: string) => send<UserProfile>("POST", `/api/profile/proposals/${id}/reject`);
export const composeBrief = () => send<{ item: InboxItem | null }>("POST", "/api/brief/compose");
export const sendInboxFeedback = (id: string, verdict: "useful" | "not_useful" | "too_many") =>
  send<{ ok: boolean; tuning: BriefTuning }>("POST", `/api/inbox/${id}/feedback`, { verdict });

/** The user's own score (1 to 5) and note for a skill of the hub. Kept on this computer; nothing is uploaded. */
export const setHubRating = (url: string, score: number | null, note = "") =>
  send<{ url: string } & HubRating>("PUT", "/api/hub/rating", { url, score, note });

/** G8: the proxy settings Biomni sees, credentials hidden. Read-only. */
export type NetworkReport = { in_use: boolean; proxies: { name: string; value: string | null }[] };
export const getNetwork = () => get<NetworkReport>("/api/network");

/** Remote access (Settings → Connections → Remote access). The token is shown once, when it is created or rotated. */
export type RemoteView = {
  enabled: boolean;
  listening_on: string;
  needs_restart: boolean;
  token_masked: string | null;
  addresses: string[];
  port: number;
  web_port: number;
  token?: string | null;
};
export const getRemote = () => get<RemoteView>("/api/remote");
export const setRemote = (enabled: boolean) => send<RemoteView>("POST", "/api/remote", { enabled });
export const rotateRemoteToken = () => send<RemoteView>("POST", "/api/remote/token");

/** 合集: named groups of papers in the library. Deleting one keeps its papers in the library. */
// Library templates the user saved (the built-in ones are in lib/templates.ts).
export type LibraryTemplate = { id: string; title: string; group: string; prompt: string; yields: string; created: number; updated: number };
export type LibraryTemplateInput = { title: string; group: string; prompt: string; yields: string };
export const listLibraryTemplates = () => get<{ templates: LibraryTemplate[] }>("/api/library/templates");
export const createLibraryTemplate = (body: LibraryTemplateInput) => send<LibraryTemplate>("POST", "/api/library/templates", body);
export const updateLibraryTemplate = (id: string, body: LibraryTemplateInput) => send<LibraryTemplate>("PUT", `/api/library/templates/${id}`, body);
export const deleteLibraryTemplate = (id: string) => send<{ ok: boolean }>("DELETE", `/api/library/templates/${id}`);

/** The conditions of a smart collection: it holds the papers that match them now, and new papers join it by themselves. */
export type CollectionRule = { tags?: string[]; status?: PaperStatus | ""; year_from?: string; year_to?: string; journal?: string; words?: string; doc_type?: DocType | ""; min_rating?: number; has_pdf?: boolean };
export type Collection = { id: string; name: string; paper_ids: string[]; count: number; created: number; rule: CollectionRule | null; smart: boolean };
export const listCollections = () => get<{ collections: Collection[] }>("/api/collections");
export const createCollection = (name: string, rule?: CollectionRule) => send<Collection>("POST", "/api/collections", rule ? { name, rule } : { name });
export const updateCollection = (id: string, body: { name?: string; paper_ids?: string[]; rule?: CollectionRule }) =>
  send<Collection>("PATCH", `/api/collections/${id}`, body);
export const deleteCollection = (id: string) => send<{ ok: boolean }>("DELETE", `/api/collections/${id}`);
export const collectionPapers = (id: string) => get<{ collection: Collection; papers: SavedPaper[] }>(`/api/collections/${id}/papers`);

/** 回收站: papers moved out of the library (deleting a paper moves it here). Restore brings it back; emptying is permanent. */
export const listTrashedPapers = () => get<{ papers: SavedPaper[] }>("/api/papers/trash");
export const restorePaper = (id: string) => send<{ ok: boolean }>("POST", `/api/papers/${id}/restore`);
export const purgePaper = (id: string) => send<{ ok: boolean }>("DELETE", `/api/papers/${id}/forever`);

/** The library's trash: everything deleted from the library, of any kind (paper ids are "paper:<id>"). */
export type TrashKind = "paper" | "folder" | "file" | "site" | "template" | "collection";
export type TrashItem = { id: string; kind: TrashKind; title: string; subtitle: string; deleted: number };
export const listLibraryTrash = () => get<{ items: TrashItem[] }>("/api/library/trash");
export const restoreFromTrash = (id: string) => send<{ kind: string; title: string }>("POST", `/api/library/trash/${encodeURIComponent(id)}/restore`);
export const purgeFromTrash = (id: string) => send<{ ok: boolean }>("DELETE", `/api/library/trash/${encodeURIComponent(id)}`);
export const emptyLibraryTrash = () => send<{ deleted: number }>("DELETE", "/api/library/trash");

/** Literature access: the contact email and whether the NCBI key is saved (the key is never returned). */
export type LiteratureAccess = { contact_email: string; ncbi_key_saved: boolean };
export const getLiteratureAccess = () => get<LiteratureAccess>("/api/literature-access");
export const saveLiteratureAccess = (b: { contact_email?: string; ncbi_api_key?: string }) =>
  send<LiteratureAccess>("PUT", "/api/literature-access", b);

/** The classification service (TypeSafe Jev): settings, whether a key is saved (never the key), counters and the latest decisions (numbers only). */
export type ClassificationState = {
  enabled: boolean;
  provider: "typesafe" | "custom";
  base_url: string;
  model: string;
  route_tasks: boolean;
  select_capabilities: boolean;
  key_saved: boolean;
  key_from_env: boolean;
  active: boolean;
  stats: { calls: number; ok: number; fallbacks: number; last_error: string; paused_seconds: number };
  recent: import("@/lib/classification").ClassificationRow[];
};
export const getClassification = () => get<ClassificationState>("/api/classification");
export const putClassification = (b: Partial<Pick<ClassificationState, "enabled" | "provider" | "base_url" | "model" | "route_tasks" | "select_capabilities">> & { api_key?: string }) =>
  send<ClassificationState>("PUT", "/api/classification", b);
export const testClassification = () => send<{ ok: boolean; ms: number; lane?: string; source?: string; expected?: string; error?: string }>("POST", "/api/classification/test", {});

/** Package installs into the Biomni environment, run in the background; the page polls the job until it ends. */
export type InstallJob = { id: string | null; running: boolean; returncode: number | null; log: string[]; packages: string[] };
export const installPackages = (packages: string[]) => send<InstallJob>("POST", "/api/packages/install", { packages });
export const getInstallStatus = () => get<InstallJob>("/api/packages/install");

/** Compute hosts: SSH machines the user adds. Adding records them; testing connects and runs one echo. */
export type ComputeHost = { id: string; name: string; host: string; user: string; port: number };
export type NotebookKernel = { pid: number; language: "python" | "r"; session: string; title: string; project_id: string; memory: number; cpu_percent: number; cores: number; started: number; cwd: string };
export type ComputeNotebooks = {
  machine: { name: string; system: string; cpus: number; cpu_percent: number; memory_used: number; memory_total: number; commit_used: number | null; commit_limit: number | null };
  kernels: NotebookKernel[];
  project_sessions: number;
  r_installed: boolean;
};
/** The computer's load and the running notebook kernels (the Compute page). */
export const getComputeNotebooks = (projectId = "") => get<ComputeNotebooks>(`/api/compute/notebooks?project_id=${encodeURIComponent(projectId)}`);
export const stopKernel = (pid: number) => send<{ ok: boolean }>("POST", `/api/compute/notebooks/${pid}/stop`);
export const listComputeHosts = () => get<{ items: ComputeHost[] }>("/api/compute/hosts");
export const addComputeHost = (b: { name: string; host: string; user: string; port: number }) => send<ComputeHost>("POST", "/api/compute/hosts", b);
export const removeComputeHost = (id: string) => send<{ ok: boolean }>("DELETE", `/api/compute/hosts/${id}`);
export const testComputeHost = (id: string) => send<{ ok: boolean; output: string }>("POST", `/api/compute/hosts/${id}/test`);

/** The Python programs on this computer. `current` is the one the notebook's Python steps run on; `default` is the Biomni environment's. */
export type Interpreter = { path: string; version: string | null; current: boolean; default: boolean };
export const listInterpreters = () => get<{ items: Interpreter[] }>("/api/runtime/interpreters");
/** Chooses the notebook's Python (one of the listed programs that runs); null goes back to the default. */
export const setNotebookPython = (path: string | null) => send<{ items: Interpreter[] }>("PUT", "/api/runtime/interpreter", { path });

/** Tokens of the recorded model calls in the last days; tokens_known is false when no provider reported a count. */
export type TokenUsage = {
  tasks: number;
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  cached_share: number | null;
  tokens_known: boolean;
};
export const getTokenUsage = (days = 30) => get<TokenUsage>(`/api/usage/tokens?days=${days}`);

/** An app on this computer, and whether the project is allowed to start it. */
export type LocalApp = { id: string; name: string; path: string; kind: string; args: string; source: "auto" | "manual"; uses: number; last_used: number; mounted: boolean; actions: string[] };
export const listLocalApps = (projectId = "quick", scan = false) =>
  get<{ apps: LocalApp[]; scan: { found: number; added: number; removed: number } | null; supported: boolean }>(`/api/local-apps?project_id=${encodeURIComponent(projectId)}${scan ? "&scan=true" : ""}`);
export const addLocalApp = (name: string, path: string) => send<LocalApp>("POST", "/api/local-apps", { name, path });
export const deleteLocalApp = (id: string) => send<{ ok: boolean }>("DELETE", `/api/local-apps/${encodeURIComponent(id)}`);
export const mountLocalApp = (id: string, projectId: string, on: boolean) => send<{ ok: boolean; apps: LocalApp[] }>("PUT", `/api/local-apps/${encodeURIComponent(id)}/mount`, { project_id: projectId, on });
export const localAppCommand = (text: string, projectId: string) => send<{ ok: boolean; message: string; app?: string; action?: string; apps: LocalApp[] }>("POST", "/api/local-apps/command", { text, project_id: projectId });

/** The engines that can run a task: the built-in Self-Bioscience Agent and the external frameworks. */
export type AgentFramework = {
  id: string;
  name: string;
  vendor: string;
  builtin: boolean;
  description: string;
  installed: boolean;
  version: string;
  path: string;
  home: string;
  install: string;
  verified: boolean;
  adapter: string;
  selected: boolean;
  stats?: { runs: number; failed: number; avg_seconds: number | null; rated_avg: number | null; rated_n: number; last_used: number } | null;
};
export const getAgentFrameworks = (refresh = false) => get<{ frameworks: AgentFramework[]; tier: string }>(`/api/agent-frameworks${refresh ? "?refresh=true" : ""}`);
export const chooseAgentFramework = (id: string) => send<{ selected: string; frameworks: AgentFramework[] }>("PUT", "/api/agent-frameworks/selected", { id });

/** A site in the directory of important websites, with how much it is used. */
export type Site = {
  id: string;
  url: string;
  host: string;
  title: string;
  note: string;
  tags: string[];
  kind: string;
  source_task: string;
  source_prompt: string;
  added_by: "user" | "agent";
  created: number;
  updated: number;
  use: { agent: number; user: number; tasks: number; last_used: number; level: number; reads: number; failed: number; success_rate: number | null };
};
export type SiteSuggestion = { host: string; uses: number; failed: number; success_rate: number; last_used: number };
export type SiteDraft = { url: string; title: string; note: string; tags: string; kind: string; source_task?: string; source_prompt?: string };
export const getSites = (q = "", kind = "") => get<{ sites: Site[]; suggestions: SiteSuggestion[]; kinds: string[] }>(`/api/sites?q=${encodeURIComponent(q)}&kind=${encodeURIComponent(kind)}`);
export const addSite = (body: SiteDraft) => send<Site & { existing: boolean }>("POST", "/api/sites", body);
export const updateSite = (id: string, body: Partial<SiteDraft>) => send<Site>("PUT", `/api/sites/${encodeURIComponent(id)}`, body);
export const deleteSite = (id: string) => send<{ ok: boolean }>("DELETE", `/api/sites/${encodeURIComponent(id)}`);
export const openSite = (id: string) => send<{ url: string }>("POST", `/api/sites/${encodeURIComponent(id)}/open`);

/** One thing the agent used (a tool, skill, function, connector, route to a site, ...) and how well it has worked on this computer. */
export type CapabilityRow = {
  kind: string;
  name: string;
  technique: string;
  calls: number;
  failed: number;
  success_rate: number | null;
  avg_seconds: number | null;
  tasks: number;
  done_tasks: number;
  rated_n: number;
  rated_avg: number | null;
  last_used: number;
  score: number;
  enough: boolean;
};
export type CapabilityStats = { days: number; kinds: string[]; rows: CapabilityRow[]; min_calls: number; advice: string };
/** How much each paper, library file and Notion page has been used: read by the agent, opened by the user. Keyed by the knowledge base's item id. */
export type FileUsage = { files: Record<string, { agent: number; user: number; tasks: number; last_used: number; level: number }>; levels: string[] };
export const getFileUsage = () => get<FileUsage>("/api/usage/files");
export const getCapabilityStats = (days = 90, kind = "") => get<CapabilityStats>(`/api/capabilities?days=${days}${kind ? `&kind=${encodeURIComponent(kind)}` : ""}`);

// ---- records and catalogues shown on the Permissions, Usage and Agent pages (read-only) ----
export type ReviewFinding = { kind: string; line: number; detail: string };
export type ReviewEntry = { ts: number; verdict: string; findings: ReviewFinding[]; code: string };
export const getCodeReviewLog = (limit = 100) => get<{ entries: ReviewEntry[]; total: number }>(`/api/code-review/log?limit=${limit}`);

export type EvalMetric = { metric: string; before: number; after: number; delta: number; verdict: "better" | "worse" | "same" };
export type EvalRun = { name: string; saved_at: number; summary: Record<string, number | null>; questions: number };
export type EvalComparison = {
  metrics: EvalMetric[];
  questions: { id: string; category: string; notes: string[] }[];
  missing_in_after: string[];
  regressions: string[];
};
export const listEvalRuns = () => get<{ runs: EvalRun[] }>("/api/eval/runs");
export const compareEvalRuns = (before: string, after: string) =>
  get<EvalComparison>(`/api/eval/compare?before=${encodeURIComponent(before)}&after=${encodeURIComponent(after)}`);

export type ToolRow = { name: string; module: string; description: string; status: string; required: number; optional: number };
export type ToolCatalog = { total: number; matched: number; statuses: Record<string, number>; tools: ToolRow[] };
export type ToolSchema = {
  name: string;
  module: string;
  status: string;
  description: string;
  arguments: { properties: Record<string, { type?: string | string[]; default?: unknown; anyOf?: { type?: string | string[] }[] }>; required: string[] };
};
export const getToolCatalog = (q: string, status: string, offset = 0, limit = 40) =>
  get<ToolCatalog>(`/api/tools/catalog?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}&offset=${offset}&limit=${limit}`);
export const getToolSchema = (name: string) => get<ToolSchema>(`/api/tools/schema?name=${encodeURIComponent(name)}`);


/** What a project works with: base resources are on every project (a project can take one off), optional ones only where they are mounted. */
export type MountKind = "skill" | "mcp" | "connector" | "app" | "dataset" | "tool";
export type MountStats = { calls: number; failed: number; success_rate: number; avg_seconds: number; tasks: number; score: number; last_used: number; rated_avg: number | null; enough: boolean } | null;
export type MountRow = { id: string; base: boolean; mounted: boolean; enabled?: boolean; category?: string; stats?: MountStats };
export type Mounts = {
  project_id: string;
  skills: (MountRow & { title: string; description: string; source: string })[];
  mcp: (MountRow & { name: string; note: string })[];
  connectors: (MountRow & { title: string; tools: number; mcp_twin?: string })[];
  apps: (MountRow & { name: string; kind: string; uses: number })[];
  datasets: (MountRow & { title: string; description: string; missing?: boolean })[];
  tools: (MountRow & { title: string; description: string; protected: boolean; tools: string[] })[];
  /** a resource that is not mounted can still be used when the agent asks for it by name (it is then mounted for that task) */
  auto_mount: boolean;
};
/** The picture of the floating ball, kept by the backend for the ball on the desktop (components/assistant/proactive-agent.tsx). */
/** Whether the floating ball is on the desktop of the computer the backend runs on. */
/** Where the floating ball shows: the whole desktop, only the page, or nowhere (one choice; "off" also stops the background jobs). */
export type BallMode = "desktop" | "page" | "off";
export const getCompanion = () => get<{ running: boolean; mode: BallMode }>("/api/companion");
/** The chat window of the desktop ball says that a voice conversation is on (or over); the ball then puts the window away instead of closing it (biomni_ui/companion.py). */
export const putCompanionVoice = (on: boolean) => send<{ voice: boolean }>("PUT", "/api/companion/voice", { on });
/** The chat window's button "keep talking in the background": the desktop ball puts the window away without closing it. */
export const hideCompanionWindow = () => send<{ hide_seq: number }>("POST", "/api/companion/hide");
export const putBallMode = (mode: BallMode) => send<{ running: boolean; mode: BallMode }>("PUT", "/api/ball", { mode });
export const putOrbImage = (png: string) => send<{ ok: boolean }>("PUT", "/api/orb-image", { png });
export const getMounts = (projectId: string) => get<Mounts>(`/api/mounts?project_id=${encodeURIComponent(projectId)}`);
/** Sort a kind by use: what was used becomes base, the rest an extension the agent reaches on demand. */
export const organiseMounts = (kind: MountKind, projectId: string) => send<Mounts>("POST", "/api/mounts/organise", { kind, project_id: projectId });
export const putMount = (body: { kind: MountKind; ref: string; project_id: string; mounted?: boolean; base?: boolean }) => send<Mounts>("PUT", "/api/mounts", body);
/** One resource in full: what it is, what is in it, its long text, and the sentence that starts a task with it. */
export type MountDetail = {
  kind: MountKind;
  id: string;
  title: string;
  description: string;
  category: string;
  source: string;
  fields: { label: string; value: string }[];
  items: { name: string; text: string }[];
  items_note: string;
  body: string;
  editable: boolean;
  base: boolean;
  mounted: boolean;
  stats: MountStats;
};
export const getMountDetail = (kind: MountKind, ref: string, projectId: string) =>
  get<MountDetail>(`/api/mounts/detail?kind=${kind}&ref=${encodeURIComponent(ref)}&project_id=${encodeURIComponent(projectId)}`);

/** Goal mode and loop mode of a conversation (see lib/run-style.ts). */
export type GoalState = { goal: string; max_rounds: number; round: number; status: "active" | "met" | "stopped" | "exhausted" | "failed"; note: string; updated: number };
export type LoopState = { prompt: string; minutes: number; max_runs: number; runs: number; next_run: number; status: "active" | "done" | "stopped"; last: string; updated: number };
export type RunStyleState = { goal: GoalState | null; loop: LoopState | null };
export const setRunStyle = (body: { conversation_id: string; kind: "goal" | "loop"; text: string; max_rounds?: number; minutes?: number; max_runs?: number }) =>
  send<RunStyleState>("POST", "/api/run-style", body);
export const getRunStyle = (conversationId: string) => get<RunStyleState>(`/api/run-style?conversation_id=${encodeURIComponent(conversationId)}`);
export const stopRunStyle = (conversationId: string, kind: "goal" | "loop") => send<RunStyleState>("DELETE", `/api/run-style?conversation_id=${encodeURIComponent(conversationId)}&kind=${kind}`);

/** A command the agent runs in the background of a conversation (see biomni_ui/agent/jobs.py). */
export type BackgroundJob = { id: string; conversation: string; title: string; status: "running" | "done" | "failed" | "stopped" | "lost"; started: number; ended: number; exit: number | null; log: string; tail: string };
export const listBackgroundJobs = (conversationId: string) => get<{ jobs: BackgroundJob[] }>(`/api/background-jobs?conversation_id=${encodeURIComponent(conversationId)}`);
export const stopBackgroundJob = (id: string) => send<{ ok: boolean }>("POST", `/api/background-jobs/${id}/stop`);

/** Full-text addresses pasted by the person: each is downloaded and attached to its paper (or the paper is added). */
export type PdfLinkResult = { url: string; status: "attached" | "created" | "has_pdf" | "unmatched" | "error"; paper: SavedPaper | null; error: string };
export const importPdfLinks = (text: string) => send<{ results: PdfLinkResult[] }>("POST", "/api/papers/pdfs/links", { text, create: true });

/** Lift a category to the top level of the library (beside the papers) or put it back under Other materials. */
export const setLibraryCategoryTop = (id: string, top: boolean) => send<{ categories: LibraryCategory[] }>("PUT", `/api/library/categories/${id}/top`, { top });

/** Can a Nextflow pipeline run here (biomni_ui/tools/pipelines_env.py). */
export type PipelineEnv = {
  platform: string;
  wsl: { installed: boolean; distros: string[]; default: string; usable: boolean; problem: string; tools: Record<string, boolean | string> };
  windows_java: string;
  runnable: boolean;
  next: string;
  profile: string;
  profiles: { id: string; label: string; needs: string; docker: boolean; available: boolean }[];
  c_drive_free_gb: number | null;
  actions: PipelineAction[];
  setup_jobs: Record<string, { state: string; log: string[] }>;
  default_folder: string;
};
/** One install step of the Pipelines page: the commands are shown in full and run only after the person confirms (biomni_ui/tools/pipelines_setup.py). */
export type PipelineAction = { id: string; title: string; what: string; commands: string[]; download_mb: number; needs_second_confirm: boolean; changes_wsl: boolean; available: boolean };
export const runPipelineSetup = (id: string, body: { confirm: boolean; second_confirm: boolean; folder: string }) => send<{ id: string; state: string; log: string[] }>("POST", `/api/pipelines/setup/${id}`, body);
export const getPipelineSetup = () => get<Record<string, { state: string; log: string[] }>>("/api/pipelines/setup");
export const getPipelineEnv = () => get<PipelineEnv>("/api/pipelines/env");
export const setPipelineProfile = (profile: string) => send<{ profile: string }>("PUT", "/api/pipelines/profile", { profile });

/** Optional packages and programs of the open-source Biomni that this Windows version does not ship (biomni_ui/store/optional_packages.py). */
export type OptionalPython = { id: string; pip: string; title: string; why: string; note: string; installed: boolean; version: string };
export type OptionalUnavailable = { id: string; title: string; why: string; reason: string; way: string };
export type OptionalCli = { id: string; exe: string; title: string; why: string; page: string; windows: string; found: string; auto_url?: string };
export type OptionalPack = {
  id: string;
  title: string;
  why: string;
  download_mb: number;
  auto_background?: boolean;
  packages: string[];
  installed_packages: string[];
  missing_packages: string[];
  installed: boolean;
  partial: boolean;
};
export type OptionalBootstrap = {
  enabled: boolean;
  phase: "idle" | "checking" | "installing" | "ready" | "paused" | "error";
  current_pack: string;
  completed_packs: string[];
  pending_packs: string[];
  mirror: string;
  message: string;
  error: string;
};
export type OptionalMirror = { id: string; label: string; url: string };
export type OptionalListing = {
  packs?: OptionalPack[];
  mirrors?: OptionalMirror[];
  packages_dir?: string;
  python: OptionalPython[];
  unavailable: OptionalUnavailable[];
  cli: OptionalCli[];
  folders: string[];
  jobs: Record<string, { state: string; log: string[] }>;
  bin_folder: string;
  bootstrap?: OptionalBootstrap;
};
export const getOptional = () => get<OptionalListing>("/api/optional");
export const previewOptional = (ids: string[], mirror = "official") => send<{ ok: boolean; would_install: string[]; output: string }>("POST", "/api/optional/preview", { ids, confirm: false, mirror });
export const installOptional = (ids: string[], mirror = "official") => send<{ state: string; log: string[] }>("POST", "/api/optional/install", { ids, confirm: true, mirror });
export const installOptionalPack = (pack_id: string, mirror = "official") => send<{ state: string; log: string[] }>("POST", "/api/optional/packs/install", { pack_id, confirm: true, mirror });
export type QuickInstallJob = { job_id: string; package: string; mirror: string; status: "running" | "done" | "failed"; returncode: number | null; log_tail: string[]; error: string; target?: string };
export const quickInstallPackage = (pkg: string, mirror = "official") => send<QuickInstallJob>("POST", "/api/packages/quick-install", { package: pkg, mirror });
export const getQuickInstallStatus = (jobId: string) => get<QuickInstallJob>(`/api/packages/quick-install/${encodeURIComponent(jobId)}`);
export const setOptionalBootstrap = (enabled: boolean) => send<OptionalBootstrap>("PUT", "/api/optional/bootstrap", { enabled });
export const installOptionalCli = (tool_id: string) => send<{ state: string; log: string[] }>("POST", "/api/optional/cli/install", { tool_id, confirm: true });
export const mountOptionalFolder = (path: string, add: boolean) => send<{ folders: string[] }>("POST", "/api/optional/folders", { path, add });

/** A component the app downloads or deploys on request (biomni_ui/store/components.py). */
export type AppComponent = { id: string; title: string; kind: string; purpose: string; path: string; installed: boolean; size_bytes: number; download_mb: number; can_install: boolean; can_remove: boolean; can_move: boolean; needs: string; install_url: string; remove_url: string; remove_method: string };
export const listComponents = () => get<{ components: AppComponent[] }>("/api/components");
export const runComponentAction = (method: string, url: string) => send<unknown>(method as "POST", url);
export const exportComponent = (id: string, folder: string) => send<{ path: string; size_bytes: number }>("POST", `/api/components/${id}/export`, { folder });
export const importComponent = (id: string, path: string) => send<{ imported: number; path: string }>("POST", `/api/components/${id}/import`, { path });

export type DataLakePack = { id: string; label: string; est_mb: number; files: string[]; installed_count: number; total_count: number; ready: boolean };
export type DataLakeJob = { running: boolean; pack: string; target_dir: string; current_file: string; done_files: number; total_files: number; skipped_files: number; downloaded_bytes: number; error: string; finished_at: string };
export type DataLakeStatus = { dir: string; custom_dir: string; exists: boolean; file_count: number; size_bytes: number; s3_base: string; packs: DataLakePack[]; job: DataLakeJob };
export const getDataLakeStatus = () => get<DataLakeStatus>("/api/data-lake/status");
export const setDataLakeDir = (dir: string) => send<DataLakeStatus>("POST", "/api/data-lake/dir", { dir });
export const startDataLakeDownload = (pack: string, force = false, dir = "") => send<DataLakeStatus>("POST", "/api/data-lake/download", { pack, force, dir });

/** Project-level Research World Model (biomni_ui/store/world_model.py). */
export type WorldModelHypothesis = {
  id: string;
  statement: string;
  status: "untested" | "supported" | "weakened" | "refuted";
  confidence: "low" | "medium" | "high";
  supporting_evidence: string[];
  counter_evidence: string[];
  next_test: string;
  updated_at?: number;
};
export type WorldModelFinding = {
  id: string;
  claim: string;
  sources: string[];
  task_id: string;
  verified: boolean;
  created_at?: number;
};
export type WorldModelAsset = {
  id: string;
  path: string;
  kind: "figure" | "table" | "script" | "dataset" | "report" | "other";
  summary: string;
  task_id: string;
  created_at?: number;
};
export type WorldModelQuestion = {
  id: string;
  question: string;
  priority: "low" | "medium" | "high";
  status: "open" | "resolved";
  created_at?: number;
};
export type WorldModelHistoryEntry = {
  version: number;
  saved_at: number;
  note: string;
};
export type ResearchWorldModel = {
  project_id: string;
  version: number;
  updated_at: number;
  objective: string;
  hypotheses: WorldModelHypothesis[];
  findings: WorldModelFinding[];
  assets: WorldModelAsset[];
  open_questions: WorldModelQuestion[];
  history: WorldModelHistoryEntry[];
};
export type WorldModelDelta = {
  objective?: string;
  hypotheses?: Partial<WorldModelHypothesis>[];
  findings?: Partial<WorldModelFinding>[];
  assets?: Partial<WorldModelAsset>[];
  open_questions?: Partial<WorldModelQuestion>[];
  note?: string;
  citations_found?: string[];
};
export const getWorldModel = (projectId: string) => get<ResearchWorldModel>(`/api/projects/${encodeURIComponent(projectId)}/world-model`);
export const saveWorldModel = (projectId: string, body: WorldModelDelta) =>
  send<ResearchWorldModel>("PUT", `/api/projects/${encodeURIComponent(projectId)}/world-model`, body);
export const applyWorldModel = (projectId: string, body: WorldModelDelta) =>
  send<ResearchWorldModel>("POST", `/api/projects/${encodeURIComponent(projectId)}/world-model/apply`, body);
export const extractWorldModel = (projectId: string, body: { conversation_id?: string; task_id?: string; text?: string; question?: string; files?: string[] } = {}) =>
  send<WorldModelDelta>("POST", `/api/projects/${encodeURIComponent(projectId)}/world-model/extract`, body);
export const rollbackWorldModel = (projectId: string, version?: number) =>
  send<ResearchWorldModel>("POST", `/api/projects/${encodeURIComponent(projectId)}/world-model/rollback`, version == null ? {} : { version });

/** Hermes-style closed-loop self-improving skills (biomni_ui/skills/evolution.py). */
export type SkillSuggestion = {
  should_suggest: boolean;
  reasons: string[];
  action: "create" | "revise";
  target_skill_id: string | null;
  target_skill_title: string | null;
  stats: { steps: number; recovered_errors: number; steers: number };
};
export type SkillEvolutionDraft = {
  action: "create" | "revise";
  target_skill_id: string | null;
  title: string;
  description: string;
  category: string;
  when_to_use: string;
  avoid: string;
  body: string;
  diff: string;
  reasons: string[];
};
export const getTaskSkillSuggestion = (taskId: string) =>
  get<SkillSuggestion>(`/api/tasks/${encodeURIComponent(taskId)}/skill-suggestion`);
export const draftTaskSkillEvolution = (taskId: string) =>
  send<SkillEvolutionDraft>("POST", `/api/tasks/${encodeURIComponent(taskId)}/skill-suggestion/draft`, {});

/** Deterministic Scientific Recipes (biomni_ui/agent/recipes.py). */
export type RecipeParam = { name: string; label: string; placeholder: string; default: string; required: boolean };
export type RecipePackStatus = { id: string; title: string; download_mb: number; installed: boolean; missing_packages: string[] };
export type ScientificRecipe = {
  id: string;
  title: string;
  description: string;
  category: string;
  required_packs: string[];
  params: RecipeParam[];
  ready: boolean;
  missing_packs: RecipePackStatus[];
};
export const listScientificRecipes = () => get<{ recipes: ScientificRecipe[] }>("/api/scientific-recipes");
export const prepareScientificRecipe = (recipeId: string, params: Record<string, string>) =>
  send<{ recipe_id: string; title: string; params: Record<string, string>; ready: boolean; missing_packs: RecipePackStatus[]; prompt: string }>(
    "POST",
    `/api/scientific-recipes/${encodeURIComponent(recipeId)}/prepare`,
    { params },
  );

/** Missing optional package auto-detection. */
export type MissingPackMatch = { module: string; pack_id: string; title: string; download_mb: number; packages: string[] };
export const detectMissingPack = (text: string) =>
  send<{ match: MissingPackMatch | null }>("POST", "/api/optional/detect-missing", { text });

/** Batch Structured Literature Dataset Extractor (biomni_ui/papers/extractor.py). */
export type ExtractorColumn = { key: string; label: string; hint: string };
export type ExtractorPreset = { id: string; title: string; description: string; columns: ExtractorColumn[] };
export type ExtractedCell = { value: string; quote: string; source_id: string };
export type ExtractedRow = { source_id: string; title: string; year: string; cells: Record<string, ExtractedCell> };
export const getExtractorPresets = () => get<{ presets: ExtractorPreset[] }>("/api/extractor/presets");
export const runLiteratureExtractor = (body: {
  paper_ids?: string[];
  documents?: { source_id?: string; title?: string; year?: string; text: string }[];
  columns: ExtractorColumn[];
  use_llm?: boolean;
}) => send<{ columns: ExtractorColumn[]; rows: ExtractedRow[]; count: number }>("POST", "/api/extractor/run", body);
export async function downloadExtractedDataset(format: "csv" | "xlsx", columns: ExtractorColumn[], rows: ExtractedRow[]): Promise<void> {
  const res = await http(`${apiBase()}/api/extractor/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ format, columns, rows }),
  });
  if (!res.ok) throw new Error(`Export failed (HTTP ${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = format === "csv" ? "extracted_literature_dataset.csv" : "extracted_literature_dataset.xlsx";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Institutional Literature Access (EZproxy / OpenURL). */
export type InstitutionalConfig = { institution_name: string; ezproxy_prefix: string; openurl_base: string };
export const getInstitutionalAccess = () => get<InstitutionalConfig>("/api/institutional-access");
export const saveInstitutionalAccess = (body: InstitutionalConfig) => send<InstitutionalConfig>("PUT", "/api/institutional-access", body);
export const resolveInstitutionalAccess = (params: { doi?: string; pmid?: string; url?: string }) => {
  const q = new URLSearchParams();
  if (params.doi) q.set("doi", params.doi);
  if (params.pmid) q.set("pmid", params.pmid);
  if (params.url) q.set("url", params.url);
  return get<{ configured: boolean; institution_name: string; target_url: string; ezproxy_url: string; openurl_link: string }>(
    `/api/institutional-access/resolve?${q.toString()}`,
  );
};

/** Reproducibility Bundle (.zip) & Shareable Project Pack (.mpbpack). */
export const reproducibilityBundleUrl = (projectId: string) => withToken(`${apiBase()}/api/projects/${encodeURIComponent(projectId)}/reproducibility-bundle`);
export const exportProjectPack = (projectId: string) => get<Record<string, unknown>>(`/api/projects/${encodeURIComponent(projectId)}/pack`);
export const importProjectPack = (projectId: string, pack: Record<string, unknown>) =>
  send<{ world_model_version: number; hypotheses_count: number; findings_count: number; imported_skills: string[]; skipped_skills: string[] }>(
    "POST",
    `/api/projects/${encodeURIComponent(projectId)}/pack/import`,
    { pack },
  );

/** Built-in Biomedical EvalBench Lite (biomni_ui/eval/evalbench_lite.py). */
export type EvalBenchItem = { id: string; category: string; title: string; prompt: string; is_hallucination_trap: boolean };
export type EvalBenchItemResult = {
  id: string;
  category: string;
  title: string;
  passed: boolean;
  accuracy_pass: boolean;
  hallucination_safe: boolean;
  latency_ms: number;
  excerpt: string;
  error?: string;
};
export type EvalBenchRun = {
  run_id: string;
  timestamp: string;
  model: string;
  total: number;
  passed: number;
  accuracy_pct: number;
  hallucination_safe_pct: number;
  avg_latency_ms: number;
  results: EvalBenchItemResult[];
};
export const getEvalBenchSuite = () => get<{ suite: EvalBenchItem[] }>("/api/evalbench/suite");
export const getEvalBenchRuns = () => get<{ runs: EvalBenchRun[] }>("/api/evalbench/runs");
export const runEvalBench = (itemIds?: string[]) =>
  send<EvalBenchRun>("POST", "/api/evalbench/run", { item_ids: itemIds ?? [] });

/** Official Stanford Biomni-Eval1 433-question suite (biomni_ui/eval/biomni_eval1.py). */
export type Eval1Category = {
  task_name: string;
  count: number;
  label_zh: string;
  label_en: string;
  baseline_pct: number | null;
  baseline_note: string;
  answer_type: string;
};
export type Eval1Catalog = {
  suite: string;
  source: string;
  downloaded: boolean;
  total: number;
  categories: Eval1Category[];
};
export type Eval1CategoryStat = {
  task_name: string;
  label_zh: string;
  baseline_pct: number | null;
  baseline_note: string;
  total: number;
  correct: number;
  accuracy_pct: number;
  avg_elapsed_s: number;
};
export type Eval1ActiveTask = {
  instance_id: number;
  task_name: string;
  conversation_id: string;
  task_id: string;
};
export type Eval1ItemResult = {
  instance_id: number;
  task_name: string;
  prompt_excerpt: string;
  gold: string;
  extracted: string;
  raw_excerpt: string;
  correct: boolean;
  elapsed_s: number;
  tool_calls: string[];
  step_count?: number;
  conversation_id?: string;
  task_id?: string;
  errors?: string[];
  error: string;
};
export type Eval1Run = {
  run_id: string;
  suite: string;
  preset: string;
  execution_mode: "direct" | "agent";
  model: string;
  status: "running" | "done" | "stopped" | "failed";
  total: number;
  completed: number;
  correct: number;
  accuracy_pct: number;
  avg_elapsed_s: number;
  started_at: string;
  finished_at: string;
  error: string;
  by_category: Eval1CategoryStat[];
  results: Eval1ItemResult[];
  active_tasks?: Eval1ActiveTask[];
};
export const getEval1Catalog = () => get<Eval1Catalog>("/api/evalbench/eval1/catalog");
export const listEval1Runs = () => get<{ runs: Eval1Run[] }>("/api/evalbench/eval1/runs");
export const getEval1Run = (runId: string) => get<Eval1Run>(`/api/evalbench/eval1/runs/${encodeURIComponent(runId)}`);
export const stopEval1Run = (runId: string) => send<{ ok: boolean; run_id: string }>("POST", `/api/evalbench/eval1/runs/${encodeURIComponent(runId)}/stop`);
export const startEval1Run = (opts: {
  preset: "quick10" | "stratified30" | "categories" | "custom" | "full";
  categories?: string[];
  max_per_category?: number;
  limit?: number;
  instance_ids?: number[];
  execution_mode?: "direct" | "agent";
  concurrency?: number;
  resume_run_id?: string;
}) => send<Eval1Run>("POST", "/api/evalbench/eval1/start", opts);

/** Runtime performance & accelerator telemetry (biomni_ui/core/perf_stats.py). */
export type PerfStats = {
  llm_calls: number;
  avg_ttft_ms: number | null;
  input_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  cache_hit_pct: number;
  warm_kernel_hits: number;
  cold_kernel_boots: number;
  warm_kernel_hit_pct: number;
  rg_searches: number;
  python_searches: number;
  mpb_parallel_calls: number;
  mpb_parallel_tasks: number;
  compactions?: number;
  deterministic_compactions?: number;
  compaction_tokens_saved?: number;
  startup_ms?: number | null;
  http_cache_hits?: number;
  http_cache_misses?: number;
  http_cache_hit_pct?: number;
  http_bytes_saved?: number;
  http_cache_entries?: number;
  tool_cache_hits?: number;
  tool_cache_misses?: number;
  tool_cache_hit_pct?: number;
  tool_bytes_saved?: number;
  tool_cache_entries?: number;
  tool_cache_by_source?: Record<string, number>;
  parallel_tool_batches?: number;
  fast_connectors_count?: number;
  external_harnesses_available?: string[];
  engines: {
    json: string;
    ripgrep: boolean;
    uv: boolean;
    code_mode_sdk: boolean;
    prompt_caching: boolean;
    http_pooling: boolean;
    auto_compaction?: boolean;
    lazy_startup?: boolean;
    http_ttl_cache?: boolean;
    exa_search?: boolean;
    fast_connectors?: boolean;
    kernel_guards?: boolean;
    admission_freeze?: boolean;
    jev_classifier?: boolean;
  };
};
export const getPerfStats = () => get<PerfStats>("/api/perf");

/** v0.2.1 Declarative zero-code-gen cached biomedical connectors & Execution Ports. */
export type FastConnectorInfo = {
  id: string;
  domain: string;
  description: string;
  use_when?: string;
  required?: string[];
  params?: Record<string, string>;
  scheduling?: string;
  ttl_seconds?: number;
};
export type FastConnectorsCatalog = {
  count: number;
  domains: Record<string, number>;
  connectors: FastConnectorInfo[];
  cache: { entries: number; bytes: number; db_path?: string };
};
export type FastConnectorCallResult = {
  ok: boolean;
  connector_id: string;
  elapsed_ms: number;
  result: Record<string, unknown>;
  cache: { entries: number; bytes: number };
};
export type ExecutionPortInfo = {
  id: string;
  label: string;
  available: boolean;
  binary?: string | null;
  description?: string;
};
export type ExecutionPortsStatus = {
  ports: ExecutionPortInfo[];
  jev_provider: {
    available: boolean;
    provider: string | null;
    model: string | null;
    supported_providers?: string[];
  };
};
export const getFastConnectors = () => get<FastConnectorsCatalog>("/api/fast-connectors");
export const callFastConnector = (connectorId: string, params: Record<string, unknown> = {}) =>
  send<FastConnectorCallResult>("POST", `/api/fast-connectors/${encodeURIComponent(connectorId)}/call`, { params });
export const routeConnectors = (query: string) =>
  send<{ connectors: string[]; skills: string[]; connector_docs: string }>("POST", "/api/fast-connectors/route", { query });
export const getExecutionPorts = () => get<ExecutionPortsStatus>("/api/execution-ports");
export const pruneHttpCache = () => send<{ ok: boolean; removed: number }>("POST", "/api/perf/cache/prune", {});

/** v0.2.0 OS-Level System Operator (highest-privilege proactive agent control & audit). */
export type OsOperatorAuditRow = { ts?: number; command?: string; decision?: string; reason?: string; tier?: string };
export type OsOperatorState = {
  tier: "manual" | "auto" | "full" | "system";
  enabled: boolean;
  paused: boolean;
  platform: string;
  capabilities: string[];
  recent_audit: OsOperatorAuditRow[];
};
export const getOsOperator = () => get<OsOperatorState>("/api/os-operator");
export const putOsOperator = (body: { enabled?: boolean; paused?: boolean }) =>
  send<OsOperatorState>("PUT", "/api/os-operator", body);

/** v0.2.0 Real Cloud Account Authentication & Tiered Entitlements (Supabase Auth + Postgres via biomni_ui/core/account.py). */
export type AccountUser = {
  user_id: string;
  email: string;
  email_verified?: boolean;
  name: string;
  role: string;
  institution: string;
  research_field: string;
  tier: "free" | "pro" | "team";
  os: string;
  registered_at: number;
  last_verified_at?: number;
  grace_until: number;
  provider?: string;
  cloud_synced?: boolean;
};
export type AccountStatus = {
  registered: boolean;
  provider?: string;
  cloud_auth?: boolean;
  email_verified?: boolean;
  user: AccountUser | null;
  tier: "free" | "pro" | "team";
  entitlements: Record<string, boolean | string>;
  offline_grace_days: number;
  offline_remaining_days?: number;
  webhook_configured: boolean;
  dev_skip: boolean;
};
export type AccountSignupResult =
  | (AccountStatus & { status?: "authenticated" })
  | { status: "verification_required"; registered: false; email: string; message: string };

export const getAccountStatus = () => get<AccountStatus>("/api/account");
export const signupAccount = (body: {
  email: string;
  password: string;
  name: string;
  role: string;
  institution: string;
  research_field: string;
  consent_privacy: boolean;
  redirect_to?: string;
}) => send<AccountSignupResult>("POST", "/api/account/signup", body);
export const signinAccount = (body: { email: string; password: string }) =>
  send<AccountStatus>("POST", "/api/account/signin", body);
export const resendVerificationEmail = (body: { email: string; redirect_to?: string }) =>
  send<{ ok: boolean; email: string }>("POST", "/api/account/resend", body);
export const completeAuthCallback = (body: { access_token: string; refresh_token?: string; expires_in?: number }) =>
  send<AccountStatus>("POST", "/api/account/callback", body);
export const verifyAuthOtp = (body: { email: string; token: string }) =>
  send<AccountStatus>("POST", "/api/account/verify-otp", body);
export const refreshAccountSession = () => send<AccountStatus>("POST", "/api/account/refresh", {});
export const signOutAccount = () => send<AccountStatus>("POST", "/api/account/signout", {});
export const accountRegistryCsvUrl = () => withToken(`${apiBase()}/api/account/registry.csv`);

/** v0.2.0 Smart Kilo Best-Free Auto-Selector. */
export type KiloCandidate = {
  id: string;
  model: string;
  label: string;
  tier: string;
  ctx: number;
  vision: boolean;
  note: string;
  ok?: boolean;
  latency_ms?: number | null;
  error?: string;
};
export type KiloBestReport = {
  recommended: KiloCandidate;
  candidates: KiloCandidate[];
  probed_at: number | null;
};
export type KiloAutoSetupResult = {
  ok: boolean;
  activated: ModelEntry | null;
  recommended: KiloCandidate;
  candidates: KiloCandidate[];
};
export const getKiloBest = (probe = false) => get<KiloBestReport>(`/api/models/kilo-best${probe ? "?probe=true" : ""}`);
export const autoSetupKilo = () => send<KiloAutoSetupResult>("POST", "/api/models/kilo-auto-setup", {});

/** v0.2.1 M4: Knowledge Base auto-discovery & hybrid bi-temporal memory. */
export type DiscoveredFolder = {
  path: string;
  name: string;
  scientific_files: number;
  extensions: Record<string, number>;
  sample_files: string[];
  suggested_category: string;
  confidence: number;
};
export const kbAutodiscover = (maxResults = 15) =>
  get<{ folders: DiscoveredFolder[]; count: number }>(`/api/kb/autodiscover?max_results=${maxResults}`);
export const kbHybridSearch = (query: string, includeSuperseded = false, limit = 12) =>
  send<{ query: string; results: Array<{ source: string; id: string; title: string; text: string; score: number; is_active: boolean }>; count: number }>(
    "POST",
    "/api/kb/hybrid-search",
    { query, include_superseded: includeSuperseded, limit },
  );

/** v0.2.1 M7: 2026 Bio-Model Hub. */
export type BioHubModel = {
  id: string;
  name: string;
  modality: string;
  provider: string;
  description: string;
  env_endpoint: string;
  env_key: string;
  docs_url: string;
  capabilities: string[];
  endpoint_configured: boolean;
  key_configured: boolean;
  status: string;
  note: string;
};
export const getBioHubModels = () => get<{ models: BioHubModel[]; total: number; ready: number }>("/api/bio-hub");
export const probeBioHubModel = (id: string) =>
  send<{ ok: boolean; model_id: string; status: string; latency_ms?: number; http_status?: number; error?: string }>(
    "POST",
    `/api/bio-hub/${encodeURIComponent(id)}/probe`,
    {},
  );
