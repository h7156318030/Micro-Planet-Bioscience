/** v0.2.1 M4: Knowledge Base auto-discovery, hybrid search & bi-temporal memory timeline API. */

const ACCESS_TOKEN_KEY = "biomniAccessToken";

function apiBase(): string {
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

async function parseJson<T>(r: Response): Promise<T> {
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

function get<T>(path: string): Promise<T> {
  return fetch(`${apiBase()}${path}`, {
    cache: "no-store",
    headers: authHeaders(),
  }).then((r) => parseJson<T>(r));
}

function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  return fetch(`${apiBase()}${path}`, {
    method,
    headers: {
      ...authHeaders(),
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  }).then((r) => parseJson<T>(r));
}

export type DiscoveredFolder = {
  path: string;
  name: string;
  scientific_files: number;
  extensions: Record<string, number>;
  sample_files: string[];
  suggested_category: string;
  confidence: number;
};

export type HybridSearchHit = {
  source: "kb" | "memory" | string;
  id: string;
  title: string;
  snippet?: string;
  text: string;
  kind?: string;
  score: number;
  cosine?: number;
  is_active: boolean;
  superseded_by?: string | null;
};

export type HybridSearchResponse = {
  query: string;
  results: HybridSearchHit[];
  count: number;
};

export type MemoryTimelineItem = {
  id: string;
  text: string;
  category: string;
  status: string;
  source?: string;
  project_id?: string | null;
  valid_from?: string;
  created?: number;
  updated?: number;
  created_at?: string;
  updated_at?: string;
  is_active: boolean;
  superseded_by: string | null;
};

export type MemoryTimelineResponse = {
  items: MemoryTimelineItem[];
  active: number;
  superseded: number;
};

export const kbAutodiscover = (maxResults = 15) =>
  get<{ folders: DiscoveredFolder[]; count: number }>(`/api/kb/autodiscover?max_results=${maxResults}`);

export const kbHybridSearch = (query: string, includeSuperseded = false, limit = 12) =>
  send<HybridSearchResponse>("POST", "/api/kb/hybrid-search", {
    query,
    include_superseded: includeSuperseded,
    limit,
  });

export const kbMemoryTimeline = (projectId?: string) =>
  get<MemoryTimelineResponse>(
    projectId ? `/api/kb/memory-timeline?project_id=${encodeURIComponent(projectId)}` : "/api/kb/memory-timeline",
  );
