"use client";

import { useEffect, useRef } from "react";
import { apiBase } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

// The live voice conversation (ChatGPT / Grok voice style). The microphone is streamed as 24 kHz PCM16 over a WebSocket to this computer,
// which relays it to the provider; the provider's speech comes back the same way and is played as it arrives. Speaking while the agent is
// talking stops its speech at once (the provider notices the new voice; the playback is cut here too). The conversation is written into the
// chat thread on the server, so the chat shows what was said. This component draws nothing: the voice icon in the chat window shows its state.

const RATE = 24000;
const BATCH_S = 0.1; // microphone audio is sent in pieces of this many seconds

// The echo gate: the microphone passes while the agent plays only above GATE_RATIO of the played level plus GATE_FLOOR, and stays open for
// GATE_HANG_MS after the last loud moment, so that the words of the researcher are not cut up.
const GATE_RATIO = 0.25;
const GATE_FLOOR = 0.015;
const GATE_HANG_MS = 500;

function rms(f: Float32Array): number {
  let s = 0;
  for (let i = 0; i < f.length; i++) s += f[i] * f[i];
  return Math.sqrt(s / Math.max(1, f.length));
}

const WORKLET = `class BiomniCapture extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch && ch.length) this.port.postMessage(ch.slice(0));
    return true;
  }
}
registerProcessor("biomni-capture", BiomniCapture);`;

export type Phase = "connecting" | "listening" | "hearing" | "thinking" | "speaking" | "working" | "ended" | "error";
type Ev = { type: string; [k: string]: unknown };

