// The Settings page's sections, grouped by what the user is looking for (System, You, AI, Workspace), as AIPOCH Open-Science
// does. Labels are English source strings; the page translates them when shown. Pure functions here, so the grouping,
// the old links and the search can be tested without rendering the page.

export type SettingsItem = { id: string; label: string; icon: string };
export type SettingsGroup = { label: string; items: SettingsItem[] };

export const SETTINGS_GROUPS: SettingsGroup[] = [
  {
    label: "You",
    items: [
      { id: "profile", label: "Profile", icon: "☺" },
      { id: "personalization", label: "Personalisation", icon: "✦" },
    ],
  },
  {
    label: "AI",
    items: [
      { id: "models", label: "Models", icon: "◈" },
      { id: "classification", label: "Classification service", icon: "⊞" },
      { id: "agent", label: "Agent", icon: "⚙" },
      { id: "memory", label: "Memory", icon: "✎" },
      { id: "voice", label: "Voice", icon: "♪" },
    ],
  },
  {
    label: "Connections",
    items: [
      { id: "remote", label: "Remote access", icon: "⇄" },
      { id: "network", label: "Network", icon: "⌁" },
      { id: "messaging", label: "Messaging apps", icon: "✉" },
      { id: "credentials", label: "Credentials", icon: "⚿" },
      { id: "compute", label: "Compute", icon: "⚡" },
    ],
  },
  {
    label: "Workspace",
    items: [
      { id: "projects", label: "Projects", icon: "▤" },
      { id: "permissions", label: "Permissions", icon: "◧" },
      { id: "runtime", label: "Notebook runtime", icon: "◷" },
      { id: "usage", label: "Usage", icon: "▥" },
      { id: "archived", label: "Archived", icon: "▢" },
      { id: "data", label: "Data and privacy", icon: "▣" },
    ],
  },
  // System comes last: its pages are used least, so they sit below the ones used every day.
  {
    label: "System",
    items: [
      { id: "appearance", label: "Appearance", icon: "◐" },
      { id: "general", label: "General", icon: "≡" },
      { id: "notifications", label: "Notifications", icon: "◌" },
    ],
  },
];

const IDS = new Set(SETTINGS_GROUPS.flatMap((g) => g.items.map((i) => i.id)));

// Sections that now live under General. Links made before the regrouping (?section=updates) still open the right place.
const ALIASES: Record<string, string> = { updates: "general", diagnostics: "general" };

/** The section a `?section=` value names, or null when it names none. Old names resolve to their new home. */
export function resolveSection(id: string | null | undefined): string | null {
  if (!id) return null;
  const key = ALIASES[id] ?? id;
  return IDS.has(key) ? key : null;
}

/** Sections that share one page. None any more: each section is its own entry in the navigation (AIPOCH's flat list), so a page never has a second switch above its own tabs. */
export const SHARED_PAGES: Record<string, string[]> = {};

/** The page a section is shown on: the section itself, or the shared page it is one part of. */
export function pageOf(id: string): string {
  for (const [page, parts] of Object.entries(SHARED_PAGES)) if (parts.includes(id)) return page;
  return id;
}

/** The navigation: each page once. The other parts of a shared page are reached through that page's switch. */
export function navGroups(): SettingsGroup[] {
  const hidden = new Set(Object.values(SHARED_PAGES).flatMap((parts) => parts.slice(1)));
  return SETTINGS_GROUPS.map((g) => ({ label: g.label, items: g.items.filter((i) => !hidden.has(i.id)) })).filter((g) => g.items.length > 0);
}

/** The groups with only the items whose label contains the query (case-insensitive). An empty query keeps everything. */
export function filterSettings(query: string, groups: SettingsGroup[] = SETTINGS_GROUPS): SettingsGroup[] {
  const q = query.trim().toLowerCase();
  if (!q) return groups;
  return groups
    .map((g) => ({ label: g.label, items: g.items.filter((i) => i.label.toLowerCase().includes(q)) }))
    .filter((g) => g.items.length > 0);
}

