/**
 * M8 Open Export Stack, MolViewSpec (.mvsj) & MCP ui:// Sandbox helpers.
 * Phase A uses minimal local apiBase/withToken helpers (switched to ./client in Phase B).
 */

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

function accessToken(): string | null {
  try {
    return typeof localStorage !== "undefined" ? localStorage.getItem(ACCESS_TOKEN_KEY) : null;
  } catch {
    return null;
  }
}

function withToken(url: string): string {
  const t = accessToken();
  if (!t) return url;
  return `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(t)}`;
}

function authHeaders(): Record<string, string> {
  const t = accessToken();
  return t ? { "X-Biomni-Token": t } : {};
}

async function parseJsonResponse<T>(r: Response): Promise<T> {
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

async function getJson<T>(path: string): Promise<T> {
  const r = await fetch(`${apiBase()}${path}`, { headers: authHeaders() });
  return parseJsonResponse<T>(r);
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${apiBase()}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(body ?? {}),
  });
  return parseJsonResponse<T>(r);
}

export type MarimoCell = { kind: "markdown" | "code"; content: string };
export type MarimoExportPayload = { title?: string; cells: MarimoCell[] };
export type MarimoExportResult = { filename: string; content: string };

export type TypstSection = { heading: string; body: string };
export type TypstExportPayload = {
  title?: string;
  authors?: string;
  sections?: TypstSection[];
  markdown?: string;
  compile_pdf?: boolean;
};
export type TypstExportResult = {
  filename: string;
  content: string;
  ok?: boolean;
  engine?: string;
  pdf_base64?: string;
  pdf_filename?: string;
  error?: string;
};

export type MvsjNode = {
  kind: string;
  params?: Record<string, unknown>;
  children?: MvsjNode[];
};
export type MvsjScene = {
  metadata: { version: string; title?: string; generator?: string };
  root: MvsjNode;
};
export type MvsjExportPayload = {
  pdb_id?: string;
  structure_url?: string;
  highlight_residues?: number[];
  label?: string;
};

export type RocrateFileItem = { path: string; name?: string; mime?: string };
export type RocrateExportPayload = {
  name?: string;
  description?: string;
  files?: RocrateFileItem[];
};

export type McpUiPolicy = {
  uri: string;
  sandbox: string;
  csp: string;
  allow_top_navigation: boolean;
  allow_forms: boolean;
};

export const exportMarimo = (body: MarimoExportPayload) =>
  postJson<MarimoExportResult>("/api/export/marimo", body);

export const exportTypst = (body: TypstExportPayload) =>
  postJson<TypstExportResult>("/api/export/typst", body);

export const exportMvsj = (body: MvsjExportPayload) =>
  postJson<MvsjScene>("/api/export/mvsj", body);

export const exportRocrate = (body: RocrateExportPayload) =>
  postJson<Record<string, unknown>>("/api/export/rocrate", body);

export const getMcpUiPolicy = (uri: string) =>
  getJson<McpUiPolicy>(`/api/export/mcp-ui-policy?uri=${encodeURIComponent(uri)}`);

export const structureProxyUrl = (remoteUrl: string) =>
  withToken(`${apiBase()}/api/export/structure-proxy?url=${encodeURIComponent(remoteUrl)}`);

// ---- Pure M8 MolViewSpec & MCP ui:// Sandbox Helpers ----

export const ALLOWED_STRUCTURE_HOSTS = new Set(["files.rcsb.org", "alphafold.ebi.ac.uk"]);

export const MCP_APP_SANDBOX = "allow-scripts";
export const MCP_APP_CSP =
  "default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none';";

export function validateMcpUiUri(uri: string): string {
  const cleaned = String(uri || "").trim();
  if (!cleaned.startsWith("ui://") || cleaned.length <= 5) {
    throw new Error("MCP App resource URI must start with ui://");
  }
  return cleaned;
}

