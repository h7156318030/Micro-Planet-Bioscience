// Which protocol each model endpoint speaks, as the provider list shows and changes it. Pure functions, tested in
// web/tests/model-protocols.test.mts. The server keeps the choice by host name; a host not listed uses chat completions.

import type { ModelProtocol } from "./api.ts";

/** The host of a provider's base address, lower case ("" when it cannot be read). */
export function hostOf(baseUrl: string): string {
  const text = baseUrl.trim();
  if (!text) return "";
  try {
    return new URL(text.includes("://") ? text : `https://${text}`).hostname.toLowerCase();
  } catch {
    return "";
  }
}

/** The protocol a provider uses now. */
export function protocolFor(protocols: Record<string, ModelProtocol>, baseUrl: string): ModelProtocol {
  return protocols[hostOf(baseUrl)] ?? "chat";
}

/** The mapping with one provider's protocol set. "chat" is the default, so it is removed rather than stored. Other hosts are left as they are. */
export function withProtocol(protocols: Record<string, ModelProtocol>, baseUrl: string, protocol: ModelProtocol): Record<string, ModelProtocol> {
  const host = hostOf(baseUrl);
  if (!host) return protocols;
  const next = { ...protocols };
  if (protocol === "chat") delete next[host];
  else next[host] = protocol;
  return next;
}

/** The protocol the server suggests for this provider's host, when it is not the one in use. */
export function suggestionFor(suggested: Record<string, ModelProtocol>, protocols: Record<string, ModelProtocol>, baseUrl: string): ModelProtocol | null {
  const s = suggested[hostOf(baseUrl)];
  return s && s !== protocolFor(protocols, baseUrl) ? s : null;
}

/** What each protocol is, as English source strings (the page translates them). */
export const PROTOCOLS: { id: ModelProtocol; label: string; detail: string }[] = [
  { id: "chat", label: "Chat completions (default)", detail: "The OpenAI-compatible protocol that almost every provider offers." },
  { id: "messages", label: "Anthropic Messages", detail: "The native protocol of Claude models, with tool use and thinking." },
  { id: "responses", label: "OpenAI Responses", detail: "The newer OpenAI protocol, with an API key." },
];

/** Hosts that appear twice in a list share one choice: the page says so rather than letting two rows disagree. */
export function sharedHosts(baseUrls: string[]): Set<string> {
  const seen = new Set<string>();
  const shared = new Set<string>();
  for (const u of baseUrls) {
    const h = hostOf(u);
    if (!h) continue;
    if (seen.has(h)) shared.add(h);
    seen.add(h);
  }
  return shared;
}