function toBase64(bytes: Uint8Array): string {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

function fromBase64(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function floatToPcm16(f: Float32Array): Uint8Array {
  const out = new Uint8Array(f.length * 2);
  const dv = new DataView(out.buffer);
  for (let i = 0; i < f.length; i++) {
    const s = Math.max(-1, Math.min(1, f[i]));
    dv.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return out;
}

/**
 * The live voice session. It opens when mounted and closes when unmounted; it draws nothing. `onStatus` receives each change of phase
 * (with the error text when the phase is "error"), and `onChanged` is called when a line of the conversation is saved to the chat.
 */
export function LiveVoice({ projectId, threadId, onChanged, onStatus }: { projectId: string; threadId: string; onChanged: () => void; onStatus: (phase: Phase, error?: string) => void }) {
  const { t } = useI18n();
  const phaseRef = useRef<Phase>("connecting");
  const noteRef = useRef<string | null>(null);
  const onChangedRef = useRef(onChanged);
  const onStatusRef = useRef(onStatus);
  const wsRef = useRef<WebSocket | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const playRef = useRef<{ next: number; sources: AudioBufferSourceNode[] }>({ next: 0, sources: [] });
  const endedRef = useRef(false);
  const mutedRef = useRef(false);
  const outRef = useRef<GainNode | null>(null); // everything played goes through here, so that its level can be measured (the echo gate)
  const levelRef = useRef<AnalyserNode | null>(null);
  const passUntil = useRef(0); // the microphone is let through until this time (ms): the researcher is talking over the agent

  useEffect(() => {
    onChangedRef.current = onChanged;
    onStatusRef.current = onStatus;
  });

  const setPhase = (p: Phase) => {
    if (phaseRef.current === p) return;
    phaseRef.current = p;
    onStatusRef.current(p, p === "error" ? noteRef.current ?? undefined : undefined);
  };

  const stopPlayback = () => {
    for (const s of playRef.current.sources) {
      try {
        s.stop();
      } catch {
        // already stopped
      }
    }
    playRef.current = { next: 0, sources: [] };
  };

  const playPcm = (bytes: Uint8Array) => {
    const ctx = ctxRef.current;
    if (!ctx || bytes.length < 2) return;
    const n = bytes.length >> 1;
    const f = new Float32Array(n);
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    for (let i = 0; i < n; i++) f[i] = dv.getInt16(i * 2, true) / 0x8000;
    const buf = ctx.createBuffer(1, n, RATE);
    buf.copyToChannel(f, 0);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.connect(outRef.current ?? ctx.destination);
    const startAt = Math.max(ctx.currentTime + 0.02, playRef.current.next);
    src.start(startAt);
    playRef.current.next = startAt + buf.duration;
    playRef.current.sources.push(src);
    src.onended = () => {
      playRef.current.sources = playRef.current.sources.filter((s) => s !== src);
    };
  };

  const teardown = () => {
    if (endedRef.current) return;
    endedRef.current = true;
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "biomni.close" }));
    try {
      ws?.close();
    } catch {
      // closing is best effort
    }
    stopPlayback();
    streamRef.current?.getTracks().forEach((tr) => tr.stop());
    void ctxRef.current?.close().catch(() => undefined);
    wsRef.current = null;
    ctxRef.current = null;
    streamRef.current = null;
  };

  const handle = (ev: Ev) => {
    switch (ev.type) {
      case "biomni.ready":
        setPhase("listening");
        break;
      case "input_audio_buffer.speech_started":
      case "conversation.item.input_audio_transcription.started": // the duplex service's name for the same moment
        // The researcher spoke over the agent: what is playing stops at once (the service has stopped its own speech; the audio it had already
        // sent would go on playing otherwise) and the agent listens.
        stopPlayback();
        setPhase("hearing");
        break;
      case "input_audio_buffer.speech_stopped":
        setPhase("thinking");
        break;
      case "conversation.item.input_audio_transcription.completed":
        if (String(ev.transcript ?? "").trim()) onChangedRef.current();
        break;
      case "response.output_audio.delta":
        playPcm(fromBase64(String(ev.delta ?? "")));
        setPhase("speaking");
        break;
      case "response.output_audio_transcript.delta":
        setPhase("speaking");
        break;
      case "response.output_audio_transcript.done":
        if (String(ev.transcript ?? "").trim()) onChangedRef.current();
        break;
      case "response.done":
        if (phaseRef.current !== "working") setPhase("listening");
        break;
      case "biomni.tool": {
        const status = String(ev.status ?? "");
        if (status === "running" || status === "pending") setPhase("working");
        else setPhase("listening");
        break;
      }
      case "biomni.error":
        noteRef.current = String(ev.message ?? t("The live voice stopped."));
        setPhase("error");
        break;
      case "error": {
        // The service reports a problem: it is shown in the chat, so a stalled conversation says why.
        const err = (ev.error as { message?: string } | undefined) ?? {};
        noteRef.current = err.message ?? t("The live voice stopped.");
        setPhase("error");
        break;
      }
      case "biomni.closed":
        setPhase("ended");
        break;
      default:
        break;
    }
  };

  useEffect(() => {
    let cancelled = false;
    const start = async () => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
        if (cancelled) {
          stream.getTracks().forEach((tr) => tr.stop());
          return;
        }
        streamRef.current = stream;
        let ctx: AudioContext;
        try {
          ctx = new AudioContext({ sampleRate: RATE });
        } catch {
          ctx = new AudioContext();
        }
        ctxRef.current = ctx;
        const out = ctx.createGain();
        const level = ctx.createAnalyser();
        level.fftSize = 2048;
        out.connect(level);
        out.connect(ctx.destination);
        outRef.current = out;
        levelRef.current = level;
        const blobUrl = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
        await ctx.audioWorklet.addModule(blobUrl);
        URL.revokeObjectURL(blobUrl);
        const source = ctx.createMediaStreamSource(stream);
        const node = new AudioWorkletNode(ctx, "biomni-capture");
        const silent = ctx.createGain();
        silent.gain.value = 0;
        source.connect(node);
        node.connect(silent);
        silent.connect(ctx.destination);
        let pending: Float32Array[] = [];
        let count = 0;
        node.port.onmessage = (e: MessageEvent<Float32Array>) => {
          if (mutedRef.current) return;
          pending.push(e.data);
          count += e.data.length;
          if (count < ctx.sampleRate * BATCH_S) return;
          const all = new Float32Array(count);
          let o = 0;
          for (const c of pending) {
            all.set(c, o);
            o += c.length;
          }
          pending = [];
          count = 0;
          let sendAudio = all;
          // The echo gate: while the agent's own voice is playing, the microphone is let through only when it is louder than the echo of that
          // voice could be (the researcher is talking); otherwise silence is sent, so that the service never hears the agent as the researcher.
          // The browser's echo cancellation is on too; this catches what it leaves, on speakers.
          const level = levelRef.current;
          if (level && playRef.current.sources.length > 0) {
            const probe = new Float32Array(level.fftSize);
            level.getFloatTimeDomainData(probe);
            const now = performance.now();
            if (rms(all) > rms(probe) * GATE_RATIO + GATE_FLOOR) passUntil.current = now + GATE_HANG_MS;
            if (now > passUntil.current) sendAudio = new Float32Array(all.length);
          }
          const ws = wsRef.current;
          if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "input_audio_buffer.append", audio: toBase64(floatToPcm16(sendAudio)) }));
        };
        const base = apiBase().replace(/^http/, "ws");
        const url = `${base}/api/voice/live?project_id=${encodeURIComponent(projectId)}&thread_id=${encodeURIComponent(threadId)}`;
        const ws = new WebSocket(url);
        wsRef.current = ws;
        ws.onmessage = (m) => {
          try {
            handle(JSON.parse(String(m.data)) as Ev);
          } catch {
            // a frame that is not JSON is ignored
          }
        };
        ws.onclose = () => {
          if (!endedRef.current && phaseRef.current !== "error") setPhase("ended");
          onChangedRef.current();
        };
        ws.onerror = () => {
          noteRef.current = t("Could not reach the live voice. Check the key in Settings → Voice.");
        };
      } catch (e) {
        noteRef.current = e instanceof Error ? e.message : String(e);
        setPhase("error");
      }
    };
    void start();
    return () => {
      cancelled = true;
      teardown();
    };
    // the session starts once, when it is mounted, and ends when it is unmounted
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return null;
}
