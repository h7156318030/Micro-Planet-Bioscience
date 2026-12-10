import { speakVoice, type VoiceView } from "@/lib/api";

/**
 * The browser's side of voice: reading replies aloud, and listening with the microphone.
 *
 * Speaker: reads text with the voice the settings choose (the system voice or the audio API through the server, or the browser's own voice),
 * and can be stopped at once, which is how a researcher talks over the agent.
 * Listener: records the microphone and decides by itself where an utterance ends, from the silence after speech measured against the noise of
 * the room, so it needs no cloud service. Each utterance comes out as one audio file for the server to turn into words.
 */

export class Speaker {
  speaking = false;
  private audio: HTMLAudioElement | null = null;
  private url: string | null = null;
  private generation = 0; // a stop makes every read still waiting for its audio give up
  private settle: (() => void) | null = null; // ends the wait of the read in progress when it is stopped, so nothing waits on it forever

  constructor(private voice: () => VoiceView | null) {}

  /** Reads the text; resolves when it has been read or stopped. A voice that cannot be used falls back to the browser's own voice. */
  async speak(text: string): Promise<void> {
    const said = text.trim();
    if (!said) return;
    this.stop();
    const mine = ++this.generation;
    this.speaking = true;
    try {
      const cfg = this.voice();
      if (cfg && cfg.output !== "browser") {
        try {
          const blob = await speakVoice(said.slice(0, 1500));
          if (mine !== this.generation) return;
          await this.play(URL.createObjectURL(blob), mine);
          return;
        } catch {
          if (mine !== this.generation) return;
          // the server voice is not available now: the browser's voice reads it instead
        }
      }
      await this.browserSpeak(said, mine);
    } finally {
      if (mine === this.generation) this.speaking = false;
    }
  }

  stop(): void {
    this.generation++;
    this.speaking = false;
    const settle = this.settle;
    this.settle = null;
    settle?.(); // the read that was waiting is over; the caller (the voice chat's queue) goes on
    if (this.audio) {
      this.audio.onended = null;
      this.audio.onerror = null;
      this.audio.pause();
      this.audio = null;
    }
    if (this.url) {
      URL.revokeObjectURL(this.url);
      this.url = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
  }

  private play(url: string, mine: number): Promise<void> {
    return new Promise((resolve, reject) => {
      const a = new Audio(url);
      this.audio = a;
      this.url = url;
      this.settle = () => resolve();
      const done = () => {
        this.settle = null;
        if (this.audio === a) this.audio = null;
        URL.revokeObjectURL(url);
        if (this.url === url) this.url = null;
      };
      a.onended = () => {
        done();
        resolve();
      };
      a.onerror = () => {
        done();
        reject(new Error("The audio could not be played."));
      };
      a.play().catch((e) => {
        done();
        if (mine === this.generation) reject(e);
        else resolve();
      });
    });
  }

  private browserSpeak(text: string, mine: number): Promise<void> {
    return new Promise((resolve) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window) || mine !== this.generation) {
        resolve();
        return;
      }
      const u = new SpeechSynthesisUtterance(text.slice(0, 1500));
      u.lang = document.documentElement.lang || "zh-CN";
      u.onend = () => resolve();
      u.onerror = () => resolve();
      this.settle = () => resolve();
      window.speechSynthesis.speak(u);
    });
  }
}

export type ListenerOptions = {
  /** How long a pause ends an utterance (ms). */
  silenceMs?: number;
  /** An utterance is cut at this length (ms). */
  maxMs?: number;
  /** Speech shorter than this is a cough, not words (ms). */
  minSpeechMs?: number;
  /** Called with the microphone level (0 to 1) about twenty times a second. */
  onLevel?: (level: number) => void;
  /** Called when speech begins and when it stops (a pause that has not ended the utterance yet counts as speech). */
  onVoice?: (speaking: boolean) => void;
  /** Called with one utterance as an audio file. */
  onUtterance: (audio: Blob) => void;
  onError?: (message: string) => void;
};

const FRAME_MS = 50;
const MIN_FLOOR_DB = -62;
const MARGIN_DB = 14; // speech is this far above the noise of the room

export class Listener {
  /** Extra decibels speech must rise above the noise: raised while the agent speaks, so that its own voice is not heard as the researcher's. */
  bias = 0;
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private recorder: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private timer: ReturnType<typeof setInterval> | null = null;
  private floor = -55;
  private segmentStart = 0;
  private speechStart = 0;
  private lastVoice = 0;
  private heard = false;
  private voiced = 0; // consecutive frames of speech
  private stopped = true;
  private muted = false;

  constructor(private opts: ListenerOptions) {}

  get active(): boolean {
    return !this.stopped;
  }

