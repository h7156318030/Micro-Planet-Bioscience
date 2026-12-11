"use client";

import { useEffect, useState } from "react";
import { installOptionalPack, listScientificRecipes, prepareScientificRecipe, type ScientificRecipe } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Modal to pick a deterministic scientific recipe, fill typed parameters, check extension pack readiness, and launch. */
export function RecipesDialog({
  onClose,
  onRunPrompt,
}: {
  onClose: () => void;
  onRunPrompt: (prompt: string) => void;
}) {
  const { t } = useI18n();
  const [recipes, setRecipes] = useState<ScientificRecipe[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [mirror, setMirror] = useState<string>("official");
  const [installingPack, setInstallingPack] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const res = await listScientificRecipes();
      setRecipes(res.recipes);
      if (res.recipes.length > 0 && !selectedId) {
        selectRecipe(res.recipes[0]);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectRecipe = (r: ScientificRecipe) => {
    setSelectedId(r.id);
    const defaults: Record<string, string> = {};
    for (const p of r.params) defaults[p.name] = p.default || "";
    setValues(defaults);
    setError(null);
    setNotice(null);
  };

  const active = recipes.find((r) => r.id === selectedId) ?? recipes[0] ?? null;

  const installPack = async (packId: string) => {
    setInstallingPack(packId);
    setNotice(null);
    setError(null);
    try {
      await installOptionalPack(packId, mirror);
      setNotice(t("Extension pack installation started in the background. You can monitor progress in Settings → General → Diagnostics."));
      setTimeout(() => void load(), 3000);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setInstallingPack(null);
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const prep = await prepareScientificRecipe(active.id, values);
      onRunPrompt(prep.prompt);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div role="dialog" aria-modal="true" aria-label={t("Scientific recipes")} className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-xl border border-line bg-paper p-5 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="font-serif text-xl font-semibold">{t("Deterministic Scientific Recipes")}</h2>
            <p className="mt-1 text-xs text-soft">
              {t("Run standardized multi-step bioinformatics, literature, and manuscript pipelines with fewer model turns and built-in package checks.")}
            </p>
          </div>
          <button type="button" onClick={onClose} className="text-sm text-soft hover:text-ink">
            {t("Close")}
          </button>
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-[15rem_1fr]">
          <ul className="space-y-1.5">
            {recipes.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  onClick={() => selectRecipe(r)}
                  className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                    active?.id === r.id ? "border-accent bg-accent-soft/50 text-ink" : "border-line bg-card text-soft hover:text-ink"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-medium text-ink">{t(r.title)}</span>
                    <span className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] ${r.ready ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"}`}>
                      {r.ready ? t("Ready") : t("Needs pack")}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-soft">{t(r.description)}</p>
                </button>
              </li>
            ))}
          </ul>

          {active && (
            <form onSubmit={submit} className="space-y-3 rounded-xl border border-line bg-card p-4">
              <div>
                <span className="rounded bg-paper-2 px-2 py-0.5 text-[11px] text-soft">{t(active.category)}</span>
                <h3 className="mt-1 text-base font-semibold">{t(active.title)}</h3>
                <p className="mt-0.5 text-xs text-soft">{t(active.description)}</p>
              </div>

              {active.missing_packs.length > 0 && (
                <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs">
                  <p className="font-medium text-amber-800 dark:text-amber-300">
                    {t("This recipe recommends installing missing scientific extension packs:")}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <select
                      aria-label={t("Download source")}
                      value={mirror}
                      onChange={(e) => setMirror(e.target.value)}
                      className="rounded border border-line bg-paper px-2 py-1 text-xs"
                    >
                      <option value="official">{t("Official PyPI (pypi.org)")}</option>
                      <option value="tuna">{t("Tsinghua Mirror (China, fast)")}</option>
                      <option value="aliyun">{t("Aliyun Mirror (China, fast)")}</option>
                    </select>
                    {active.missing_packs.map((mp) => (
                      <button
                        key={mp.id}
                        type="button"
                        disabled={installingPack === mp.id}
                        onClick={() => void installPack(mp.id)}
                        className="rounded-md bg-accent px-2.5 py-1 text-xs text-white dark:text-black disabled:opacity-50"
                      >
                        {installingPack === mp.id ? t("Starting…") : `${t("Install pack")}: ${t(mp.title)} (~${mp.download_mb} MB)`}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {active.params.map((p) => (
                <label key={p.name} className="block text-xs">
                  <span className="font-medium text-ink">
                    {t(p.label)}
                    {p.required && <span className="ml-0.5 text-warn">*</span>}
                  </span>
                  <input
                    value={values[p.name] ?? ""}
                    onChange={(e) => setValues((v) => ({ ...v, [p.name]: e.target.value }))}
                    placeholder={t(p.placeholder)}
                    required={p.required}
                    className="mt-1 w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent"
                  />
                </label>
              ))}

              {notice && <p className="text-xs text-accent">{notice}</p>}
              {error && <p className="text-xs text-warn">{error}</p>}

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={onClose} className="rounded-md border border-line px-3 py-1.5 text-xs">
                  {t("Cancel")}
                </button>
                <button type="submit" disabled={busy} className="rounded-md bg-accent px-3.5 py-1.5 text-xs font-medium text-white dark:text-black disabled:opacity-50">
                  {busy ? t("Preparing…") : t("Launch recipe")}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
