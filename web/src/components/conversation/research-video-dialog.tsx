"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { cancelFilmComponentInstall, cancelOrDeleteFilm, filmUrl, filmVoiceSample, filmVoices, getFilmComponent, installFilmComponent, removeFilmComponent, startFilm } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import {
  activeFilm,
  componentAction,
  elapsedText,
  installShare,
  latestDone,
  megabytes,
  progressShare,
  VOICES,
  type FilmComponent,
  type FilmJob,
  type FilmLanguage,
  type FilmVariant,
  type VideoKind,
  type VoiceName,
} from "@/lib/research-video";

const OPTIONS: { kind: VideoKind; title: string; text: string }[] = [
  { kind: "explain", title: "Research explainer", text: "Shows the research question, the method and the conclusions with figures." },
  { kind: "replay", title: "Operation replay", text: "Replays the conversation, the operations and the results in order." },
];

const MAKERS: { id: FilmVariant; name: string; text: string }[] = [
  { id: "adapted", name: "Adapted to this app", text: "The film plays in this app's own window and name. English or Chinese narration." },
  { id: "standard", name: "Standard (Open-Science)", text: "The open-source film maker as it is, in its own look. English narration." },
];

const STEP_NAMES = ["Reading the session", "Writing the script", "Recording the voice", "Drawing the pictures", "Putting the film together"];

/** The film component's state, kept current while it is being downloaded. */
function useComponent() {
  const [comp, setComp] = useState<FilmComponent | null>(null);
  const [problem, setProblem] = useState("");
  const refresh = useCallback(async () => {
    try {
      const c = await getFilmComponent();
      setComp(c);
      return c;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
      return null;
    }
  }, []);
  useEffect(() => {
    const timer = setTimeout(() => void refresh(), 0);
    return () => clearTimeout(timer);
  }, [refresh]);
  const installing = comp?.job.state === "running";
  useEffect(() => {
    if (!installing) return;
    const timer = window.setInterval(() => void refresh(), 1000);
    return () => window.clearInterval(timer);
  }, [installing, refresh]);
  return { comp, refresh, problem };
}

/** The research short film. The backend makes it in the background (reading the session, writing a script, recording the voice, building the player, putting it together), so this dialog
 *  only starts it, shows how far it is and plays the result: closing it ("Run in background") does not stop it. `films` is kept current by useFilms in the page. The film maker's libraries
 *  and narration voice are not part of the app: the first time, the dialog offers to download them. */