export function buildSandboxedMcpHtml(rawHtml: string): string {
  const cspMeta = `<meta http-equiv="Content-Security-Policy" content="${MCP_APP_CSP}">`;
  const sanitized = String(rawHtml || "")
    .replace(/<meta[^>]*http-equiv\s*=\s*["']?content-security-policy["']?[^>]*>/gi, "")
    .replace(/<base\b[^>]*>/gi, "");

  if (/<head\b[^>]*>/i.test(sanitized)) {
    return sanitized.replace(/<head\b[^>]*>/i, (m) => `${m}\n${cspMeta}`);
  }
  if (/<html\b[^>]*>/i.test(sanitized)) {
    return sanitized.replace(/<html\b[^>]*>/i, (m) => `${m}\n<head><meta charset="utf-8">${cspMeta}</head>`);
  }
  return `<!doctype html><html><head><meta charset="utf-8">${cspMeta}</head><body>${sanitized}</body></html>`;
}

export type MvsjHighlight = {
  residue: number;
  chain?: string;
  compId?: string;
  representation: string;
  color: string;
  label?: string;
};

export type ParsedMvsj = {
  version: string;
  title: string;
  generator?: string;
  structureUrl: string;
  format: "cif" | "pdb" | "sdf" | "mol2" | "xyz";
  representation: "cartoon" | "stick" | "sphere" | "surface";
  color: string;
  highlights: MvsjHighlight[];
  labels: Array<{ text: string; residue?: number; chain?: string }>;
};

function mapMvsjFormat(fmt: unknown): ParsedMvsj["format"] {
  const f = String(fmt || "mmcif").toLowerCase();
  if (f === "pdb") return "pdb";
  if (f === "sdf") return "sdf";
  if (f === "mol2") return "mol2";
  if (f === "xyz") return "xyz";
  return "cif";
}

function mapMvsjRep(rep: unknown): ParsedMvsj["representation"] {
  const r = String(rep || "cartoon").toLowerCase();
  if (r === "ball_and_stick" || r === "stick" || r === "licorice") return "stick";
  if (r === "spacefill" || r === "sphere") return "sphere";
  if (r === "surface" || r === "molecular_surface") return "surface";
  return "cartoon";
}

export function parseMvsjScene(raw: string | Record<string, unknown>): ParsedMvsj {
  const data = (typeof raw === "string" ? JSON.parse(raw) : raw) as Partial<MvsjScene>;
  if (!data || typeof data !== "object" || !data.root || typeof data.root !== "object") {
    throw new Error("Invalid MolViewSpec (.mvsj) scene: missing root node");
  }
  const version = String(data.metadata?.version ?? "1");
  const title = String(data.metadata?.title ?? "MolViewSpec Scene");
  const generator = data.metadata?.generator ? String(data.metadata.generator) : undefined;

  let structureUrl = "";
  let format: ParsedMvsj["format"] = "cif";
  let representation: ParsedMvsj["representation"] = "cartoon";
  let color = "#2a9d8f";
  let foundBaseRep = false;
  const highlights: MvsjHighlight[] = [];
  const labels: Array<{ text: string; residue?: number; chain?: string }> = [];

  function findFirstColor(node: MvsjNode, fallback: string): string {
    if (node.kind === "color" && typeof node.params?.color === "string") {
      return node.params.color;
    }
    for (const ch of node.children ?? []) {
      const c = findFirstColor(ch, "");
      if (c) return c;
    }
    return fallback;
  }

  function findFirstLabel(node: MvsjNode): string | undefined {
    if (node.kind === "label" && typeof node.params?.text === "string") {
      return node.params.text;
    }
    for (const ch of node.children ?? []) {
      const l = findFirstLabel(ch);
      if (l) return l;
    }
    return undefined;
  }

  function walk(node: MvsjNode, activeSelector?: Record<string, unknown>) {
    if (!node || typeof node !== "object") return;
    if (node.kind === "download" && typeof node.params?.url === "string" && !structureUrl) {
      structureUrl = node.params.url;
    } else if (node.kind === "parse" && node.params?.format) {
      format = mapMvsjFormat(node.params.format);
    } else if (node.kind === "component" && node.params?.selector && typeof node.params.selector === "object") {
      const sel = node.params.selector as Record<string, unknown>;
      const resRaw = sel.label_seq_id ?? sel.auth_seq_id;
      const resNum = typeof resRaw === "number" ? resRaw : Number(resRaw);
      const chain = typeof (sel.label_asym_id ?? sel.auth_asym_id) === "string"
        ? String(sel.label_asym_id ?? sel.auth_asym_id)
        : undefined;
      const compId = typeof sel.label_comp_id === "string" ? sel.label_comp_id : undefined;
      const repNode = (node.children ?? []).find((c) => c.kind === "representation");
      const repType = repNode?.params?.type ? String(repNode.params.type) : "ball_and_stick";
      const hColor = findFirstColor(node, "#e76f51");
      const hLabel = findFirstLabel(node);
      if (Number.isFinite(resNum)) {
        highlights.push({
          residue: resNum,
          chain,
          compId,
          representation: repType,
          color: hColor,
          label: hLabel,
        });
      }
      if (hLabel) {
        labels.push({ text: hLabel, residue: Number.isFinite(resNum) ? resNum : undefined, chain });
      }
      for (const ch of node.children ?? []) walk(ch, sel);
      return;
    } else if (node.kind === "representation" && !activeSelector && !foundBaseRep) {
      foundBaseRep = true;
      representation = mapMvsjRep(node.params?.type);
      color = findFirstColor(node, color);
    } else if (node.kind === "label" && typeof node.params?.text === "string" && !activeSelector) {
      labels.push({ text: node.params.text });
    }
    for (const ch of node.children ?? []) {
      walk(ch, activeSelector);
    }
  }

  walk(data.root);
  if (!structureUrl) {
    throw new Error("Invalid MolViewSpec (.mvsj) scene: no download URL found");
  }
  return {
    version,
    title,
    generator,
    structureUrl,
    format,
    representation,
    color,
    highlights,
    labels,
  };
}

export function resolveMvsjStructureUrl(rawUrl: string): string {
  const cleaned = String(rawUrl || "").trim();
  if (!cleaned) throw new Error("Empty structure URL");
  if (cleaned.startsWith("/api/")) {
    return withToken(`${apiBase()}${cleaned}`);
  }
  const base = apiBase().replace(/\/+$/, "");
  if (cleaned.startsWith(`${base}/api/`)) {
    return withToken(cleaned);
  }
  let parsed: URL;
  try {
    parsed = new URL(cleaned);
  } catch {
    throw new Error(`Invalid structure URL: ${cleaned}`);
  }
  if (parsed.protocol !== "https:") {
    throw new Error(`Disallowed structure URL protocol: ${parsed.protocol}`);
  }
  if (parsed.username || parsed.password) {
    throw new Error("Credentials in structure URL are not allowed");
  }
  if (parsed.port && parsed.port !== "443") {
    throw new Error(`Disallowed structure URL port: ${parsed.port}`);
  }
  if (!ALLOWED_STRUCTURE_HOSTS.has(parsed.hostname.toLowerCase())) {
    throw new Error(`Disallowed structure host: ${parsed.hostname}`);
  }
  return structureProxyUrl(cleaned);
}
