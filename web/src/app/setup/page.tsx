"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  addModel,
  addProvider,
  autoSetupKilo,
  getHealth,
  getOsOperator,
  putOsOperator,
  setActive,
  putBallMode,
  testProvider,
  type BallMode,
  type KiloAutoSetupResult,
} from "@/lib/api";
import { modelsChanged } from "@/lib/models-bus";
import { useI18n } from "@/lib/i18n";
import { rememberSetup } from "@/components/shell/first-run";
import { alertError, btnPrimary, btnSecondary, cardBox, inputCls } from "@/components/settings/ui";

const QUICK_PROVIDERS = [
  { id: "deepseek", name: "DeepSeek", base_url: "https://api.deepseek.com/v1", defaultModel: "deepseek-chat", placeholder: "sk-..." },
  { id: "anthropic", name: "Anthropic (Claude)", base_url: "https://api.anthropic.com/v1", defaultModel: "claude-sonnet-4-6", placeholder: "sk-ant-..." },
  { id: "openai", name: "OpenAI (GPT)", base_url: "https://api.openai.com/v1", defaultModel: "gpt-4.1", placeholder: "sk-..." },
  { id: "dashscope", name: "Qwen / Bailian", base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", defaultModel: "qwen-plus", placeholder: "sk-..." },
  { id: "siliconflow", name: "SiliconFlow", base_url: "https://api.siliconflow.cn/v1", defaultModel: "deepseek-ai/DeepSeek-V3", placeholder: "sk-..." },
  { id: "zhipu", name: "Zhipu (GLM)", base_url: "https://open.bigmodel.cn/api/paas/v4", defaultModel: "glm-4-plus", placeholder: "..." },
  { id: "ollama", name: "Ollama (Local)", base_url: "http://localhost:11434/v1", defaultModel: "", placeholder: "No key needed" },
] as const;

/** 60-Second Newcomer Quick Start Wizard (v0.2.0): replaces the scary technical diagnostics checklist on first launch. */
export default function SetupPage() {
  const { lang, setLang, t } = useI18n();
  const router = useRouter();

  const [mode, setMode] = useState<"free" | "key">("free");
  const [presetIdx, setPresetIdx] = useState(0);
  const [apiKey, setApiKey] = useState("");
  const [customModel, setCustomModel] = useState<string>(QUICK_PROVIDERS[0].defaultModel);

  const [busy, setBusy] = useState(false);
  const [modelReady, setModelReady] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kiloRes, setKiloRes] = useState<KiloAutoSetupResult | null>(null);

  const [ball, setBall] = useState<BallMode>("desktop");
  const [sysOp, setSysOp] = useState(false);

  useEffect(() => {
    getHealth()
      .then((h) => {
        if (h.agent_ready && !h.setup) {
          setModelReady(true);
          setStatusMsg(t("Model ready: {model}", { model: h.model }));
        }
      })
      .catch(() => {});
    getOsOperator()
      .then((o) => setSysOp(o.enabled))
      .catch(() => {});
  }, [t]);

  const pickPreset = (idx: number) => {
    setPresetIdx(idx);
    setCustomModel(QUICK_PROVIDERS[idx].defaultModel);
    setError(null);
  };

  const connectBestFree = async () => {
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await autoSetupKilo();
      setKiloRes(res);
      modelsChanged();
      setModelReady(true);
      const ms = res.recommended.latency_ms ? ` (${Math.round(res.recommended.latency_ms)} ms)` : "";
      setStatusMsg(`${res.activated?.label ?? res.recommended.label}${ms}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const connectWithKey = async () => {
    const preset = QUICK_PROVIDERS[presetIdx];
    const isLocal = preset.id === "ollama";
    if (!isLocal && !apiKey.trim()) {
      setError(t("Please paste your API key first."));
      return;
    }
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const prov = await addProvider({
        name: preset.name,
        base_url: preset.base_url,
        api_key: isLocal ? "" : apiKey.trim(),
        preset: preset.id,
      });
      const tested = await testProvider(prov.id);
      if (!tested.ok) {
        setError(tested.error || t("Connection test failed."));
        return;
      }
      const chosenModel = customModel.trim() || preset.defaultModel;
      if (chosenModel) {
        const res = await addModel({ model: chosenModel, label: `${preset.name} · ${chosenModel}`, provider: prov.id });
        await setActive({ id: res.added.id });
      }
      modelsChanged();
      setModelReady(true);
      setStatusMsg(t("Connected to {name} ({count} models available).", { name: preset.name, count: tested.count ?? 1 }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const finishAndStart = async () => {
    setBusy(true);
    try {
      await putBallMode(ball).catch(() => {});
      await putOsOperator({ enabled: sysOp }).catch(() => {});
    } finally {
      rememberSetup.finished();
      setBusy(false);
      router.replace("/");
    }
  };

  const preset = QUICK_PROVIDERS[presetIdx];

  return (
    <div className="h-full overflow-y-auto bg-paper-2/40">
      <div className="mx-auto max-w-2xl space-y-6 px-6 py-10">
        {/* Header & Instant Language Toggle */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="font-serif text-3xl font-semibold">{t("Welcome to Micro-Planet Bioscience")}</h1>
            <p className="mt-1 text-sm text-soft">{t("Set up your AI model and OS-level proactive agent in under 60 seconds.")}</p>
          </div>
          <div className="inline-flex rounded-lg border border-line bg-card p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setLang("en")}
              className={`rounded-md px-3 py-1 font-medium ${lang === "en" ? "bg-accent text-white" : "text-soft hover:text-ink"}`}
            >
              English
            </button>
            <button
              type="button"
              onClick={() => setLang("zh")}
              className={`rounded-md px-3 py-1 font-medium ${lang === "zh" ? "bg-accent text-white" : "text-soft hover:text-ink"}`}
            >
              中文
            </button>
          </div>
        </div>

        {/* Step 1: Connect AI Model */}
        <section className={`${cardBox} space-y-4`}>
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-semibold">{t("1. Connect an AI model")}</h2>
            {modelReady && (
              <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                ✓ {t("Ready")}
              </span>
            )}
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setMode("free")}
              className={`rounded-xl border p-3 text-left text-sm ${mode === "free" ? "border-accent bg-accent-soft/40" : "border-line hover:border-accent/60"}`}
            >
              <div className="font-medium">{t("Free instant start (No key)")}</div>
              <div className="mt-0.5 text-xs text-soft">{t("Auto-detects the fastest free Kilo model.")}</div>
            </button>
            <button
              type="button"
              onClick={() => setMode("key")}
              className={`rounded-xl border p-3 text-left text-sm ${mode === "key" ? "border-accent bg-accent-soft/40" : "border-line hover:border-accent/60"}`}
            >
              <div className="font-medium">{t("Use your own API key")}</div>
              <div className="mt-0.5 text-xs text-soft">{t("DeepSeek, Claude, OpenAI, Qwen, Ollama…")}</div>
            </button>
          </div>

          {mode === "free" ? (
            <div className="space-y-3 rounded-xl border border-line bg-paper-2/40 p-4">
              <p className="text-sm text-ink-2">
                {t("Click once to test Kilo Gateway's top free tool-capable models in parallel and automatically activate the fastest working one. No account needed.")}
              </p>
              <button type="button" disabled={busy} onClick={connectBestFree} className={btnPrimary}>
                {busy ? t("Testing free models…") : t("Auto-connect best free model")}
              </button>
              {kiloRes && (
                <div className="grid gap-1.5 pt-1 sm:grid-cols-2">
                  {kiloRes.candidates.slice(0, 4).map((c) => (
                    <div key={c.model} className="flex items-center justify-between rounded-md border border-line bg-card px-2.5 py-1.5 text-xs">
                      <span className="truncate font-medium">{c.label}</span>
                      <span className={c.ok ? "text-emerald-600 tabular-nums" : "text-warn"}>
                        {c.ok ? `${Math.round(c.latency_ms ?? 0)} ms` : c.error || t("Busy")}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-3 rounded-xl border border-line bg-paper-2/40 p-4">
              <div className="flex flex-wrap gap-1.5">
                {QUICK_PROVIDERS.map((p, idx) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => pickPreset(idx)}
                    className={`rounded-full border px-3 py-1 text-xs ${presetIdx === idx ? "border-accent bg-accent text-white" : "border-line bg-card hover:border-accent"}`}
                  >
                    {p.name}
                  </button>
                ))}
              </div>
              {preset.id !== "ollama" && (
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={`${preset.name} API Key (${preset.placeholder})`}
                  className={inputCls}
                />
              )}
              <input
                type="text"
                value={customModel}
                onChange={(e) => setCustomModel(e.target.value)}
                placeholder={t("Model ID (e.g. deepseek-chat, claude-sonnet-4-6)")}
                className={inputCls}
              />
              <button type="button" disabled={busy} onClick={connectWithKey} className={btnPrimary}>
                {busy ? t("Connecting…") : t("Connect & verify")}
              </button>
            </div>
          )}

          {statusMsg && <p className="text-sm font-medium text-emerald-700 dark:text-emerald-300">✓ {statusMsg}</p>}
          {error && <div className={alertError}>{error}</div>}
        </section>

        {/* Step 2: Proactive OS Agent & Desktop Floating Orb */}
        <section className={`${cardBox} space-y-3`}>
          <h2 className="text-base font-semibold">{t("2. Proactive OS Agent & Floating Orb")}</h2>
          <p className="text-xs text-soft">
            {t("Keep an always-accessible floating orb with real-time voice chat and optional OS-level computer control.")}
          </p>
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["desktop", t("Desktop floating orb (Windows)")],
                ["page", t("Inside app window only")],
                ["off", t("Off for now")],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => setBall(val)}
                className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${ball === val ? "border-accent bg-accent-soft text-accent" : "border-line bg-card hover:border-accent"}`}
              >
                {label}
              </button>
            ))}
          </div>

          <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-line bg-paper-2/40 p-3 text-sm">
            <input
              type="checkbox"
              checked={sysOp}
              onChange={(e) => setSysOp(e.target.checked)}
              className="mt-1"
            />
            <span>
              <span className="font-medium">{t("Enable OS System Operator (highest computer privilege)")}</span>
              <span className="mt-0.5 block text-xs text-soft">
                {t("Allows the proactive agent to manage windows, processes, apps, clipboard, OS shell, and desktop UI automation directly with full audit logging and instant pause.")}
              </span>
            </span>
          </label>
        </section>

        {/* Footer actions */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href="/settings?section=general&tab=diagnostics" className="text-xs text-soft underline underline-offset-2 hover:text-ink">
            {t("Advanced diagnostics →")}
          </Link>
          <div className="flex items-center gap-3">
            <Link href="/" onClick={rememberSetup.skipped} className={btnSecondary}>
              {t("Skip for now")}
            </Link>
            <button type="button" disabled={busy} onClick={finishAndStart} className={btnPrimary}>
              {t("Enter workspace →")}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
