/** v0.2.1 M7: 2026 Bio-Model Hub API client (standalone in Phase A to avoid circular imports with api.ts). */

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

export type BioHubModel = {
  id: string;
  name: string;
  modality: string;
  provider: string;
  description: string;
  env_endpoint: string;
  env_key: string;
  default_endpoint?: string;
  docs_url: string;
  capabilities: string[];
  endpoint?: string;
  endpoint_source?: string;
  endpoint_configured: boolean;
  key_configured: boolean;
  has_key?: boolean;
  key_preview?: string;
  key_source?: string;
  status: string;
  note: string;
};

export type BioHubProbeResult = {
  ok: boolean;
  model_id: string;
  status: string;
  latency_ms?: number;
  http_status?: number;
  error?: string;
};

export type BioHubConfigPayload = {
  endpoint?: string;
  api_key?: string;
  clear_key?: boolean;
};

export type BioHubAlphaFoldSummary = {
  entry_id?: string | null;
  gene?: string | null;
  organism?: string | null;
  description?: string | null;
  cif_url?: string | null;
  pdb_url?: string | null;
  pae_image_url?: string | null;
  plddt?: number | null;
  version?: number | string | null;
};

export type BioHubInferResult = {
  ok: boolean;
  model_id: string;
  status: string;
  http_status?: number;
  latency_ms?: number;
  guidance?: string;
  docs_url?: string;
  error?: string;
  retry_after?: string;
  data?: unknown;
  summary?: BioHubAlphaFoldSummary;
};

export const getBioHubModels = () =>
  httpJson<{ models: BioHubModel[]; total: number; ready: number }>("GET", "/api/bio-hub");

export const probeBioHubModel = (id: string) =>
  httpJson<BioHubProbeResult>("POST", `/api/bio-hub/${encodeURIComponent(id)}/probe`, {});

export const configureBioHubModel = (id: string, body: BioHubConfigPayload) =>
  httpJson<{ ok: boolean; model: BioHubModel }>("PUT", `/api/bio-hub/${encodeURIComponent(id)}/config`, body);

export const predictBioHubModel = (id: string, payload: Record<string, unknown>) =>
  httpJson<BioHubInferResult>("POST", `/api/bio-hub/${encodeURIComponent(id)}/predict`, payload);

export const exportBioHubMvsj = (body: {
  pdb_id?: string;
  structure_url?: string;
  highlight_residues?: Array<{ chain?: string; seq_id: number; color?: string; label?: string }>;
  label?: string;
}) => httpJson<Record<string, unknown>>("POST", "/api/export/mvsj", body);
