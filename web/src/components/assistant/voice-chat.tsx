"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { VoicePackCard } from "@/components/assistant/voice-pack-card";
import { IconButton } from "@/components/assistant/agent-parts";
import type { Phase as LivePhase } from "@/components/assistant/live-voice";
import { getAssistantThread, sendAssistantMessage, transcribeVoice, type AssistantMessage, type VoiceView } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Listener, Speaker } from "@/lib/voice-io";
import { useSpokenTaskReports } from "@/components/assistant/task-reports";

type Phase = "starting" | "listening" | "hearing" | "working" | "speaking" | "error";
/** The phase of the round icon in the chat window's toolbar (the same icon the cloud live voice uses). */
const ICON: Record<Phase, LivePhase> = { starting: "connecting", listening: "listening", hearing: "hearing", working: "thinking", speaking: "speaking", error: "error" };

type BrowserRecognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
};

function browserRecognition(): (new () => BrowserRecognition) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => BrowserRecognition; webkitSpeechRecognition?: new () => BrowserRecognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/** The agent's reply in a thread once it has been written: the message the turn put in the chat, polled until it stops streaming. */
async function awaitReply(threadId: string, placeholderId: string | null, timeoutMs = 150000): Promise<string> {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    const v = await getAssistantThread("quick", threadId);
    const replies = v.messages.filter((m: AssistantMessage) => m.role === "assistant" && !m.meta?.task);
    const mine = placeholderId ? replies.find((m) => m.id === placeholderId) : replies[replies.length - 1];
    if (mine && !mine.meta?.streaming && mine.text.trim()) return mine.text;
    await new Promise((r) => setTimeout(r, 600));
  }
  return "";
}

/**
 * Voice conversation with the main agent, hands free, inside the main agent's own chat window: it draws nothing of its own (what is said and
 * answered is in the chat, and the round icon in the toolbar shows its state), except a short setup note when hearing is not set up yet. It
 * listens, hears where an utterance ends, has it turned into words, sends it, waits for the reply and reads the reply aloud. The researcher
 * can talk over it: it stops and listens. When a task the agent started finishes, its result is read aloud too.
 */