/** One sentence per section: what the page is for. The page header shows it under the section name (settings redesign). */
export const SECTION_PURPOSE: Record<string, string> = {
  appearance: "Light or dark, the colour, the interface style, the background and the language.",
  general: "Version, updates, diagnostics and storage for this computer.",
  local: "PDF reading, and the optional features this project does not use yet.",
  compute: "SSH machines you add. Adding one records it; a test connects and runs one echo.",
  notifications: "Desktop alerts when a task you started finishes or fails.",
  profile: "Your background, used to tailor answers to you.",
  personalization: "How Micro-Planet Bioscience writes, and what it keeps in mind about you.",
  models: "Which model answers, and which model each helper uses.",
  classification: "A fast classification model (Jev) that chooses how a task is run and which tools it needs. Off or down, the built-in rules decide.",
  agent: "How the agent works: its tools, browser control and answer review.",
  memory: "What Micro-Planet Bioscience remembers across tasks, and what you can review or delete.",
  proactive: "Background checks and suggestions the agent makes on its own.",
  voice: "How replies are spoken and speech is heard, and which voice role speaks.",
  remote: "Use Micro-Planet Bioscience from another device on your network, with an access token.",
  network: "Proxy settings used for web and model requests, and which addresses the Python session may reach.",
  messaging: "Reach the proactive agent from your phone, through Telegram or Feishu.",
  credentials: "The contact email and the NCBI key the literature services use. Model providers and their keys are under Models.",
  projects: "Projects group tasks and share instructions and skills.",
  permissions: "Actions you allowed the agent to take without asking again.",
  runtime: "What the program is doing right now.",
  usage: "Tokens and time used by your tasks.",
  archived: "Sessions you archived. Restore one to bring it back to the list.",
  data: "Where your data lives, how to export it, and how to clear it.",
};

/** The group a section belongs to, for the page header (for example "AI"). */
export function groupOf(id: string): string | null {
  return SETTINGS_GROUPS.find((g) => g.items.some((i) => i.id === id))?.label ?? null;
}

/** The label a section is shown under in the navigation, for the page header. */
export function labelOf(id: string): string | null {
  for (const g of SETTINGS_GROUPS) {
    const item = g.items.find((i) => i.id === id);
    if (item) return item.label;
  }
  return null;
}

/**
 * What the settings search can find: a section (no tab), or one tab of a section. `label` is the name the page shows (an English source
 * string, translated on the page), and `terms` are the words a person would look for, in English. The search also matches the translation.
 */
export type SettingsHit = { section: string; tab?: string; label: string; terms: string[] };

