"use client";

import { useCallback, useEffect, useState } from "react";
import { getNetworkPolicy, putNetworkPolicy, type NetworkMode, type NetworkPolicy } from "@/lib/api";
import { Card, alertError } from "@/components/settings/ui";
import { addHost, changed, hostsText, modeChoices, parseHosts, suggestions } from "@/lib/network-policy";
import { useI18n } from "@/lib/i18n";

/** What the Python session may reach on the internet: not limited (the default), the research sources and package sites plus your hosts,
 *  or only your hosts. A host that is refused is named in the step's output so the agent can say so, and offered here to add. This guards
 *  the Python session only, and it is a guard against mistakes and surprises, not a sandbox. */
export function NetworkPolicyCard() {
  const { t } = useI18n();
  const [policy, setPolicy] = useState<NetworkPolicy | null>(null);
  const [mode, setMode] = useState<NetworkMode>("off");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    getNetworkPolicy()
      .then((p) => {
        setPolicy(p);
        setMode(p.mode);
        setText(hostsText(p.hosts));
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (!policy) return <Card title={t("Python network access")}>{error ? <div className={alertError}>{error}</div> : <p className="text-sm text-ink-2">{t("Loading…")}</p>}</Card>;

  const parsed = parseHosts(text);
  const dirty = changed({ mode: policy.mode, hosts: policy.hosts }, { mode, hosts: parsed.hosts });
  const offer = suggestions(policy.blocked, parsed.hosts);

  const save = async () => {
    if (parsed.bad.length) return;
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await putNetworkPolicy(mode, parsed.hosts);
      setSaved(true);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title={t("Python network access")}>
      <p className="text-sm text-soft">{t("Which internet addresses the Python session may reach. The agent's own web search and database tools are not affected.")}</p>
      <div role="radiogroup" aria-label={t("Python network access")} className="space-y-2">
        {modeChoices(policy.builtin.length).map((m) => (
          <label key={m.id} className={`flex cursor-pointer items-start gap-3 rounded-lg border px-3 py-2 ${mode === m.id ? "border-accent bg-accent-soft" : "border-line hover:border-accent"}`}>
            <input type="radio" name="network-mode" checked={mode === m.id} onChange={() => setMode(m.id)} className="mt-1" />
            <span className="min-w-0">
              <span className="block text-sm font-medium">{t(m.label)}</span>
              <span className="block text-xs text-soft">{t(m.detail, m.vars)}</span>
            </span>
          </label>
        ))}
      </div>

      {mode !== "off" && (
        <div className="space-y-2">
          <label className="block text-sm font-medium" htmlFor="network-hosts">
            {t("Hosts you add")}
          </label>
          <textarea
            id="network-hosts"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setSaved(false);
            }}
            rows={4}
            spellCheck={false}
            placeholder={t("One host per line, for example data.lab.example. A host also covers its subdomains.")}
            className="w-full rounded-md border border-line bg-paper px-2.5 py-1.5 font-mono text-xs outline-none focus:border-accent"
          />
          {parsed.bad.length > 0 && <p className="text-xs text-warn">{t("Not a host name: {list}", { list: parsed.bad.join(", ") })}</p>}
          {offer.length > 0 && (
            <div className="rounded-md border border-line p-2 text-xs">
              <p className="mb-1 font-medium">{t("Refused lately")}</p>
              <ul className="space-y-1">
                {offer.map((h) => (
                  <li key={h} className="flex items-center justify-between gap-2">
                    <span className="font-mono">{h}</span>
                    <button type="button" onClick={() => setText(hostsText(addHost(parsed.hosts, h)))} className="rounded-md border border-line px-2 py-0.5 hover:border-accent">
                      {t("Add")}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <details className="text-xs">
            <summary className="cursor-pointer text-soft hover:text-ink">{t("Built-in research and package sites ({n})", { n: policy.builtin.length })}</summary>
            <p className="mt-1 break-words font-mono text-micro text-soft">{policy.builtin.join(" · ")}</p>
          </details>
          <details className="text-xs">
            <summary className="cursor-pointer text-soft hover:text-ink">{t("Model services, always allowed ({n})", { n: policy.models.length })}</summary>
            <p className="mt-1 break-words font-mono text-micro text-soft">{policy.models.join(" · ")}</p>
          </details>
        </div>
      )}

      <p className="text-xs text-soft">
        {t(
          "This limits the Python session only. It does not cover shell commands such as curl or wget, or a program that connects to a numeric address. R is not covered either: while a limit is on, R code that reaches the internet is refused, so fetch the data with Python and read the saved file in R. It is a guard against mistakes, not a sandbox.",
        )}
      </p>

      {error && <div className={alertError}>{error}</div>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={save} disabled={busy || !dirty || parsed.bad.length > 0} className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50">
          {busy ? t("Saving…") : t("Save")}
        </button>
        {saved && <span role="status" className="text-xs text-soft">{t("Saved. A running Python session starts again under the new rules at its next step, and its variables are gone.")}</span>}
      </div>
    </Card>
  );
}
