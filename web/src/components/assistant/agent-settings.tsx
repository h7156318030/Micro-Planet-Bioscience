"use client";

import { useEffect, useState } from "react";
import { getAgentSettings, putAgentSettings, restoreAgentDefaults, type AgentLevel, type AgentSettings } from "@/lib/api";
import { restoreLines, type RestoreLine } from "@/lib/restore-summary";
import { useI18n } from "@/lib/i18n";
import { BallModePicker } from "@/components/settings/ball-mode";

const LEVEL_LABEL: Record<AgentLevel, string> = { auto: "Runs by itself", ask: "Asks first", off: "Off" };

/** The four ways a stuck task is handled, as the option offers them (the default is "ask"). */
const STUCK_OPTIONS: { id: "off" | "remind" | "ask" | "auto"; label: string; hint: string }[] = [
  { id: "off", label: "Do nothing", hint: "The agent leaves a stuck task alone." },
  { id: "remind", label: "Remind it only", hint: "It is asked to say why it is stuck and to try another way. Nothing is stopped." },
  { id: "ask", label: "Remind, then offer a restart", hint: "If it stays quiet, the agent offers a restart in the chat, and you decide." },
  { id: "auto", label: "Remind, then restart by itself", hint: "If it stays quiet, the agent restarts it in a new session. The old steps stay in the old session." },
];

/**
 * What the proactive agent may do, and where: how a stuck task is handled (one option), each other action runs by itself, asks first, or is
 * off, and the agent acts in all projects or only in the ones picked. Searching outside this computer always asks first. Each change is saved
 * at once.
 */
