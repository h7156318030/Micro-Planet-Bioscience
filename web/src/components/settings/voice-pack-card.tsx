"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "@/components/ui/icon";
import { cancelVoicePack, getVoiceEngines, installVoicePack, putVoice, removeVoicePack, type VoiceEngines } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/**
 * The offline speech recognition pack: what it is, what it costs (a download of about 230 MB), and the choice to install it, with progress
 * while it installs. Nothing is downloaded before the researcher presses Install. When the install ends, speech input is switched to the
 * pack, since installing it is the choice to use it. Used in Settings → Voice and where the voice chat finds that it cannot hear.
 */
export function VoicePackCard({ onChange, compact = false, hideTitle = false }: { onChange?: () => void; compact?: boolean; hideTitle?: boolean }) {
  const { t } = useI18n();
  const [engines, setEngines] = useState<VoiceEngines | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const wasRunning = useRef(false);

  const load = useCallback(() => {
    return getVoiceEngines()
      .then((e) => {
        setEngines(e);
        setError(null);
        return e;
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : String(err));
        return null;
      });
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const state = engines?.recognition.install.state;
  useEffect(() => {
    if (state !== "running") return;
    const id = setInterval(() => void load(), 1200);
    return () => clearInterval(id);
  }, [state, load]);

  // When an install ends well, speech input moves to the pack: the researcher chose it by installing it.
  useEffect(() => {
    if (state === "running") {
      wasRunning.current = true;
      return;
    }
    if (wasRunning.current && state === "done" && engines?.recognition.installed) {
      wasRunning.current = false;
      void putVoice({ input: "local" })
        .then(() => onChange?.())
        .catch(() => undefined);
    }
    if (state === "error") wasRunning.current = false;
  }, [state, engines, onChange]);

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!engines) {
    return <p className="text-sm text-soft">{error ?? t("Loading…")}</p>;
  }
  const pack = engines.recognition;
  const running = pack.install.state === "running";
  const mb = (n: number) => Math.round(n / 1_000_000);
  const percent = pack.install.total > 0 ? Math.min(100, Math.round((pack.install.done / pack.install.total) * 100)) : 0;
  const stepText =
    pack.install.step === "library"
      ? t("Installing the recognition library…")
      : pack.install.step === "decoder"
        ? t("Installing the WeChat voice decoder…")
        : t("Downloading the model… {done} of {total} MB", { done: mb(pack.install.done), total: mb(pack.install.total) });

  return (
    <div className={`space-y-3 ${compact ? "" : "rounded-xl border border-line bg-card p-4"}`}>
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent" aria-hidden="true">
          <Icon name="mic" size={18} />
        </span>
        <div className="min-w-0 flex-1">
          {!hideTitle && <p className="text-sm font-semibold">{t("Offline speech recognition")}</p>}
          <p className={`${hideTitle ? "" : "mt-0.5 "}text-xs leading-relaxed text-soft`}>
            {t("Hears Chinese, English, Japanese, Korean and Cantonese on this computer, with no network and no key. It needs a download of about {size} MB: a small library and the model.", {
              size: pack.size_mb,
            })}
          </p>
        </div>
      </div>

      {pack.installed && !running && (
        <p className="flex items-center gap-2 rounded-lg bg-accent-soft/60 px-3 py-2 text-xs text-accent">
          <Icon name="check" size={14} />
          {t("Installed. Speech is heard on this computer.")}
        </p>
      )}
      {pack.installed && pack.install.warning && <p className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{t(pack.install.warning)}</p>}

      {running && (
        <div className="space-y-1.5" role="status">
          <div className="h-1.5 overflow-hidden rounded-full bg-line">
            <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${pack.install.step === "model" ? percent : 8}%` }} />
          </div>
          <p className="text-xs text-soft">
            {stepText}
            {pack.install.step === "model" && pack.install.total > 0 ? ` · ${percent}%` : ""}
          </p>
        </div>
      )}

      {pack.install.state === "error" && !running && <p role="alert" className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{pack.install.error}</p>}
      {error && <p role="alert" className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{error}</p>}

      <div className="flex flex-wrap items-center gap-2">
        {!pack.installed && !running && (
          <button type="button" disabled={busy} onClick={() => void act(installVoicePack)} className="rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-on-accent disabled:opacity-50">
            {pack.install.state === "error" ? t("Try again") : t("Install ({size} MB)", { size: pack.size_mb })}
          </button>
        )}
        {running && (
          <button type="button" disabled={busy} onClick={() => void act(cancelVoicePack)} className="rounded-lg border border-line px-3.5 py-1.5 text-xs text-soft hover:text-ink disabled:opacity-50">
            {t("Stop")}
          </button>
        )}
        {pack.installed && !running && (
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              if (window.confirm(t("Remove the downloaded speech model? You can install it again later."))) void act(removeVoicePack).then(() => onChange?.());
            }}
            className="rounded-lg border border-line px-3.5 py-1.5 text-xs text-soft hover:text-warn disabled:opacity-50"
          >
            {t("Remove")}
          </button>
        )}
        {!pack.converter && <span className="text-xs text-warn">{t("No audio converter was found, so recordings cannot be read.")}</span>}
      </div>
    </div>
  );
}
