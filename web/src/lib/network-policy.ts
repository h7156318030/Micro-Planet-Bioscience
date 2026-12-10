// The network rules of the Python session, as the Network page edits them. Pure functions, tested in web/tests/network-policy.test.mts.
// The server checks the same things again and refuses what is not a host name; this keeps the page from sending what it will refuse.

import type { NetworkMode } from "./api.ts";

const HOST = /^[a-z0-9]([a-z0-9._-]*[a-z0-9])?$/;

/** A host name from what a person types or pastes: a bare name, an address with a path, a name with a port. Lower case, no dots at the ends. */
export function cleanHost(value: string): string {
  let text = value.trim().toLowerCase();
  if (!text) return "";
  text = text.replace(/^[a-z][a-z0-9+.-]*:\/\//, "");
  text = text.split(/[/?#]/)[0];
  text = text.replace(/^[^@]*@/, "");
  text = text.replace(/:\d+$/, "");
  return text.replace(/^\.+|\.+$/g, "");
}

/** Hosts typed one per line, or separated by commas or spaces. Valid ones come back once each; what is not a host name is listed apart. */
export function parseHosts(text: string): { hosts: string[]; bad: string[] } {
  const hosts: string[] = [];
  const bad: string[] = [];
  for (const raw of text.split(/[\s,;]+/)) {
    if (!raw.trim()) continue;
    const host = cleanHost(raw);
    if (HOST.test(host) && host.length <= 253) {
      if (!hosts.includes(host)) hosts.push(host);
    } else bad.push(raw.trim());
  }
  return { hosts, bad };
}

/** The hosts as the text box shows them: one per line. */
export function hostsText(hosts: string[]): string {
  return hosts.join("\n");
}

/** A host added to the list when it is not there yet. */
export function addHost(hosts: string[], host: string): string[] {
  const h = cleanHost(host);
  return h && !hosts.includes(h) ? [...hosts, h] : hosts;
}

/** Whether the draft differs from what is saved (the order of hosts does not matter). */
export function changed(saved: { mode: NetworkMode; hosts: string[] }, draft: { mode: NetworkMode; hosts: string[] }): boolean {
  if (saved.mode !== draft.mode) return true;
  const a = [...saved.hosts].sort().join("\n");
  const b = [...draft.hosts].sort().join("\n");
  return a !== b;
}

/** The three modes with what each means, as English source strings (the page translates them). `builtin` is how many sites the allowlist contains. */
export function modeChoices(builtin: number): { id: NetworkMode; label: string; detail: string; vars?: Record<string, number> }[] {
  return [
    { id: "off", label: "Not limited", detail: "Python can reach any address. This is the default." },
    {
      id: "allowlist",
      label: "Allowlist",
      detail: "Python can reach research data sources and package sites ({n} built in), the model services, and the hosts you add.",
      vars: { n: builtin },
    },
    { id: "strict", label: "Strict", detail: "Python can reach only the hosts you add and the model services." },
  ];
}

/** Hosts refused lately that are not on the list yet: the ones worth offering to add. */
export function suggestions(blocked: { host: string }[], hosts: string[]): string[] {
  return blocked.map((b) => b.host).filter((h, i, all) => all.indexOf(h) === i && !hosts.includes(h));
}
