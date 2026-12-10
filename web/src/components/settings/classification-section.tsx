"use client";

import { useCallback, useEffect, useState } from "react";
import { getClassification, putClassification, testClassification, type ClassificationState } from "@/lib/api";
import { STATUS_TEXT, describeRow, statusOf } from "@/lib/classification";
import { Card, Field, Segmented, Toggle, alertError, btnDanger, btnPrimary, btnSecondary, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/**
 * The classification service (AIPOCH's "Classification models"; here TypeSafe's Jev): a fast model that only makes fixed-answer judgments before
 * work starts. It chooses how a task is run (a direct answer, the standard loop, or the deep route with a plan) and which tools and skills a request
 * needs. It writes nothing, and every failure falls back to the built-in rules. A hosted service: the request text leaves this computer.
 */
export function ClassificationSection() {
  const { t } = useI18n();
  const [state, setState] = useState<ClassificationState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  const apply = useCallback((s: ClassificationState) => {
    setState(s);
    setModel(s.model);
    setBaseUrl(s.base_url);
    setError(null);
  }, []);

  useEffect(() => {
    let alive = true;
    getClassification()
      .then((s) => alive && apply(s))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, [apply]);

  const save = async (patch: Parameters<typeof putClassification>[0]) => {
    setBusy(true);
    setResult(null);
    try {
      apply(await putClassification(patch));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const runTest = async () => {
    setTesting(true);
    setResult(null);
    try {
      const r = await testClassification();
      setResult(
        r.ok
          ? { ok: true, text: t("Works. {ms} ms. A definition question was routed to “{lane}” (expected “{expected}”).", { ms: r.ms, lane: r.lane ?? "", expected: r.expected ?? "" }) }
          : { ok: false, text: t("The service did not answer: {error}", { error: r.error ?? "" }) },
      );
      apply(await getClassification());
    } catch (e) {
      setResult({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setTesting(false);
    }
  };

  if (!state) return <p className={`text-sm ${error ? "text-warn" : "text-soft"}`}>{error ?? t("Loading…")}</p>;
  const status = statusOf(state);
  const hasKey = state.key_saved || state.key_from_env;

  return (
    <div className="space-y-4">
      {error && <div className={alertError}>{error}</div>}

      <Card hint={t("A fast classification model (TypeSafe Jev). Before a task starts it makes fixed-answer judgments: how the task should be run, and which tools and skills it needs. It writes no text. If it is off, unsure or down, the built-in rules decide, so a task never depends on it.")}>
        <p className={`text-sm ${status === "active" ? "text-accent" : "text-soft"}`} role="status">
          {t(STATUS_TEXT[status])}
        </p>

        <Field label={t("Service")} hint={t("TypeSafe hosts Jev. A custom address must follow the TypeSafe request format.")}>
          <Segmented
            label={t("Service")}
            value={state.provider}
            onChange={(v) => void save({ provider: v })}
            options={[
              { id: "typesafe", label: "TypeSafe" },
              { id: "custom", label: t("Custom endpoint") },
            ]}
          />
        </Field>

        {state.provider === "custom" && (
          <Field label={t("Address")} hint={t("Must start with https:// (http:// only for this computer).")}>
            <div className="flex gap-2">
              <input className={inputCls} value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://" aria-label={t("Address")} />
              <button type="button" disabled={busy || baseUrl === state.base_url} onClick={() => void save({ base_url: baseUrl })} className={btnSecondary}>
                {t("Save")}
              </button>
            </div>
          </Field>
        )}

        <Field label={t("Model")} hint={t("A version number such as jev-1.14.0 keeps the numbers comparable over time. jev-latest moves when TypeSafe releases a new version.")}>
          <div className="flex gap-2">
            <input className={inputCls} value={model} onChange={(e) => setModel(e.target.value)} aria-label={t("Model")} />
            <button type="button" disabled={busy || !model.trim() || model === state.model} onClick={() => void save({ model: model.trim() })} className={btnSecondary}>
              {t("Save")}
            </button>
          </div>
        </Field>

        <Field
          label={t("API key")}
          hint={
            state.key_from_env
              ? t("The key comes from the TYPESAFE_API_KEY environment variable, which takes precedence over a saved key.")
              : t("Get a key at console.typesafe.ai/keys. It is stored encrypted on this computer and is never shown again; the agent's shell cannot read it.")
          }
        >
          <div className="flex flex-wrap gap-2">
            <input
              className={`${inputCls} flex-1`}
              type="password"
              autoComplete="off"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              placeholder={state.key_saved ? t("A key is saved. Enter a new one to replace it.") : t("Paste the key")}
              aria-label={t("API key")}
            />
            <button
              type="button"
              disabled={busy || !key.trim()}
              onClick={() => {
                void save({ api_key: key.trim() });
                setKey("");
              }}
              className={btnPrimary}
            >
              {t("Save key")}
            </button>
            {state.key_saved && (
              <button type="button" disabled={busy} onClick={() => void save({ api_key: "" })} className={btnDanger}>
                {t("Remove key")}
              </button>
            )}
          </div>
        </Field>

        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={() => void runTest()} disabled={testing || !hasKey} className={btnSecondary}>
            {testing ? t("Testing…") : t("Test connection")}
          </button>
          {result && (
            <span role="status" className={`text-sm ${result.ok ? "text-accent" : "text-warn"}`}>
              {result.text}
            </span>
          )}
        </div>
      </Card>

      <Card hint={t("What the service is used for. Each switch applies to the next task.")}>
        <Toggle checked={state.enabled} onChange={(v) => void save({ enabled: v })} label={t("Use the classification service")} hint={t("Off: nothing is sent for classification and the built-in rules decide.")} />
        <Toggle
          checked={state.route_tasks}
          onChange={(v) => void save({ route_tasks: v })}
          label={t("Choose how each task is run")}
          hint={t("A short definition is answered at once; a lookup runs the standard loop; a multi-part task plans first and is checked against its plan. Tasks with files are always run the deep way, without sending anything.")}
        />
        <Toggle
          checked={state.select_capabilities}
          onChange={(v) => void save({ select_capabilities: v })}
          label={t("Pick the tools and skills a request needs")}
          hint={t("Only the candidates the request really needs are listed for the agent.")}
        />
      </Card>

      <Card hint={t("What leaves this computer when the service is on: your message (at most 1,500 characters), the previous question when your message is a follow-up, and the names and one-line descriptions of candidate tools and skills. Never files, answers or keys. TypeSafe states that it does not train on customer requests. Switch the service off for work that must stay local.")}>
        <p className="text-xs text-soft">
          {t("Calls: {calls}, answered: {ok}, fell back to the rules: {fallbacks}.", { calls: state.stats.calls, ok: state.stats.ok, fallbacks: state.stats.fallbacks })}
          {state.stats.last_error ? ` ${t("Last error: {error}", { error: state.stats.last_error })}` : ""}
        </p>
        {state.recent.length === 0 ? (
          <p className="text-sm text-soft">{t("No decisions yet.")}</p>
        ) : (
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="text-soft">
                <th className="py-1 pr-3 font-normal">{t("Time")}</th>
                <th className="py-1 pr-3 font-normal">{t("For")}</th>
                <th className="py-1 font-normal">{t("Result")}</th>
              </tr>
            </thead>
            <tbody>
              {state.recent.slice(0, 15).map((r, i) => {
                const d = describeRow(r);
                return (
                  <tr key={`${r.ts}-${i}`} className="border-t border-line align-top">
                    <td className="py-1 pr-3 text-soft">{new Date(r.ts * 1000).toLocaleTimeString()}</td>
                    <td className="py-1 pr-3">{r.purpose === "route" ? t("Task lane") : r.purpose === "select" ? t("Tools and skills") : r.purpose}</td>
                    <td className={`py-1 ${d.kind === "failure" ? "text-warn" : ""}`}>
                      {d.kind === "decision" ? (
                        <>
                          <span className="font-medium">{d.title}</span> <span className="text-soft">{t(d.detail)}</span>
                        </>
                      ) : (
                        d.detail
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
