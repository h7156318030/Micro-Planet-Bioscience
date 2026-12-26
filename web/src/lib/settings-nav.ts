// Streamlined v0.2.0 Settings navigation: 12 clean, 100% functional sections grouped into AI, Workspace, and System.
// Non-functional stubs (SSH echo-only Compute hosts, TypeSafe Jev Classification, uninstalled Agent Frameworks, CLI-only Quality)
// have been removed so newcomers see only working, high-value settings. Legacy URL aliases resolve cleanly.

export type SettingsItem = { id: string; label: string; icon: string };
export type SettingsGroup = { label: string; items: SettingsItem[] };

export const SETTINGS_GROUPS: SettingsGroup[] = [
  {
    label: "AI",
    items: [
      { id: "models", label: "Models", icon: "◈" },
      { id: "proactive", label: "Proactive OS Agent", icon: "◉" },
      { id: "permissions", label: "Permissions", icon: "◧" },
      { id: "agent", label: "Agent", icon: "⚙" },
      { id: "voice", label: "Voice", icon: "♪" },
      { id: "memory", label: "Memory", icon: "✎" },
    ],
  },
  {
    label: "Workspace",
    items: [
      { id: "profile", label: "Profile", icon: "☺" },
      { id: "credentials", label: "Credentials", icon: "⚿" },
      { id: "messaging", label: "Messaging apps", icon: "✉" },
      { id: "network", label: "Network", icon: "⌁" },
    ],
  },
  {
    label: "System",
    items: [
      { id: "appearance", label: "Appearance", icon: "◐" },
      { id: "general", label: "System & Data", icon: "≡" },
    ],
  },
];

const IDS = new Set(SETTINGS_GROUPS.flatMap((g) => g.items.map((i) => i.id)));

// Legacy / consolidated section aliases so existing links (?section=updates, ?section=data, ?section=runtime...) never break.
const ALIASES: Record<string, string> = {
  updates: "general",
  diagnostics: "general",
  runtime: "general",
  usage: "general",
  data: "general",
  archived: "general",
  notifications: "general",
  personalization: "profile",
  projects: "profile",
  remote: "network",
};

/** The section a `?section=` value names, or null when it names none. Old names resolve to their new home. */
export function resolveSection(id: string | null | undefined): string | null {
  if (!id) return null;
  const key = ALIASES[id] ?? id;
  return IDS.has(key) ? key : null;
}

export const SHARED_PAGES: Record<string, string[]> = {};

export function pageOf(id: string): string {
  for (const [page, parts] of Object.entries(SHARED_PAGES)) if (parts.includes(id)) return page;
  return id;
}

export function navGroups(): SettingsGroup[] {
  const hidden = new Set(Object.values(SHARED_PAGES).flatMap((parts) => parts.slice(1)));
  return SETTINGS_GROUPS.map((g) => ({ label: g.label, items: g.items.filter((i) => !hidden.has(i.id)) })).filter((g) => g.items.length > 0);
}

export function filterSettings(query: string, groups: SettingsGroup[] = SETTINGS_GROUPS): SettingsGroup[] {
  const q = query.trim().toLowerCase();
  if (!q) return groups;
  return groups
    .map((g) => ({ label: g.label, items: g.items.filter((i) => i.label.toLowerCase().includes(q)) }))
    .filter((g) => g.items.length > 0);
}

export const SECTION_PURPOSE: Record<string, string> = {
  models: "Auto-pick the best free model, connect API providers, and benchmark accuracy.",
  proactive: "OS-level proactive system operator, desktop floating orb, live voice, daily brief, and background jobs.",
  permissions: "Action tiers (including OS System Operator highest privilege), remembered grants, and audit log.",
  agent: "Browser and computer control switches, tool catalog, and automatic citation & answer review.",
  voice: "Speech-to-text, text-to-speech engines, voice packs, and real-time voice conversation.",
  memory: "What Micro-Planet Bioscience remembers across tasks, dream memory consolidation, and project work log.",
  profile: "Your research profile, writing style, custom instructions, and project defaults.",
  credentials: "NCBI API key, contact email, and university EZproxy / OpenURL institutional access.",
  messaging: "Reach your proactive OS agent from your phone via WeChat, Telegram, or Feishu.",
  network: "HTTP proxy settings, Python network allowlist, and optional LAN access.",
  appearance: "Light or dark theme, accent colour, background, and interface language (EN / 中文).",
  general: "Updates, diagnostics, Python/R runtime, scientific packages, usage, and stored data.",
};

export function groupOf(id: string): string | null {
  return SETTINGS_GROUPS.find((g) => g.items.some((i) => i.id === id))?.label ?? null;
}

export function labelOf(id: string): string | null {
  for (const g of SETTINGS_GROUPS) {
    const item = g.items.find((i) => i.id === id);
    if (item) return item.label;
  }
  return null;
}

export type SettingsHit = { section: string; tab?: string; label: string; terms: string[] };

