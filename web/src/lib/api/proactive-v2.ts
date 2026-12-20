/** v0.2.1 M5: Proactive Agent v2 API client (standalone in Phase A to avoid circular imports with api.ts). */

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

const ACCESS_TOKEN_KEY = "biomniAccessToken";
function accessToken(): string | null {
  try {
    return localStorage.getItem(ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function withToken(url: string): string {
  const t = accessToken();
  if (!t) return url;
  return `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(t)}`;
}

function authHeaders(): Record<string, string> {
  const t = accessToken();
  return t ? { "X-Biomni-Token": t } : {};
}

async function httpJson<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(`${apiBase()}${path}`, {
    method,
    cache: method === "GET" ? "no-store" : undefined,
    headers: {
      ...authHeaders(),
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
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

export type SessionBridgeConversation = {
  id: string;
  title: string;
  project_id?: string | null;
  updated_at?: number | null;
};

export type SessionBridgeNote = {
  id: string;
  category: string;
  text: string;
};

export type SessionBridgeSnapshot = {
  ts: number;
  project_id?: string | null;
  recent_conversations: SessionBridgeConversation[];
  active_memory_notes: SessionBridgeNote[];
  recent_artifacts: string[];
  outbound_policy: string;
};

export type SessionBridgeResponse = {
  snapshot: SessionBridgeSnapshot;
  prompt_block: string;
};

export type AssistantHandoffPayload = {
  target: "workspace" | "assistant" | "draft_propose";
  prompt: string;
  project_id?: string | null;
  requires_approval: boolean;
  created_at: number;
};

export type AssistantHandoffRequest = {
  prompt: string;
  target?: "workspace" | "assistant" | "draft_propose";
  project_id?: string | null;
  requires_approval?: boolean;
  confirmed?: boolean;
  title?: string;
};

export type AssistantHandoffResponse = {
  ok: boolean;
  handoff: AssistantHandoffPayload;
  draft?: { text: string; link: string | null; task: unknown };
  draft_error?: string;
};

export type WatcherSuggestionCard = {
  kind: string;
  title: string;
  summary: string;
  files: string[];
  action: string;
  requires_approval: boolean;
  created_at: number;
  folder_path?: string;
  folder_name?: string;
  fingerprint?: string;
  library_id?: string;
};

export type WatcherScanResponse = {
  watched_folders: number;
  suggestions: WatcherSuggestionCard[];
  count: number;
};

export const getSessionBridge = (projectId?: string) => {
  const qs = projectId && projectId !== "quick" ? `?project_id=${encodeURIComponent(projectId)}` : "";
  return httpJson<SessionBridgeResponse>("GET", `/api/assistant/session-bridge${qs}`);
};

export const sendAssistantHandoff = (body: AssistantHandoffRequest) =>
  httpJson<AssistantHandoffResponse>("POST", "/api/assistant/handoff", body);

export const scanWatchers = (folders?: Array<Record<string, unknown>>) =>
  httpJson<WatcherScanResponse>("POST", "/api/assistant/watchers/scan", folders ? { folders } : {});
