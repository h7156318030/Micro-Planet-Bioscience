// The text a user pastes into a bug report: version, the environment checks, and the end of the server log.
// Anything that looks like an API key is replaced before the text leaves the page (U1-4).

export type ReportCheck = { label: string; status: string; detail: string; fix?: string };

// A bare key (sk-…, sk-or-v1-…) is replaced whole. A value after a key-like name (api key, token, secret, password) is replaced,
// and the name stays so the line still makes sense.
const BARE_KEY = /\bsk-[A-Za-z0-9_-]{8,}/g;
const NAMED_VALUE = /\b(api[_ -]?key|token|secret|password)(\s*[:=]\s*)\S+/gi;

/** The text with key-like values replaced by "[redacted]". */
export function redact(text: string): string {
  return text
    .replace(NAMED_VALUE, (_m, name: string, sep: string) => `${name}${sep}[redacted]`)
    .replace(BARE_KEY, "[redacted]");
}

export function buildReport(opts: {
  version: string;
  overall: string;
  checks: ReportCheck[];
  logName?: string;
  logLines?: string[];
  when?: Date;
}): string {
  const when = (opts.when ?? new Date()).toISOString();
  const lines = [
    "Micro-Planet Bioscience diagnostic report",
    `Time: ${when}`,
    `Version: ${opts.version}`,
    `Overall: ${opts.overall}`,
    "",
    "Checks:",
    ...opts.checks.map((c) => `- [${c.status}] ${c.label}: ${c.detail}${c.status !== "ok" && c.fix ? ` (fix: ${c.fix})` : ""}`),
  ];
  if (opts.logLines && opts.logLines.length) {
    lines.push("", `Last lines of ${opts.logName ?? "the log"}:`, ...opts.logLines.slice(-60));
  }
  return redact(lines.join("\n"));
}
