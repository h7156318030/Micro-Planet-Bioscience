"use client";

import { useEffect, useState } from "react";
import { getCompanion, putBallMode, type BallMode } from "@/lib/api";
import { PROACTIVE_EVENT } from "@/lib/orb";
import { useI18n } from "@/lib/i18n";

/** Where the floating ball shows. One choice, kept by the backend: the whole desktop (a ball above every window, also when the browser is minimised), only inside
 *  the page, or nowhere. "Off" also stops the background jobs, as the single switch did before. */
const OPTIONS: { id: BallMode; label: string; hint: string }[] = [
  { id: "desktop", label: "Whole screen", hint: "A ball above every window, also when the browser is minimised. Drag it anywhere; a tap opens the chat. Windows only." },
  { id: "page", label: "Inside the app", hint: "The ball stays inside this page, as before." },
  { id: "off", label: "Off", hint: "No ball. Every background job of the proactive agent stops too." },
];

export function BallModePicker() {
  const { t } = useI18n();
  const [mode, setMode] = useState<BallMode | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    getCompanion()
      .then((c) => setMode(c.mode))
      .catch((e) => setMsg(e instanceof Error ? e.message : String(e)));
  }, []);

  const choose = async (next: BallMode) => {
    setMsg(null);
    const before = mode;
    setMode(next);
    try {
      const done = await putBallMode(next);
      setMode(done.mode);
      window.dispatchEvent(new CustomEvent(PROACTIVE_EVENT, { detail: done.mode !== "off" }));
      if (next === "desktop" && !done.running) setMsg(t("The desktop ball is starting; it takes a few seconds. It needs Windows."));
    } catch (e) {
      setMode(before);
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };

  if (mode === null) return msg ? <p className="text-sm text-warn">{msg}</p> : null;
  return (
    <div>
      <p className="text-sm font-medium">{t("Where the floating ball shows")}</p>
      <ul className="mt-2 space-y-2" role="radiogroup" aria-label={t("Where the floating ball shows")}>
        {OPTIONS.map((o) => (
          <li key={o.id}>
            <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-line p-2.5 hover:bg-paper-2">
              <input type="radio" name="ball-mode" className="mt-0.5" checked={mode === o.id} onChange={() => void choose(o.id)} />
              <span className="min-w-0">
                <span className="block text-sm">{t(o.label)}</span>
                <span className="mt-0.5 block text-xs leading-relaxed text-soft">{t(o.hint)}</span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      {msg && <p className="mt-2 text-xs text-warn">{msg}</p>}
    </div>
  );
}
