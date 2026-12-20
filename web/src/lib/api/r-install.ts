const ACCESS_TOKEN_KEY = "biomniAccessToken";

function apiBase(): string {
  if (typeof window !== "undefined") {
    const runtimeApi = (window as unknown as { __MPB_API__?: string }).__MPB_API__;
    if (runtimeApi) return runtimeApi;
  }
  const procEnv = (globalThis as unknown as { process?: { env?: Record<string, string | undefined> } }).process?.env;
  if (procEnv?.NEXT_PUBLIC_API) return procEnv.NEXT_PUBLIC_API;
  if (typeof window === "undefined") return "http://127.0.0.1:8765";
  const h = window.location.hostname;
  if (h === "" || h === "localhost" || h === "127.0.0.1" || h === "[::1]" || h === "::1") return "http://127.0.0.1:8765";
  return `http://${h}:8765`;
}

function authHeaders(): Record<string, string> {
  try {
    const t = typeof localStorage !== "undefined" ? localStorage.getItem(ACCESS_TOKEN_KEY) : null;
    return t ? { "X-Biomni-Token": t } : {};
  } catch {
    return {};
  }
}

async function parseJson<T>(r: Response): Promise<T> {
  if (r.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new Event("biomni:auth"));
  }
  if (!r.ok) {
    let detail = `HTTP ${r.status}`;
    try {
      const data = (await r.json()) as { detail?: string };
      if (data?.detail) detail = data.detail;
    } catch {}
    throw new Error(detail);
  }
  return r.json() as Promise<T>;
}

export type RInstallStatus = {
  id: string | null;
  running: boolean;
  returncode: number | null;
  ok: boolean | null;
  method: string;
  log: string[];
  fallback_url: string;
};

export async function startRInstall(): Promise<RInstallStatus> {
  const r = await fetch(`${apiBase()}/api/runtime/r/install`, {
    method: "POST",
    headers: authHeaders(),
  });
  return parseJson<RInstallStatus>(r);
}

export async function getRInstallStatus(): Promise<RInstallStatus> {
  const r = await fetch(`${apiBase()}/api/runtime/r/install`, {
    cache: "no-store",
    headers: authHeaders(),
  });
  return parseJson<RInstallStatus>(r);
}
