"use client";

import { useEffect, useState } from "react";
import { testLiveVoice, type LiveService, type VoiceView } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Segmented, btnPrimary, btnSecondary, inputCls } from "@/components/settings/ui";

type Patch = Partial<Pick<VoiceView, "live_provider" | "live_model" | "live_vad_ms" | "live_mode" | "live_base" | "live_custom">> & { live_keys?: Record<string, string> };
type Msg = { ok: boolean; text: string } | null;

type ServiceForm = { label: string; url: string; auth: "bearer" | "api-key"; dialect: "ga" | "beta"; models: string; defaultModel: string; voices: string; defaultVoice: string; hearing: string; note: string };
const EMPTY_SERVICE: ServiceForm = { label: "", url: "", auth: "bearer", dialect: "ga", models: "", defaultModel: "", voices: "", defaultVoice: "", hearing: "", note: "" };

/** A service of the researcher's own: its name, its address, how its key is sent, its protocol, its models and voices. */
function slug(): string {
  return `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`.slice(0, 31);
}

/**
 * The live voice conversation's settings: the service and its model (or deployment), its address where it needs one, the key of each service,
 * a test that asks the service whether it accepts the session, the pause that ends a turn, and the services the researcher adds.
 */
export function LiveSettings({ v, onSave }: { v: VoiceView; onSave: (patch: Patch, okText?: string) => Promise<boolean> }) {
  const { t } = useI18n();
  const services = v.live_providers ?? [];
  const provider = services.find((p) => p.id === v.live_provider) ?? services[0];
  const [key, setKey] = useState("");
  const [base, setBase] = useState(v.live_base);
  const [model, setModel] = useState(v.live_model);
  const [pause, setPause] = useState(v.live_vad_ms);
  const [test, setTest] = useState<Msg>(null);
  const [testing, setTesting] = useState(false);
  const [adding, setAdding] = useState(false);
  const [svc, setSvc] = useState<ServiceForm>(EMPTY_SERVICE);
  useEffect(() => {
    setBase(v.live_base);
    setModel(v.live_model);
    setPause(v.live_vad_ms);
    setTest(null);
  }, [v.live_base, v.live_model, v.live_vad_ms, v.live_provider]);
  if (!provider) return null;
  const saved = (text: string) => t(text);
  const ownAddress = provider.url_required || provider.custom;
  const typedModel = provider.models.length === 0 || provider.url_required;
  const keySaved = v.live_keys_set[provider.id];

  const runTest = async () => {
    setTesting(true);
    setTest(null);
    try {
      const r = await testLiveVoice(provider.id);
      setTest({ ok: r.ok, text: r.ok ? t("The service accepted the session.") : r.message });
    } catch (e) {
      setTest({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setTesting(false);
    }
  };

  const addService = async () => {
    const label = svc.label.trim();
    const list = (s: string) => s.split(/[,，\n]/).map((x) => x.trim()).filter(Boolean);
    const models = list(svc.models);
    const voices = list(svc.voices);
    const service: LiveService = {
      id: slug(),
      label,
      url: svc.url.trim(),
      auth: svc.auth,
      dialect: svc.dialect,
      models,
      default_model: svc.defaultModel.trim() || models[0] || "",
      voices,
      default_voice: svc.defaultVoice.trim() || voices[0] || "",
      transcribe: svc.hearing.trim(),
      note: svc.note.trim(),
    };
    if (await onSave({ live_custom: [...(v.live_custom ?? []), service] }, saved("Saved."))) {
      setSvc(EMPTY_SERVICE);
      setAdding(false);
    }
  };

  const removeService = async (id: string) => {
    const rest = (v.live_custom ?? []).filter((c) => c.id !== id);
    const patch: Patch = { live_custom: rest };
    if (v.live_provider === id) patch.live_provider = "openai";
    await onSave(patch, saved("Saved."));
  };

  return (
    <div className="space-y-3">
      <Segmented
        label={t("Voice conversation")}
        value={v.live_mode}
        onChange={(m) => void onSave({ live_mode: m }, saved("Saved."))}
        options={[
          { id: "cloud", label: t("Cloud live voice") },
          { id: "local", label: t("Local voice") },
        ]}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">
          <span className="text-xs text-soft">{t("Voice service")}</span>
          <select value={v.live_provider} onChange={(e) => void onSave({ live_provider: e.target.value, live_model: "", live_base: "" }, saved("Saved."))} className={inputCls}>
            {services.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
                {p.custom ? ` · ${t("your own")}` : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-xs text-soft">{typedModel ? t("Model or deployment name") : t("Model")}</span>
          {typedModel ? (
            <div className="flex gap-2">
              <input
                value={model}
                onChange={(e) => setModel(e.target.value)}
                onBlur={() => model.trim() !== v.live_model && void onSave({ live_model: model.trim() }, saved("Saved."))}
                placeholder={provider.default_model || t("for example, the name of your deployment")}
                className={`${inputCls} min-w-0 flex-1`}
              />
            </div>
          ) : (
            <select value={v.live_model || provider.default_model} onChange={(e) => void onSave({ live_model: e.target.value }, saved("Saved."))} className={inputCls}>
              {[...new Set([v.live_model || provider.default_model, ...provider.models])].map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          )}
        </label>
      </div>

      {provider.note && <p className="text-xs leading-relaxed text-soft">{t(provider.note)}</p>}

      {ownAddress && (
        <label className="block space-y-1 text-sm">
          <span className="text-xs text-soft">
            {t("Service address")} {provider.url ? `· ${t("default")} ${provider.url}` : ""}
          </span>
          <div className="flex gap-2">
            <input
              value={base}
              onChange={(e) => setBase(e.target.value)}
              placeholder={provider.url || "wss://"}
              className={`${inputCls} min-w-0 flex-1`}
            />
            <button type="button" onClick={() => void onSave({ live_base: base.trim() }, saved("Saved."))} disabled={base.trim() === v.live_base} className={btnPrimary}>
              {t("Save")}
            </button>
          </div>
        </label>
      )}

      <label className="block space-y-1 text-sm">
        <span className="text-xs text-soft">
          {t("API key")} · {provider.label} · {keySaved ? `${t("Saved")} ${v.live_key_hints[provider.id]}` : t("Not set up yet")}
          {provider.auth === "api-key" ? ` · ${t("sent as an api-key header")}` : ""}
        </span>
        <div className="flex gap-2">
          <input
            type="password"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder={keySaved ? t("Enter a new key to replace it") : t("Paste the key")}
            autoComplete="off"
            className={`${inputCls} min-w-0 flex-1`}
          />
          <button
            type="button"
            onClick={async () => {
              if (await onSave({ live_keys: { [provider.id]: key.trim() } }, saved("Saved."))) setKey("");
            }}
            disabled={!key.trim()}
            className={btnPrimary}
          >
            {t("Save")}
          </button>
        </div>
      </label>

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={runTest} disabled={testing || !keySaved} className={btnSecondary}>
          {testing ? t("Testing…") : t("Test connection")}
        </button>
        {!keySaved && <span className="text-xs text-soft">{t("Save the key first.")}</span>}
        {test && <span role="status" className={`text-sm ${test.ok ? "text-accent" : "text-warn"}`}>{test.text}</span>}
      </div>

      <label className="block space-y-1 text-sm">
        <span className="text-xs text-soft">
          {t("Pause before the turn ends")} · {pause} ms
        </span>
        <input
          type="range"
          min={200}
          max={2000}
          step={50}
          value={pause}
          onChange={(e) => setPause(Number(e.target.value))}
          onMouseUp={() => void onSave({ live_vad_ms: pause }, saved("Saved."))}
          onKeyUp={() => void onSave({ live_vad_ms: pause }, saved("Saved."))}
          onTouchEnd={() => void onSave({ live_vad_ms: pause }, saved("Saved."))}
          className="w-full"
        />
      </label>

      <div className="space-y-2 border-t border-line pt-3">
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm font-medium">{t("Services of your own")}</p>
          <button type="button" onClick={() => setAdding((x) => !x)} className={btnSecondary} aria-expanded={adding}>
            {adding ? t("Cancel") : t("Add a service")}
          </button>
        </div>
        <p className="text-xs leading-relaxed text-soft">
          {t("Any service that speaks the OpenAI Realtime protocol (or its older event names) can be added here: give its address, how its key is sent, and the models and voices it has.")}
        </p>

        {(v.live_custom ?? []).length > 0 && (
          <ul className="divide-y divide-line rounded-lg border border-line text-sm">
            {(v.live_custom ?? []).map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-3 px-3 py-2">
                <span className="min-w-0 truncate">
                  {c.label} <span className="text-xs text-soft">· {c.url}</span>
                </span>
                <button type="button" onClick={() => void removeService(c.id)} className="shrink-0 text-xs text-soft hover:text-warn">
                  {t("Remove")}
                </button>
              </li>
            ))}
          </ul>
        )}

        {adding && (
          <div className="grid gap-3 rounded-xl border border-line bg-paper p-3 sm:grid-cols-2">
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Name")}</span>
              <input value={svc.label} onChange={(e) => setSvc({ ...svc, label: e.target.value })} className={inputCls} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Address")}</span>
              <input value={svc.url} onChange={(e) => setSvc({ ...svc, url: e.target.value })} placeholder="wss://" className={inputCls} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("The key is sent as")}</span>
              <select value={svc.auth} onChange={(e) => setSvc({ ...svc, auth: e.target.value as "bearer" | "api-key" })} className={inputCls}>
                <option value="bearer">{t("A bearer token (Authorization header)")}</option>
                <option value="api-key">{t("An api-key header")}</option>
              </select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Protocol")}</span>
              <select value={svc.dialect} onChange={(e) => setSvc({ ...svc, dialect: e.target.value as "ga" | "beta" })} className={inputCls}>
                <option value="ga">{t("OpenAI Realtime, current event names")}</option>
                <option value="beta">{t("OpenAI Realtime, older event names")}</option>
              </select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Models (comma separated)")}</span>
              <input value={svc.models} onChange={(e) => setSvc({ ...svc, models: e.target.value })} className={inputCls} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Default model")}</span>
              <input value={svc.defaultModel} onChange={(e) => setSvc({ ...svc, defaultModel: e.target.value })} className={inputCls} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Voices (comma separated, optional)")}</span>
              <input value={svc.voices} onChange={(e) => setSvc({ ...svc, voices: e.target.value })} className={inputCls} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-xs text-soft">{t("Default voice")}</span>
              <input value={svc.defaultVoice} onChange={(e) => setSvc({ ...svc, defaultVoice: e.target.value })} className={inputCls} />
            </label>
            <label className="space-y-1 text-sm sm:col-span-2">
              <span className="text-xs text-soft">{t("Hearing model (optional: leave empty when the service hears the speech itself)")}</span>
              <input value={svc.hearing} onChange={(e) => setSvc({ ...svc, hearing: e.target.value })} className={inputCls} />
            </label>
            <div className="flex justify-end gap-2 sm:col-span-2">
              <button type="button" onClick={addService} disabled={!svc.label.trim() || !svc.url.trim()} className={btnPrimary}>
                {t("Add")}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