  async start(): Promise<void> {
    if (!this.stopped) return;
    if (typeof navigator === "undefined" || !navigator.mediaDevices || typeof MediaRecorder === "undefined") {
      throw new Error("This window cannot record from the microphone.");
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch {
      throw new Error("The microphone is not allowed in this window.");
    }
    this.ctx = new AudioContext();
    const source = this.ctx.createMediaStreamSource(this.stream);
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 1024;
    source.connect(this.analyser);
    this.stopped = false;
    this.beginSegment();
    this.timer = setInterval(() => this.frame(), FRAME_MS);
  }

  /** Stops listening and releases the microphone. A recording in progress is dropped. */
  stop(): void {
    this.stopped = true;
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    this.endRecorder(false);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    void this.ctx?.close().catch(() => undefined);
    this.ctx = null;
    this.analyser = null;
    this.opts.onLevel?.(0);
    if (this.voiced > 0 || this.heard) this.opts.onVoice?.(false);
    this.heard = false;
    this.voiced = 0;
  }

  /** While muted the microphone is not heard: the level stays at zero and nothing is recorded as speech. */
  setMuted(muted: boolean): void {
    this.muted = muted;
    if (muted) {
      this.endRecorder(false);
      this.heard = false;
      this.voiced = 0;
      this.opts.onVoice?.(false);
      this.opts.onLevel?.(0);
    } else if (!this.stopped) {
      this.beginSegment();
    }
  }

  /** Ends the utterance now, as if the researcher had stopped talking (the stop button of a voice message). */
  finish(): void {
    if (this.stopped) return;
    this.cut(true);
  }

  private mime(): string | undefined {
    for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"]) {
      if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported?.(m)) return m;
    }
    return undefined;
  }

  private beginSegment(): void {
    if (!this.stream || this.muted) return;
    this.chunks = [];
    const rec = new MediaRecorder(this.stream, this.mime() ? { mimeType: this.mime() } : undefined);
    rec.ondataavailable = (e) => {
      if (e.data.size > 0) this.chunks.push(e.data);
    };
    rec.start(250);
    this.recorder = rec;
    this.segmentStart = Date.now();
    this.heard = false;
    this.voiced = 0;
  }

  /** Stops the recorder. With `deliver` the audio goes out as an utterance and a new segment begins; otherwise it is dropped. */
  private endRecorder(deliver: boolean): void {
    const rec = this.recorder;
    this.recorder = null;
    if (!rec) return;
    const type = rec.mimeType || "audio/webm";
    rec.onstop = () => {
      if (deliver && this.chunks.length) this.opts.onUtterance(new Blob(this.chunks, { type }));
      this.chunks = [];
    };
    try {
      if (rec.state !== "inactive") rec.stop();
    } catch {
      // the recorder was already stopped
    }
  }

  private cut(deliver: boolean): void {
    this.endRecorder(deliver);
    if (this.heard) this.opts.onVoice?.(false);
    this.heard = false;
    this.voiced = 0;
    if (!this.stopped) setTimeout(() => !this.stopped && this.beginSegment(), 30);
  }

  private frame(): void {
    if (this.stopped || !this.analyser || this.muted) return;
    const buf = new Float32Array(this.analyser.fftSize);
    this.analyser.getFloatTimeDomainData(buf);
    let sum = 0;
    for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
    const rms = Math.sqrt(sum / buf.length);
    const db = 20 * Math.log10(rms + 1e-8);
    const now = Date.now();
    const threshold = Math.max(this.floor + MARGIN_DB + this.bias, MIN_FLOOR_DB + MARGIN_DB);
    const loud = db > threshold;
    if (!loud) this.floor = Math.min(-30, Math.max(MIN_FLOOR_DB, this.floor * 0.97 + db * 0.03)); // the room's noise, slowly followed
    this.opts.onLevel?.(Math.max(0, Math.min(1, (db - MIN_FLOOR_DB) / 45)));
    if (loud) {
      this.voiced++;
      this.lastVoice = now;
      if (!this.heard && this.voiced >= 3) {
        this.heard = true;
        this.speechStart = now;
        this.opts.onVoice?.(true);
      }
    } else {
      this.voiced = 0;
    }
    const silenceMs = this.opts.silenceMs ?? 900;
    const length = now - this.segmentStart;
    if (this.heard && now - this.lastVoice >= silenceMs) {
      const spoke = this.lastVoice - this.speechStart;
      this.cut(spoke >= (this.opts.minSpeechMs ?? 350));
    } else if (this.heard && length >= (this.opts.maxMs ?? 60000)) {
      this.cut(true);
    } else if (!this.heard && length >= 10000) {
      this.cut(false); // ten seconds of silence: start a fresh recording so that nothing grows without end
    }
  }
}

/**
 * What is said aloud when a task the agent started has finished: its title and the first sentences of its answer, with code, links and the
 * marks of markdown left out, so that the report can be listened to.
 */
export function spokenReport(answer: string, title = "", max = 220): string {
  const english = typeof document !== "undefined" && document.documentElement.lang === "en";
  const plain = (answer || "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, " ")
    .replace(/[#>*_`~|]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  const sentences = plain.match(/[^。！？.!?]+[。！？.!?]?/g) ?? [];
  let said = "";
  for (const s of sentences) {
    if ((said + s).length > max) break;
    said += s;
  }
  if (!said) said = plain.slice(0, max);
  const head = english ? (title ? `The task "${title}" has finished. ` : "A task has finished. ") : title ? `任务“${title}”完成了。` : "任务完成了。";
  return head + said;
}
