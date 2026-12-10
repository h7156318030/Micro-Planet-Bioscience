"use client";

import { useEffect, useState } from "react";
import { getVoice, putVoice, speakVoice, type VoiceRole, type VoiceView } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, btnPrimary, btnSecondary, inputCls, panel } from "@/components/settings/ui";
import { VoicePackCard } from "@/components/settings/voice-pack-card";
import { LiveSettings } from "@/components/settings/live-settings";
import { ComponentsCard } from "@/components/settings/components-card";
import { OptionalCard } from "@/components/settings/optional-card";

const SAMPLE = "这是这个声音角色的试听。";
type Msg = { ok: boolean; text: string } | null;
type Patch = Parameters<typeof putVoice>[0];

/**
 * Voice: who speaks the proactive agent's replies and who hears the speech (the browser's own voices, or an OpenAI-compatible audio API),
 * the API address, key and models, and the voice roles the agent can speak in. A role is a voice with a speed and a style; the chat's
 * voice-role picker chooses between them. Each change is saved at once, except the roles, which are saved as a set.
 */
export function VoiceSection() {
  const { t } = useI18n();
  const [v, setV] = useState<VoiceView | null>(null);
  const [roles, setRoles] = useState<VoiceRole[]>([]);
  const [key, setKey] = useState("");
  const [base, setBase] = useState("");
  const [msg, setMsg] = useState<Msg>(null);

  useEffect(() => {
    getVoice()
      .then((x) => {
        setV(x);
        setRoles(x.roles);
        setBase(x.api_base);
      })
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) }));
  }, []);

  const save = async (patch: Patch, okText?: string) => {
    setMsg(null);
    try {
      const x = await putVoice(patch);
      setV(x);
      setRoles(x.roles);
      setBase(x.api_base);
      if (okText) setMsg({ ok: true, text: okText });
      return true;
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
      return false;
    }
  };

  const preview = async (role: VoiceRole) => {
    setMsg(null);
    try {
      const audio = new Audio(URL.createObjectURL(await speakVoice(SAMPLE, role.id)));
      await audio.play();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };

  // A sample in the voice the settings choose (the Edge voice when it is chosen), read by the server.
  const listenSample = async () => {
    setMsg(null);
    try {
      const audio = new Audio(URL.createObjectURL(await speakVoice(SAMPLE)));
      await audio.play();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };

  if (!v) return <p className="p-4 text-sm text-soft">{msg?.text ?? t("Loading…")}</p>;
  const apiOn = v.output === "api" || v.input === "api";
  const liveVoices = v.live_providers.find((p) => p.id === v.live_provider)?.voices ?? v.voices;

  return (
    <div className="space-y-6">
      <Card
        title={t("Live voice conversation")}
        hint={t("Talk with the proactive agent as with a voice assistant: it hears you, answers in speech, stops when you speak over it, and hands project work to the agent. The key is kept encrypted on this computer.")}
      >
        <LiveSettings v={v} onSave={save} />
      </Card>

      <Card
        title={t("Offline speech recognition")}
        hint={t("Voice chat, voice messages and WeChat voice messages need to hear you. This pack does it on this computer, with no key and no network. It is optional: nothing is downloaded until you install it.")}
      >
        <VoicePackCard
          compact
          hideTitle
          onChange={() =>
            void getVoice()
              .then((x) => setV(x))
              .catch(() => undefined)
          }
        />
      </Card>

      <Card
        title={t("Components and offline deployment")}
        hint={t("Everything the app downloads on request (speech recognition, the film narration voice, data lake datasets, R packages): where it is, how big it is, and how to put it on another computer.")}
      >
        <ComponentsCard />
      </Card>

      <Card
        title={t("Optional packages and programs")}
        hint={t("What the open-source Biomni installs with conda and shell scripts, offered here as a list for you to choose from. Nothing is installed without your confirmation.")}
      >
        <OptionalCard />
      </Card>

      <Card
        title={t("Where the voice comes from")}
        hint={t("Doubao voices (the ones the live voice speaks with, using its Volcengine key) or Microsoft's natural voices (no key) read the replies over the network. The system voice is the one Windows has (no network, but mechanical). The browser's own voices and an audio API are the other choices. Speech is heard by the offline pack, the browser, or an audio API.")}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="space-y-1 text-sm">
            <span className="text-xs text-soft">{t("Replies are spoken by")}</span>
            <select value={v.output} onChange={(e) => void save({ output: e.target.value as VoiceView["output"] })} className={inputCls}>
              <option value="volc">{t("Doubao voices (Volcengine, the same as the live voice)")}</option>
              <option value="edge">{t("Microsoft's natural voices (online, no key)")}</option>
              <option value="system">{t("The system voice (Windows)")}</option>
              <option value="browser">{t("The browser")}</option>
              <option value="api">{t("Audio API (voice roles)")}</option>
            </select>
          </label>
          <label className="space-y-1 text-sm">
            <span className="text-xs text-soft">{t("Speech is heard by")}</span>
            <select value={v.input} onChange={(e) => void save({ input: e.target.value as VoiceView["input"] })} className={inputCls}>
              <option value="local">{t("The offline pack on this computer")}</option>
              <option value="browser">{t("The browser")}</option>
              <option value="api">{t("Audio API (transcription)")}</option>
            </select>
          </label>
        </div>
        {(v.output === "edge" || v.output === "volc") && (
          <div className="mt-3 flex flex-wrap items-end gap-2">
            <label className="min-w-0 flex-1 space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Voice")}</span>
              {v.output === "volc" ? (
                <select value={v.volc_voice} onChange={(e) => void save({ volc_voice: e.target.value }, t("Saved."))} className={inputCls}>
                  {(v.volc_voices ?? []).map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      {ev.label}
                    </option>
                  ))}
                </select>
              ) : (
                <select value={v.edge_voice} onChange={(e) => void save({ edge_voice: e.target.value }, t("Saved."))} className={inputCls}>
                  {(v.edge_voices ?? []).map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      {ev.label}
                    </option>
                  ))}
                </select>
              )}
            </label>
            <button type="button" onClick={() => void listenSample()} className={btnSecondary}>
              {t("Listen")}
            </button>
          </div>
        )}
        {v.output === "volc" && !v.live_keys_set?.volc && (
          <p className="mt-2 text-xs text-warn">{t("The Doubao voice uses the Volcengine key of the live voice card above. Until it is added, the Edge voice reads.")}</p>
        )}
        {msg && (
          <p role="status" className={`mt-3 rounded-lg border p-3 text-sm ${msg.ok ? "border-accent/50 text-accent" : "border-warn/50 text-warn"}`}>
            {msg.text}
          </p>
        )}
      </Card>

      {apiOn && (
        <Card title={t("Audio API")} hint={t("An OpenAI-compatible service: its address, your key, and the models for speaking and for hearing. The key is kept encrypted on this computer.")}>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-sm sm:col-span-2">
              <span className="text-xs text-soft">{t("API address")}</span>
              <div className="flex gap-2">
                <input value={base} onChange={(e) => setBase(e.target.value)} className={`${inputCls} min-w-0 flex-1`} />
                <button type="button" onClick={() => void save({ api_base: base }, t("Saved."))} disabled={base === v.api_base} className={btnPrimary}>
                  {t("Save")}
                </button>
              </div>
            </label>
            <label className="space-y-1 text-sm sm:col-span-2">
              <span className="text-xs text-soft">
                {t("API key")} {v.api_key_set ? `· ${t("Saved")} ${v.api_key_hint}` : `· ${t("Not set up yet")}`}
              </span>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  placeholder={v.api_key_set ? t("Enter a new key to replace it") : t("Paste the key")}
                  autoComplete="off"
                  className={`${inputCls} min-w-0 flex-1`}
                />
                <button
                  type="button"
                  onClick={async () => {
                    if (await save({ api_key: key.trim() }, t("Saved."))) setKey("");
                  }}
                  disabled={!key.trim()}
                  className={btnPrimary}
                >
                  {t("Save")}
                </button>
              </div>
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Speaking model")}</span>
              <select value={v.tts_model} onChange={(e) => void save({ tts_model: e.target.value })} className={inputCls}>
                {[...new Set([v.tts_model, ...v.tts_models])].map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Hearing model")}</span>
              <select value={v.stt_model} onChange={(e) => void save({ stt_model: e.target.value })} className={inputCls}>
                {[...new Set([v.stt_model, ...v.stt_models])].map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </Card>
      )}

      <Card title={t("Voice roles")} hint={t("A role is a voice with its speed and a style. The style tells the speaking model how to sound (the gpt-4o speech models take it). Choose the role for the chat in the voice-role picker next to the send button.")}>
        <div className="space-y-3">
          {roles.map((r, i) => (
            <div key={r.id} className={`${panel} space-y-2`}>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  value={r.name}
                  onChange={(e) => setRoles(roles.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
                  aria-label={t("Role name")}
                  className={`${inputCls} min-w-0 flex-1`}
                />
                <input type="radio" name="voice-default" checked={v.role === r.id} onChange={() => void save({ role: r.id }, t("Saved."))} aria-label={t("Default role")} />
                <span className="text-xs text-soft">{t("Default role")}</span>
              </div>
              <div className="grid gap-2 sm:grid-cols-3">
                <label className="space-y-1 text-xs text-soft">
                  {t("Voice")}
                  <select
                    value={r.voice}
                    onChange={(e) => setRoles(roles.map((x, j) => (j === i ? { ...x, voice: e.target.value } : x)))}
                    className={`${inputCls} w-full`}
                  >
                    {[...new Set([r.voice, ...liveVoices])].map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1 text-xs text-soft">
                  {t("Speed")} · {r.speed.toFixed(2)}×
                  <input
                    type="range"
                    min={0.5}
                    max={2}
                    step={0.05}
                    value={r.speed}
                    onChange={(e) => setRoles(roles.map((x, j) => (j === i ? { ...x, speed: Number(e.target.value) } : x)))}
                    className="w-full"
                  />
                </label>
                <div className="flex items-end gap-2">
                  <button type="button" onClick={() => void preview(r)} className={btnSecondary}>
                    {t("Listen")}
                  </button>
                  {roles.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setRoles(roles.filter((_, j) => j !== i))}
                      className={btnSecondary}
                    >
                      {t("Remove")}
                    </button>
                  )}
                </div>
              </div>
              <label className="space-y-1 text-xs text-soft">
                {t("Style")}
                <textarea
                  value={r.style}
                  rows={2}
                  onChange={(e) => setRoles(roles.map((x, j) => (j === i ? { ...x, style: e.target.value } : x)))}
                  className={`${inputCls} w-full`}
                />
              </label>
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={roles.length >= 12}
              onClick={() =>
                setRoles([...roles, { id: `role-${Date.now().toString(36)}`, name: t("New role"), voice: "alloy", speed: 1, style: "" }])
              }
              className={btnSecondary}
            >
              {t("Add a role")}
            </button>
            <button type="button" onClick={() => void save({ roles }, t("Saved."))} className={btnPrimary}>
              {t("Save the roles")}
            </button>
          </div>
          <p className="text-xs text-soft">{t("Listen plays a sample with the saved settings: save the roles first.")}</p>
        </div>
      </Card>
    </div>
  );
}