export function ResearchVideoDialog({ conversationId, films, refresh, onClose }: { conversationId: string; films: FilmJob[]; refresh: () => Promise<unknown>; onClose: () => void }) {
  const { t, lang } = useI18n();
  const [kind, setKind] = useState<VideoKind>("explain");
  const [variant, setVariant] = useState<FilmVariant>("adapted");
  const [language, setLanguage] = useState<FilmLanguage>(lang === "zh" ? "zh" : "en"); // the film is in the language of the interface unless another is chosen
  const [voice, setVoice] = useState<VoiceName>("auto"); // the Chinese voice
  const [ready, setReady] = useState<Record<string, boolean>>({ auto: true, windows: true });
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const [again, setAgain] = useState(false); // the person asked for another film while a finished one is shown
  const [sample, setSample] = useState<{ state: "idle" | "loading" | "playing"; note: string }>({ state: "idle", note: "" });
  const audio = useRef<HTMLAudioElement | null>(null);
  const component = useComponent();

  const running = activeFilm(films);
  const done = latestDone(films);
  const failed = !running && films[0]?.state === "failed" ? films[0] : undefined;
  const spoken: FilmLanguage = variant === "standard" ? "en" : language; // the standard film maker narrates in English only
  const action = component.comp ? componentAction(component.comp) : "download";
  const canStart = action === "ready" && !starting && (spoken === "en" || ready[voice]);

  useEffect(() => {
    void filmVoices().then((r) => setReady({ auto: true, windows: true, ...r.voices })).catch(() => {});
  }, []);
  useEffect(() => () => audio.current?.pause(), []);

  const start = async () => {
    setStarting(true);
    setError("");
    try {
      await startFilm(conversationId, kind, variant, spoken, voice);
      setAgain(false);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      void component.refresh();
    } finally {
      setStarting(false);
    }
  };

  const download = async () => {
    setError("");
    try {
      await installFilmComponent();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    void component.refresh();
  };

  const listen = async () => {
    audio.current?.pause();
    setSample({ state: "loading", note: "" });
    try {
      const { url, voice: spoke } = await filmVoiceSample(voice, "zh");
      const a = new Audio(url);
      audio.current = a;
      a.onended = () => setSample({ state: "idle", note: "" });
      await a.play();
      setSample({ state: "playing", note: spoke !== voice && voice !== "auto" ? t("{voice} was not available: this is {actual}.", { voice, actual: spoke }) : "" });
    } catch (e) {
      setSample({ state: "idle", note: e instanceof Error ? e.message : String(e) });
    }
  };

  const stop = async (job: FilmJob) => {
    await cancelOrDeleteFilm(job.id).catch(() => {});
    await refresh();
  };

  const body = running ? (
    <Progress job={running} />
  ) : done && !again && !failed ? (
    <Player job={done} onAgain={() => setAgain(true)} onDelete={async () => { await stop(done); }} />
  ) : (
    <div className="p-5">
      <div role="radiogroup" aria-label={t("Kind of film")} className="grid gap-3 sm:grid-cols-2">
        {OPTIONS.map((o) => (
          <button
            key={o.kind}
            type="button"
            role="radio"
            aria-checked={kind === o.kind}
            onClick={() => setKind(o.kind)}
            className={`rounded-xl border p-3 text-left ${kind === o.kind ? "border-accent bg-accent-soft/40 ring-1 ring-accent" : "border-line hover:border-accent"}`}
          >
            <div className="mb-2 grid h-24 place-items-center rounded-lg border border-line bg-card">{o.kind === "explain" ? <ExplainArt /> : <ReplayArt />}</div>
            <p className="text-sm font-medium text-accent">{t(o.title)}</p>
            <p className="mt-0.5 text-xs leading-relaxed text-soft">{t(o.text)}</p>
          </button>
        ))}
      </div>

      <div role="radiogroup" aria-label={t("Film maker")} className="mt-4 grid gap-2 sm:grid-cols-2">
        {MAKERS.map((m) => (
          <button
            key={m.id}
            type="button"
            role="radio"
            aria-checked={variant === m.id}
            onClick={() => setVariant(m.id)}
            className={`rounded-lg border px-3 py-2 text-left ${variant === m.id ? "border-accent bg-accent-soft/40 ring-1 ring-accent" : "border-line hover:border-accent"}`}
          >
            <span className="block text-sm font-medium">{t(m.name)}</span>
            <span className="block text-xs text-soft">{t(m.text)}</span>
          </button>
        ))}
      </div>

      {variant === "adapted" && (
        <>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-soft">{t("Language of the film")}</span>
            <div role="radiogroup" aria-label={t("Language of the film")} className="flex gap-1.5">
              {(["en", "zh"] as const).map((l) => (
                <button
                  key={l}
                  type="button"
                  role="radio"
                  aria-checked={language === l}
                  onClick={() => {
                    setLanguage(l);
                    setSample({ state: "idle", note: "" });
                  }}
                  className={`rounded-lg border px-3 py-1.5 text-sm ${language === l ? "border-accent bg-accent-soft/40 text-ink ring-1 ring-accent" : "border-line text-soft hover:border-accent"}`}
                >
                  {l === "en" ? t("English") : t("Chinese")}
                </button>
              ))}
            </div>
          </div>
          {language === "zh" && (
            <>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <label htmlFor="film-voice" className="text-xs font-medium text-soft">
                  {t("Chinese voice")}
                </label>
                <select
                  id="film-voice"
                  value={voice}
                  onChange={(e) => {
                    setVoice(e.target.value as VoiceName);
                    setSample({ state: "idle", note: "" });
                  }}
                  className="min-w-0 flex-1 rounded-lg border border-line bg-card px-2 py-1.5 text-sm"
                >
                  {VOICES.map((v) => (
                    <option key={v.id} value={v.id} disabled={!ready[v.id]}>
                      {t(v.name)}
                      {!ready[v.id] ? ` · ${t("not available")}` : ""}
                    </option>
                  ))}
                </select>
                <button type="button" onClick={listen} disabled={sample.state === "loading"} className="shrink-0 rounded-lg border border-line px-3 py-1.5 text-sm hover:border-accent disabled:opacity-50">
                  {sample.state === "loading" ? t("Preparing…") : sample.state === "playing" ? t("Playing…") : t("Listen")}
                </button>
              </div>
              <p className="mt-1 text-xs text-soft">{t(VOICES.find((v) => v.id === voice)?.note ?? "")}</p>
              {sample.note && <p className="mt-1 text-xs text-amber-600">{sample.note}</p>}
            </>
          )}
        </>
      )}

      <ComponentPanel comp={component.comp} problem={component.problem} onDownload={download} onRefresh={() => void component.refresh()} />

      {(failed || error) && (
        <p role="alert" className="mt-3 rounded-lg border border-red-300/60 bg-red-50 px-3 py-2 text-xs text-red-700 dark:bg-red-950/30 dark:text-red-300">
          {error || failed?.error}
        </p>
      )}
    </div>
  );

  return (
    <div role="dialog" aria-modal="true" aria-label={t("Research short film")} className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4" onClick={onClose}>
      <div className="max-h-full w-full max-w-xl overflow-y-auto rounded-2xl border border-line bg-panel shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-line px-5 py-3">
          <h2 className="font-serif text-lg font-semibold">{t("Research short film")}</h2>
          <button type="button" onClick={onClose} aria-label={t("Close")} className="rounded-md px-2 text-lg leading-none text-soft hover:text-ink">
            ×
          </button>
        </div>
        {body}
        <div className="flex items-center justify-between gap-3 border-t border-line px-5 py-3">
          {running ? (
            <>
              <p className="min-w-0 text-xs text-soft">{t("It is made in the background. You can close this and keep working.")}</p>
              <div className="flex shrink-0 gap-2">
                <button type="button" onClick={() => stop(running)} className="rounded-lg border border-line px-3 py-1.5 text-sm hover:border-accent">
                  {t("Cancel")}
                </button>
                <button type="button" onClick={onClose} className="rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-on-accent hover:opacity-90">
                  {t("Run in background")}
                </button>
              </div>
            </>
          ) : done && !again && !failed ? (
            <p className="min-w-0 text-xs text-soft">{t("Making another film uses your tokens.")}</p>
          ) : (
            <>
              <p className="min-w-0 text-xs text-soft">{t("Making a film uses your tokens. How good it is depends on the model you chose.")}</p>
              <button type="button" onClick={start} disabled={!canStart} className="shrink-0 rounded-lg bg-accent px-4 py-1.5 text-sm font-medium text-on-accent hover:opacity-90 disabled:opacity-50">
                {t("Start making it")}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/** The film component: what a film needs besides the app. Installed: a line saying so, with the way to remove it. Not installed: what it is, how big, and the button to download it, with
 *  the progress and a way to stop. Cannot be installed: why. */
function ComponentPanel({ comp, problem, onDownload, onRefresh }: { comp: FilmComponent | null; problem: string; onDownload: () => void; onRefresh: () => void }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  if (!comp) return problem ? <p className="mt-4 text-xs text-warn">{problem}</p> : null;
  const action = componentAction(comp);
  const box = "mt-4 rounded-lg border border-line bg-card px-3 py-2.5 text-xs";
  if (action === "ready") {
    return (
      <p className="mt-4 flex flex-wrap items-center gap-x-2 text-xs text-soft">
        <span>{t("Film component installed ({size}).", { size: megabytes(comp.size) })}</span>
        <button
          type="button"
          disabled={busy}
          onClick={async () => {
            if (!window.confirm(t("Remove the film component? It frees {size}. You can download it again later; the films already made stay.", { size: megabytes(comp.size) }))) return;
            setBusy(true);
            await removeFilmComponent().catch(() => undefined);
            setBusy(false);
            onRefresh();
          }}
          className="underline hover:text-ink disabled:opacity-50"
        >
          {t("Remove")}
        </button>
      </p>
    );
  }
  if (action === "installing") {
    return (
      <div className={box} role="status">
        <p className="font-medium text-ink">{t("Downloading the film component…")}</p>
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(installShare(comp.job) * 100)}>
          <div className="h-full rounded-full bg-accent transition-all duration-500" style={{ width: `${Math.round(installShare(comp.job) * 100)}%` }} />
        </div>
        <p className="mt-1.5 truncate text-soft">{comp.job.message}</p>
        <button
          type="button"
          onClick={async () => {
            await cancelFilmComponentInstall().catch(() => undefined);
            onRefresh();
          }}
          className="mt-2 rounded-md border border-line px-2.5 py-1 hover:border-accent"
        >
          {t("Cancel")}
        </button>
      </div>
    );
  }
  if (action === "unsupported") return <p className={`${box} text-warn`}>{t("The narration voice of the film maker is not available for this computer.")}</p>;
  if (action === "no-node") {
    return (
      <p className={`${box} text-warn`}>
        {comp.node ? t("Making a film needs Node.js {needed} or newer; this computer has {have}. Install a newer one from nodejs.org, then try again.", { needed: comp.node_needed, have: comp.node }) : t("Making a film needs Node.js {needed} or newer, and it is not installed. Install it from nodejs.org, then try again.", { needed: comp.node_needed })}
      </p>
    );
  }
  return (
    <div className={box}>
      <p className="font-medium text-ink">{t("One download before the first film")}</p>
      <p className="mt-1 leading-relaxed text-soft">{t("The film maker's libraries and its English narration voice are not part of the app, so that the app stays small. They are downloaded once (about {size}) and kept on this computer.", { size: megabytes(comp.download_bytes + 40 * 1024 * 1024) })}</p>
      {comp.job.state === "failed" && comp.job.error && <p className="mt-1.5 text-warn">{comp.job.error}</p>}
      {comp.job.state === "cancelled" && <p className="mt-1.5 text-soft">{comp.job.message}</p>}
      <button type="button" onClick={onDownload} className="mt-2 rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-on-accent hover:opacity-90">
        {comp.job.state === "failed" || comp.job.state === "cancelled" ? t("Try the download again") : t("Download the film component")}
      </button>
    </div>
  );
}

function Progress({ job }: { job: FilmJob }) {
  const { t } = useI18n();
  return (
    <div className="p-5">
      <p role="status" className="text-base font-medium">
        {t("Making the research film… step {n} of {total}", { n: job.step, total: job.steps })}
        <span className="ml-2 text-sm font-normal text-soft">{t("{s} s elapsed", { s: elapsedText(job.elapsed) })}</span>
      </p>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progressShare(job) * 100)}>
        <div className="h-full rounded-full bg-accent transition-all duration-500" style={{ width: `${Math.round(progressShare(job) * 100)}%` }} />
      </div>
      <ol className="mt-4 space-y-1.5 text-sm">
        {STEP_NAMES.map((name, i) => {
          const n = i + 1;
          const state = n < job.step ? "done" : n === job.step ? "now" : "next";
          return (
            <li key={name} className={state === "next" ? "text-soft" : state === "now" ? "font-medium text-ink" : "text-ink"}>
              <span aria-hidden="true" className="mr-2 inline-block w-4 text-center">
                {state === "done" ? "✓" : state === "now" ? "›" : "·"}
              </span>
              {t(name)}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Player({ job, onAgain, onDelete }: { job: FilmJob; onAgain: () => void; onDelete: () => void }) {
  const { t } = useI18n();
  return (
    <div className="p-5">
      {/* The page is sandboxed by the server's own header (Content-Security-Policy: sandbox allow-scripts: its script cannot reach this app), so the frame needs no sandbox attribute; an attribute makes some embedded browsers refuse to load it. */}
      <iframe key={job.id} src={filmUrl(job.id, "player")} allow="autoplay" title={job.title || t("Research short film")} className="aspect-video w-full rounded-lg border border-line bg-black" />
      <p className="mt-2 text-sm font-medium">{job.title}</p>
      <p className="text-xs text-soft">
        {t(job.kind === "replay" ? "Operation replay" : "Research explainer")} · {Math.round(job.seconds)} s · {job.language === "zh" ? t("Chinese") : t("English")} · {t(job.variant === "standard" ? "Standard (Open-Science)" : "Adapted to this app")}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <a href={filmUrl(job.id, "player", true)} download className="rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-on-accent hover:opacity-90" title={t("One file that plays by itself in any browser, with its voice. Send it to anyone.")}>
          {t("Download the film (HTML file)")}
        </a>
        <a href={filmUrl(job.id, "sources", true)} download className="rounded-lg border border-line px-3 py-1.5 text-sm hover:border-accent">
          {t("Source files")}
        </a>
        <button type="button" onClick={onAgain} className="rounded-lg border border-line px-3 py-1.5 text-sm hover:border-accent">
          {t("Make another")}
        </button>
        <button type="button" onClick={onDelete} className="rounded-lg border border-line px-3 py-1.5 text-sm text-soft hover:border-red-400 hover:text-red-600">
          {t("Delete")}
        </button>
      </div>
    </div>
  );
}

function ExplainArt() {
  return (
    <svg width="140" height="64" viewBox="0 0 140 64" aria-hidden="true">
      <rect x="6" y="30" width="14" height="28" rx="2" className="fill-accent/25" />
      <rect x="26" y="18" width="14" height="40" rx="2" className="fill-accent/50" />
      <rect x="46" y="6" width="14" height="52" rx="2" className="fill-accent/80" />
      <rect x="74" y="12" width="56" height="7" rx="3.5" className="fill-accent/70" />
      <rect x="74" y="28" width="46" height="6" rx="3" className="fill-line" />
      <rect x="74" y="42" width="52" height="6" rx="3" className="fill-line" />
      <path d="M4 60h60" className="stroke-line" strokeWidth="1.5" />
    </svg>
  );
}

function ReplayArt() {
  return (
    <svg width="140" height="64" viewBox="0 0 140 64" aria-hidden="true">
      <rect x="10" y="6" width="14" height="14" rx="3" className="fill-none stroke-accent" strokeWidth="1.8" />
      <rect x="32" y="9" width="96" height="8" rx="4" className="fill-line" />
      <path d="M12 30l5 4-5 4" className="fill-none stroke-accent" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="32" y="31" width="80" height="8" rx="4" className="fill-line" />
      <rect x="10" y="46" width="14" height="14" rx="3" className="fill-none stroke-accent" strokeWidth="1.8" />
      <rect x="32" y="49" width="64" height="8" rx="4" className="fill-line" />
    </svg>
  );
}