export function VoiceChat({
  voice,
  threadId,
  focus,
  messages,
  muted,
  onClose,
  onThread,
  onChanged,
  onVoiceChanged,
  onStatus,
}: {
  voice: VoiceView | null;
  threadId: string | null;
  focus: string;
  /** The messages of the chat on screen: a task that finishes in them is reported by voice. */
  messages: AssistantMessage[];
  muted: boolean;
  onClose: () => void;
  onThread: (id: string) => void;
  onChanged: () => void;
  onVoiceChanged: () => void;
  onStatus: (phase: LivePhase, error?: string) => void;
}) {
  const { t } = useI18n();
  const [phase, setPhase] = useState<Phase>("starting");
  const [error, setError] = useState<string | null>(null);
  // The researcher's choice to use the browser's own recognition is kept, so that the offer to install the pack is not made again each time.
  const [browserMode, setBrowserMode] = useState(() => {
    try {
      return localStorage.getItem("voiceBrowserOk") === "1";
    } catch {
      return false;
    }
  });

  const voiceRef = useRef<VoiceView | null>(voice);
  const speaker = useRef<Speaker | null>(null);
  const listener = useRef<Listener | null>(null);
  const thread = useRef<string | null>(threadId);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const alive = useRef(true);
  const turn = useRef(0);

  useEffect(() => {
    voiceRef.current = voice;
  }, [voice]);
  if (speaker.current === null) speaker.current = new Speaker(() => voiceRef.current);

  const serverHearing = voice?.input === "local" || voice?.input === "api";
  const ready = serverHearing || browserMode;
  const language = typeof document !== "undefined" && document.documentElement.lang === "en" ? "en" : "zh";

  // The parent passes new callbacks on every render. They are read from here, so that the listening below is not restarted (and the agent's
  // speech cut off) each time the chat refreshes.
  const latest = useRef({ focus, onChanged, onThread, onStatus });
  useEffect(() => {
    latest.current = { focus, onChanged, onThread, onStatus };
  });

  // The state is shown by the round icon in the toolbar.
  useEffect(() => {
    latest.current.onStatus(ICON[phase], error ?? undefined);
  }, [phase, error]);

  /** One thing the researcher said: it goes to the main agent, its reply is waited for and read aloud. */
  const handle = useCallback(async (words: string, resume: () => void) => {
    const mine = ++turn.current;
    setPhase("working");
    try {
      const view = await sendAssistantMessage("quick", `[语音] ${words}`, thread.current, latest.current.focus);
      if (view.thread && view.thread.id !== thread.current) {
        thread.current = view.thread.id;
        latest.current.onThread(view.thread.id);
      }
      latest.current.onChanged(); // the chat shows what was said at once
      const placeholder = [...view.messages].reverse().find((m) => m.role === "assistant" && m.meta?.streaming)?.id ?? null;
      const reply = placeholder ? await awaitReply(thread.current ?? "", placeholder) : ([...view.messages].reverse().find((m) => m.role === "assistant" && !m.meta?.task)?.text ?? "");
      latest.current.onChanged();
      if (!alive.current || mine !== turn.current) return;
      if (reply) {
        setPhase("speaking");
        if (listener.current) listener.current.bias = 10; // its own voice must not count as the researcher's
        await speaker.current?.speak(reply);
        if (listener.current) listener.current.bias = 0;
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      // Listening goes on even when this reply was overtaken (talking over it): otherwise the microphone is never opened again.
      if (alive.current) {
        if (mine === turn.current) setPhase("listening");
        resume();
      }
    }
  }, []);

  // A task the agent started that finishes while the voice chat is on: the agent's report of it is read aloud, in turn with the rest.
  useSpokenTaskReports(messages, true, (said) => {
    queue.current = queue.current.then(async () => {
      if (!alive.current) return;
      try {
        setPhase("speaking");
        if (listener.current) listener.current.bias = 10;
        await speaker.current?.speak(said);
      } finally {
        if (listener.current) listener.current.bias = 0;
        if (alive.current) setPhase("listening");
      }
    });
  });

  // Hearing through the server: the microphone is listened to continuously; each utterance becomes words.
  useEffect(() => {
    if (!serverHearing) return;
    alive.current = true;
    const l = new Listener({
      silenceMs: voiceRef.current?.live_vad_ms ?? 900,
      onVoice: (speaking) => {
        if (!alive.current) return;
        if (speaking) {
          if (speaker.current?.speaking) {
            speaker.current.stop(); // talked over: it stops and listens
            turn.current++;
          }
          setPhase("hearing");
        } else {
          setPhase((p) => (p === "hearing" ? "listening" : p));
        }
      },
      onUtterance: (audio) => {
        queue.current = queue.current.then(async () => {
          if (!alive.current) return;
          try {
            setPhase("working");
            const words = (await transcribeVoice(audio, language)).trim();
            if (!words) {
              setPhase("listening");
              return;
            }
            await handle(words, () => undefined);
          } catch (e) {
            setError(e instanceof Error ? e.message : String(e));
            setPhase("listening");
          }
        });
      },
      onError: (m) => setError(m),
    });
    listener.current = l;
    l.start()
      .then(() => alive.current && setPhase("listening"))
      .catch((e) => {
        setError(e instanceof Error ? e.message : String(e));
        setPhase("error");
      });
    return () => {
      alive.current = false;
      l.stop();
      listener.current = null;
      speaker.current?.stop();
    };
  }, [serverHearing, handle, language]);

  // Hearing through the browser's own recognition (the fallback): one sentence at a time, never while the agent is speaking.
  useEffect(() => {
    if (!browserMode || serverHearing) return;
    const Ctor = browserRecognition();
    if (!Ctor) {
      setError(t("This window has no speech recognition. Install the offline pack."));
      setPhase("error");
      return;
    }
    alive.current = true;
    let rec: BrowserRecognition | null = null;
    let working = false;
    const listen = () => {
      if (!alive.current || working) return;
      rec = new Ctor();
      rec.lang = document.documentElement.lang === "en" ? "en-US" : "zh-CN";
      rec.continuous = false;
      rec.interimResults = false;
      rec.onresult = (e) => {
        const last = e.results[e.results.length - 1];
        const words = (last?.[0]?.transcript ?? "").trim();
        if (!words || working) return;
        working = true;
        void handle(words, () => {
          working = false;
          listen();
        });
      };
      rec.onerror = (e) => {
        if (e.error && e.error !== "no-speech" && e.error !== "aborted") setError(t("The browser could not hear: {reason}", { reason: e.error }));
      };
      rec.onend = () => {
        if (alive.current && !working) setTimeout(listen, 250);
      };
      try {
        rec.start();
        setPhase("listening");
      } catch {
        // already running
      }
    };
    listen();
    return () => {
      alive.current = false;
      rec?.abort();
      speaker.current?.stop();
    };
  }, [browserMode, serverHearing, handle, t]);

  useEffect(() => {
    listener.current?.setMuted(muted);
  }, [muted]);

  // Not set up for hearing yet: a short note over the bottom of the chat window offers the offline pack, or the browser's recognition for now.
  if (ready) return null;
  return (
    <div className="absolute inset-x-0 bottom-0 z-10 max-h-[75%] space-y-3 overflow-y-auto border-t border-line bg-card p-4 shadow-lg" role="dialog" aria-label={t("Voice chat")}>
      <div className="flex items-start gap-2">
        <p className="min-w-0 flex-1 text-[13px] leading-relaxed text-ink">{t("To talk with the main agent I need to hear you. Install the offline speech recognition, or use the browser's own recognition for now.")}</p>
        <IconButton icon="close" label={t("End voice chat")} onClick={onClose} size={15} />
      </div>
      <VoicePackCard compact onChange={onVoiceChanged} />
      <button
        type="button"
        onClick={() => {
          try {
            localStorage.setItem("voiceBrowserOk", "1");
          } catch {
            // the choice then lasts for this visit only
          }
          setBrowserMode(true);
        }}
        className="w-full rounded-xl border border-line bg-paper px-3 py-2 text-xs text-soft hover:border-accent hover:text-accent"
      >
        {t("Not now: use the browser's recognition")}
      </button>
    </div>
  );
}