export function AgentSettingsPanel({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const [s, setS] = useState<AgentSettings | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [restored, setRestored] = useState<RestoreLine[]>([]);

  useEffect(() => {
    getAgentSettings()
      .then(setS)
      .catch((e) => setMsg(e instanceof Error ? e.message : String(e)));
  }, []);

  const save = (body: Parameters<typeof putAgentSettings>[0]) =>
    putAgentSettings(body)
      .then((v) => {
        setS(v);
        setMsg(t("Saved."));
      })
      .catch((e) => setMsg(e instanceof Error ? e.message : String(e)));

  const restore = async (overwrite: boolean) => {
    setRestoring(true);
    setConfirmReset(false);
    setMsg(null);
    try {
      const r = await restoreAgentDefaults(overwrite);
      setS(r);
      const labelOf = (name: string) => {
        const a = r.actions.find((x) => x.name === name);
        return a ? t(a.label) : name;
      };
      setRestored(restoreLines(r.restored, labelOf));
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setRestoring(false);
    }
  };

  if (!s) return <p className="p-4 text-sm text-soft">{msg ?? t("Loading…")}</p>;
  const allScope = s.scope === "all";
  const picked = allScope ? s.projects.map((p) => p.id) : s.scope;
  const rowActions = s.actions.filter((a) => !s.stuck_actions.includes(a.name));

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <p className="text-sm font-medium">{t("What the agent may do")}</p>
        <button type="button" onClick={onClose} className="rounded-md border border-line px-2.5 py-1 text-xs text-soft hover:text-ink">
          {t("Back")}
        </button>
      </header>
      <div className="flex-1 space-y-6 overflow-y-auto p-4">
        <section>
          <BallModePicker />
        </section>

        <section>
          <p className="text-sm font-medium">{t("Stuck tasks")}</p>
          <p className="mt-1 text-xs leading-relaxed text-soft">{t("What the agent does when a running task makes no progress for ten minutes.")}</p>
          <ul className="mt-3 space-y-2">
            {STUCK_OPTIONS.filter((o) => s.stuck_modes.includes(o.id)).map((o) => (
              <li key={o.id}>
                <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-line p-2.5 hover:bg-paper-2">
                  <input
                    type="radio"
                    name="agent-stuck"
                    className="mt-0.5"
                    checked={s.stuck === o.id}
                    onChange={() => save({ stuck: o.id })}
                  />
                  <span className="min-w-0">
                    <span className="block text-sm">
                      {t(o.label)}
                      {o.id === "ask" ? ` · ${t("default")}` : ""}
                    </span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-soft">{t(o.hint)}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {s.stuck === "custom" && <p className="mt-2 text-xs text-soft">{t("Set action by action below.")}</p>}
        </section>

        <section>
          <p className="text-sm font-medium">{t("Other actions")}</p>
          <p className="mt-1 text-xs leading-relaxed text-soft">
            {t("Each action runs by itself, asks you first, or is off. Searching outside this computer always asks first. When you ask for a change in the chat, the agent makes it; these settings govern what it does on its own initiative.")}
          </p>
          <ul className="mt-3 space-y-2">
            {rowActions.map((a) => (
              <li key={a.name} className="flex items-center justify-between gap-3 text-sm">
                <span className="min-w-0">{t(a.label)}</span>
                <select
                  aria-label={t(a.label)}
                  value={s.permissions[a.name]}
                  onChange={(e) => save({ permissions: { [a.name]: e.target.value as AgentLevel } })}
                  className="shrink-0 rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                >
                  {s.levels
                    .filter((l) => !(l === "auto" && s.always_ask.includes(a.name)) && !(l === "ask" && s.no_ask.includes(a.name)))
                    .map((l) => (
                      <option key={l} value={l}>
                        {t(LEVEL_LABEL[l])}
                      </option>
                    ))}
                </select>
              </li>
            ))}
          </ul>
        </section>

        <section>
          <p className="text-sm font-medium">{t("Where it may act")}</p>
          <label className="mt-2 flex items-center gap-2 text-sm">
            <input type="radio" name="agent-scope" checked={allScope} onChange={() => save({ scope: "all" })} />
            {t("All projects")}
          </label>
          <label className="mt-1 flex items-center gap-2 text-sm">
            <input type="radio" name="agent-scope" checked={!allScope} onChange={() => save({ scope: picked })} />
            {t("Only the projects I pick")}
          </label>
          {!allScope && (
            <ul className="mt-2 space-y-1 pl-6">
              {s.projects.map((p) => {
                const chosen: string[] = Array.isArray(s.scope) ? s.scope : [];
                const on = chosen.includes(p.id);
                return (
                  <li key={p.id}>
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={on}
                        onChange={() => save({ scope: on ? chosen.filter((x) => x !== p.id) : [...chosen, p.id] })}
                      />
                      {p.id === "quick" ? t("Quick tasks") : p.name}
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section>
          <p className="text-sm font-medium">{t("Restore the defaults")}</p>
          <p className="mt-1 text-xs leading-relaxed text-soft">
            {t("Filling in what is missing keeps every choice you made. A full reset puts every action back to its default, including the ones you set yourself.")}
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button type="button" disabled={restoring} onClick={() => restore(false)} className="rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-50">
              {t("Fill in the missing defaults")}
            </button>
            {!confirmReset ? (
              <button type="button" disabled={restoring} onClick={() => setConfirmReset(true)} className="rounded-md border border-line px-2.5 py-1 text-xs text-soft hover:border-warn hover:text-warn disabled:opacity-50">
                {t("Reset everything to the defaults")}
              </button>
            ) : (
              <span className="flex items-center gap-2 text-xs">
                <span className="text-warn">{t("This changes every action to its default.")}</span>
                <button type="button" onClick={() => restore(true)} className="rounded-md bg-warn px-2.5 py-1 text-white">
                  {t("Reset")}
                </button>
                <button type="button" onClick={() => setConfirmReset(false)} className="rounded-md border border-line px-2.5 py-1 text-soft hover:text-ink">
                  {t("Cancel")}
                </button>
              </span>
            )}
          </div>
          {restored.length > 0 && (
            <ul role="status" className="mt-2 space-y-0.5 text-xs text-soft">
              {restored.map((l) => (
                <li key={l.key}>{t(l.key, { list: l.list.join(", ") })}</li>
              ))}
            </ul>
          )}
        </section>

        {msg && <p className="text-xs text-soft">{msg}</p>}
      </div>
    </div>
  );
}