export const SETTINGS_INDEX: SettingsHit[] = [
  { section: "models", tab: "installed", label: "Model selection", terms: ["use", "kilo", "free", "best", "reasoning", "effort", "thinking", "test", "delete", "chatgpt"] },
  { section: "models", tab: "add", label: "Add models", terms: ["protocol", "messages", "responses", "anthropic", "claude", "deepseek", "qwen", "openai", "api key", "key", "base url", "openrouter", "ollama"] },
  { section: "models", tab: "biohub", label: "Bio-Model Hub", terms: ["boltz", "alphafold", "alphagenome", "evo", "esm3", "txgemma", "foundation"] },
  { section: "models", tab: "scene", label: "Auxiliary model selection", terms: ["planner", "sub-agent", "reviewer", "checker", "proactive", "helper"] },
  { section: "models", tab: "benchmark", label: "Benchmark", terms: ["evalbench", "accuracy", "hallucination", "latency", "compare"] },
  { section: "proactive", tab: "jobs", label: "Proactive OS Agent", terms: ["os", "system operator", "floating ball", "orb", "desktop", "voice", "proactive", "privilege", "pause", "idle"] },
  { section: "proactive", tab: "brief", label: "Brief and dates", terms: ["morning brief", "deadline", "schedule", "summary"] },
  { section: "proactive", tab: "activity", label: "Activity", terms: ["log", "background", "audit", "jobs"] },
  { section: "permissions", tab: "defaults", label: "Default mode", terms: ["plan", "auto", "manual", "full", "system", "operator", "highest privilege", "autonomy", "upload", "publish"] },
  { section: "permissions", tab: "remembered", label: "Remembered permissions", terms: ["grant", "revoke", "connector", "allow"] },
  { section: "permissions", tab: "records", label: "Code review records", terms: ["code", "risk", "delete", "overwrite", "history", "log", "decision"] },
  { section: "agent", tab: "tools", label: "Tools and browser", terms: ["tool", "retrieval", "browser", "computer", "device", "uia"] },
  { section: "agent", tab: "catalog", label: "Tool catalog", terms: ["tool", "catalogue", "arguments", "parameters", "schema"] },
  { section: "agent", tab: "review", label: "Answer review", terms: ["review", "check", "verify", "citation", "doi", "pmid", "statistic", "p-value", "reference"] },
  { section: "voice", label: "Voice", terms: ["speech", "tts", "stt", "microphone", "live voice", "audio", "edge"] },
  { section: "memory", tab: "notes", label: "Things to remember", terms: ["note", "remember", "category", "approve", "suggestion"] },
  { section: "memory", tab: "behaviour", label: "Memory settings", terms: ["recall", "suggest", "tidy", "dream", "earlier results"] },
  { section: "memory", tab: "work", label: "Project history", terms: ["work log", "history", "done", "clear"] },
  { section: "profile", label: "Profile", terms: ["name", "institution", "cv", "resume", "instructions", "style", "personalisation", "projects"] },
  { section: "credentials", label: "Credentials", terms: ["email", "ncbi", "pubmed", "key", "openalex", "ezproxy", "openurl", "university", "library"] },
  { section: "messaging", label: "Messaging apps", terms: ["telegram", "feishu", "wechat", "wecom", "phone", "mobile", "push", "bot"] },
  { section: "network", label: "Network", terms: ["proxy", "request", "allowlist", "whitelist", "python", "internet", "host", "strict", "curl", "remote"] },
  { section: "appearance", label: "Appearance", terms: ["theme", "dark", "light", "colour", "color", "style", "background", "language", "chinese", "english"] },
  { section: "general", tab: "diagnostics", label: "Diagnostics", terms: ["performance", "ripgrep", "orjson", "cache", "check", "install", "package", "python", "log"] },
  { section: "general", tab: "updates", label: "Updates", terms: ["version", "update", "download", "changes", "notifications"] },
  { section: "general", tab: "runtime", label: "Notebook runtime", terms: ["rscript", "bioconductor", "deseq2", "seurat", "interpreter", "kernel", "python", "r"] },
  { section: "general", tab: "packages", label: "Packages & components", terms: ["pip", "conda", "scanpy", "rdkit", "lazyslide", "datalake", "offline", "mirror"] },
  { section: "general", tab: "usage", label: "Usage", terms: ["token", "input", "output", "cost", "tasks", "speed"] },
  { section: "general", tab: "data", label: "Stored data", terms: ["export", "conversations", "size", "folder", "privacy", "version history", "clear", "delete", "archived"] },
  ...SETTINGS_GROUPS.flatMap((g) => g.items.map((i) => ({ section: i.id, label: i.label, terms: [] as string[] }))),
];

export function searchSettings(query: string, translate: (s: string) => string): SettingsHit[] {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return [];
  const hits = SETTINGS_INDEX.filter((hit) => {
    const words = [hit.label, ...hit.terms, labelOf(hit.section) ?? "", groupOf(hit.section) ?? ""];
    if (!hit.tab) words.push(SECTION_PURPOSE[hit.section] ?? "");
    const haystack = words
      .filter(Boolean)
      .flatMap((w) => [w, translate(w)])
      .join(" ")
      .toLowerCase();
    return tokens.every((token) => haystack.includes(token));
  });
  return hits.filter((h) => h.tab || !hits.some((o) => o.section === h.section && o.tab));
}