export const SETTINGS_INDEX: SettingsHit[] = [
  { section: "general", tab: "updates", label: "Updates", terms: ["version", "update", "download", "changes"] },
  { section: "general", tab: "diagnostics", label: "Diagnostics", terms: ["check", "install", "package", "python", "pdf", "log", "problem"] },
  { section: "data", tab: "stored", label: "Storage", terms: ["disk", "size", "space", "folder", "stored data"] },
  { section: "notifications", label: "Notifications", terms: ["alert", "desktop", "finish", "fail"] },
  { section: "messaging", label: "Messaging apps", terms: ["telegram", "feishu", "wechat", "wecom", "phone", "mobile", "push", "pair", "bot"] },
  { section: "profile", tab: "basics", label: "Basics", terms: ["name", "institution", "position", "scholar", "orcid", "website", "languages", "research areas", "goals", "interests", "projects", "skills", "background"] },
  { section: "profile", tab: "recognise", label: "Recognise information", terms: ["cv", "resume", "read", "upload", "file", "pdf", "fill"] },
  { section: "profile", tab: "learned", label: "Learned", terms: ["topic", "forget", "learn", "watch"] },
  { section: "appearance", label: "Appearance", terms: ["theme", "dark", "light", "colour", "color", "style", "background", "picture", "language", "appearance"] },
  { section: "personalization", tab: "look", label: "Look and output", terms: ["language", "python", "image", "format"] },
  { section: "archived", label: "Archived", terms: ["keep tasks", "archive", "history", "older", "days", "restore"] },
  { section: "personalization", tab: "instructions", label: "Instructions", terms: ["custom", "rule", "always", "answer"] },
  { section: "models", tab: "add", label: "Add models", terms: ["protocol", "messages", "responses", "anthropic", "claude", "chat completions", "test", "provider", "api key", "key", "base url", "chatgpt", "login", "sign in", "openrouter", "ollama", "search", "find", "free", "paid"] },
  { section: "models", tab: "installed", label: "Model selection", terms: ["use", "reasoning", "effort", "thinking", "test", "delete", "menu", "hide", "chatgpt"] },
  { section: "models", tab: "scene", label: "Auxiliary model selection", terms: ["planner", "sub-agent", "reviewer", "checker", "picture", "image", "thinking", "helper", "result check"] },
  { section: "agent", tab: "framework", label: "Agent framework", terms: ["framework", "engine", "backend", "claude", "codex", "hermes", "opencode", "codebuddy", "pi", "agent", "self-bioscience", "harness"] },
  { section: "agent", tab: "tools", label: "Tools and browser", terms: ["tool", "retrieval", "browser", "computer", "device"] },
  { section: "agent", tab: "catalog", label: "Tool catalog", terms: ["tool", "catalogue", "arguments", "parameters", "schema", "specialist", "not ready"] },
  { section: "agent", tab: "review", label: "Answer review", terms: ["review", "check", "experimental", "verify", "citation", "doi", "pmid", "statistic", "p-value", "methods", "reference"] },
  { section: "memory", tab: "notes", label: "Things to remember", terms: ["note", "remember", "category", "approve", "suggestion", "scope"] },
  { section: "memory", tab: "behaviour", label: "Memory settings", terms: ["recall", "suggest", "tidy", "dream", "earlier results", "last session", "how memory works"] },
  { section: "memory", tab: "work", label: "Project history", terms: ["work log", "history", "done", "clear"] },
  { section: "projects", tab: "context", label: "Background and instructions", terms: ["background", "goal", "instruction", "rule"] },
  { section: "projects", tab: "defaults", label: "Defaults and skills", terms: ["default", "mode", "sub-agent", "reasoning", "skill"] },
  { section: "projects", tab: "files", label: "Files and tools", terms: ["file", "drive", "tool", "switch off"] },
  { section: "permissions", tab: "defaults", label: "Default mode", terms: ["plan", "auto", "manual", "full", "task mode", "approval", "actions", "autonomy", "upload", "publish"] },
  { section: "permissions", tab: "remembered", label: "Remembered permissions", terms: ["grant", "revoke", "connector", "allow"] },
  { section: "permissions", tab: "records", label: "Code review records", terms: ["code", "risk", "delete", "overwrite", "upload", "refused", "history", "log", "decision"] },
  { section: "runtime", tab: "status", label: "Status", terms: ["agent", "model", "version", "busy", "running"] },
  { section: "runtime", tab: "python", label: "Python", terms: ["interpreter", "notebook", "kernel", "environment"] },
  { section: "runtime", tab: "r", label: "R", terms: ["rscript", "bioconductor", "deseq2", "seurat", "session", "variables", "kernel"] },
  { section: "compute", tab: "hosts", label: "Hosts", terms: ["ssh", "server", "test", "remove", "connection"] },
  { section: "compute", tab: "add", label: "Add a host", terms: ["ssh", "address", "user", "port", "server"] },
  { section: "network", label: "Network", terms: ["proxy", "request", "allowlist", "whitelist", "python", "internet", "host", "strict", "block", "limit", "curl"] },
  { section: "classification", label: "Classification service", terms: ["jev", "typesafe", "classifier", "routing", "route", "lane", "capability", "skill", "select", "key", "api key", "intent"] },
  { section: "credentials", tab: "literature", label: "Literature access", terms: ["email", "ncbi", "pubmed", "key", "openalex"] },
  { section: "remote", tab: "mode", label: "Mode", terms: ["off", "browser access", "app", "remote"] },
  { section: "remote", tab: "connect", label: "Connect", terms: ["address", "token", "firewall", "device", "phone"] },
  { section: "usage", tab: "tasks", label: "Tasks", terms: ["usage", "code runs", "chart", "history", "speed"] },
  { section: "usage", tab: "tokens", label: "Tokens", terms: ["token", "input", "output", "cost", "budget"] },
  { section: "usage", tab: "quality", label: "Quality", terms: ["evaluation", "evalbench", "regression", "compare", "runs", "benchmark", "facts", "sources"] },
  { section: "data", tab: "stored", label: "Stored data", terms: ["export", "conversations", "size", "folder", "privacy", "version history", "versions", "older files", "adopt", "results"] },
  { section: "data", tab: "clear", label: "Clear conversations", terms: ["delete", "erase", "reset", "remove"] },
  { section: "data", tab: "licence", label: "Dataset licence", terms: ["commercial", "licence", "license", "dataset"] },
  { section: "archived", label: "Archived", terms: ["restore", "sessions", "archive"] },
  ...SETTINGS_GROUPS.flatMap((g) => g.items.map((i) => ({ section: i.id, label: i.label, terms: [] as string[] }))),
];

/**
 * The index entries that match a search, case-insensitively, in English or in the translation the page shows. A section's own entry
 * matches its name, its group and its purpose; a tab matches its name, its words, and its section's name.
 */
export function searchSettings(query: string, translate: (s: string) => string): SettingsHit[] {
  // every word of the query must appear somewhere in the entry, so "morning brief" finds the brief though no single word holds both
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
  // a section's own entry is left out when one of its tabs already matches, so the same section is not listed twice
  return hits.filter((h) => h.tab || !hits.some((o) => o.section === h.section && o.tab));
}
