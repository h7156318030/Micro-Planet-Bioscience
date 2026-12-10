"use client";

import { useEffect, useRef, useState } from "react";
import { notionConnect, notionDisconnect, notionStatus, notionSync, type NotionStatus, type NotionSyncResult } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { inputCls, cardBox } from "@/components/settings/ui";

/**
 * Notion: the pages the user shares with an integration they create in Notion. Nothing is read until the user presses Sync; the pages
 * then join the knowledge base, and the agent searches and reads them like the other items. The token stays on this computer.
 */
export function NotionCard({ onChanged }: { onChanged: () => void }) {
  const { t } = useI18n();
  const [st, setSt] = useState<NotionStatus | null>(null);
  const [token, setToken] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const wasRunning = useRef(false);

  const fail = (e: unknown) => setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });

  useEffect(() => {
    notionStatus().then(setSt).catch(fail);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // While a sync runs, the status is asked for again; when it ends, the knowledge base is reloaded once.
  useEffect(() => {
    if (!st?.running) {
      if (wasRunning.current) {
        wasRunning.current = false;
        onChanged();
      }
      return;
    }
    wasRunning.current = true;
    const timer = setInterval(() => {
      notionStatus().then(setSt).catch(() => {});
    }, 1500);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [st?.running]);

  const connect = (e: React.FormEvent) => {
    e.preventDefault();
    if (!token.trim()) return;
    setBusy(true);
    setMsg(null);
    notionConnect(token.trim())
      .then((s) => {
        setSt(s);
        setToken("");
        setEditing(false);
        setMsg({ ok: true, text: t("Connected. Press Sync to read the pages shared with the integration.") });
        onChanged();
      })
      .catch(fail)
      .finally(() => setBusy(false));
  };

  const sync = () => {
    setBusy(true);
    setMsg(null);
    notionSync()
      .then(setSt)
      .catch(fail)
      .finally(() => setBusy(false));
  };

  const disconnect = () => {
    if (!window.confirm(t("Forget the Notion token and the pages copied to this computer? Nothing in Notion changes."))) return;
    setBusy(true);
    setMsg(null);
    notionDisconnect()
      .then((s) => {
        setSt(s);
        setEditing(false);
        setMsg({ ok: true, text: t("Disconnected. The copies on this computer are removed.") });
        onChanged();
      })
      .catch(fail)
      .finally(() => setBusy(false));
  };

  const busyNow = busy || !!st?.running;

  return (
    <section className={`mt-5 ${cardBox}`}>
      <h2 className="font-serif text-base font-semibold">{t("Notion")}</h2>
      <p className="mt-1 text-sm text-soft">
        {t("Pages you share with a Notion integration you create, copied to this computer as text so the agent can search and read them. Nothing is read until you press Sync.")}
      </p>
      {msg && <p className={`mt-2 text-sm ${msg.ok ? "text-accent" : "text-warn"}`}>{msg.text}</p>}
      {st?.error && <p className="mt-2 text-sm text-warn">{st.error}</p>}

      {!st ? (
        <p className="mt-3 text-sm text-soft">{t("Loading…")}</p>
      ) : st.connected && !editing ? (
        <div className="mt-3 space-y-3 text-sm">
          <p>
            {t("Connected to {workspace}.", { workspace: st.workspace || t("your workspace") })}{" "}
            <span className="font-mono text-xs text-soft">{st.token_hint}</span>
          </p>
          <p className="text-soft">
            {t("{n} Notion pages on this computer.", { n: st.pages })}{" "}
            {st.last_sync ? t("Last synced {when}.", { when: new Date(st.last_sync * 1000).toLocaleString() }) : t("Not synced yet.")}
          </p>
          {st.running && (
            <p className="text-soft">
              {st.total ? t("Reading pages: {done} of {total}.", { done: st.done, total: st.total }) : t("Asking Notion which pages are shared…")}
            </p>
          )}
          {st.last_result && !st.running && <SyncSummary result={st.last_result} />}
          <div className="flex flex-wrap gap-4">
            <button type="button" disabled={busyNow} onClick={sync} className="rounded-md bg-accent px-3 py-1.5 text-white disabled:opacity-40 dark:text-black">
              {t("Sync now")}
            </button>
            <button type="button" disabled={busyNow} onClick={() => setEditing(true)} className="text-soft hover:text-ink disabled:opacity-40">
              {t("Use another token")}
            </button>
            <button type="button" disabled={busyNow} onClick={disconnect} className="text-soft hover:text-warn disabled:opacity-40">
              {t("Disconnect")}
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={connect} className="mt-3 space-y-3 text-sm">
          <ol className="list-decimal space-y-1 pl-5 text-soft">
            <li>
              {t("Create an internal integration at")}{" "}
              <a href="https://www.notion.so/my-integrations" target="_blank" rel="noreferrer" className="text-accent hover:underline">
                notion.so/my-integrations
              </a>{" "}
              {t("and copy its token. It starts with secret_ or ntn_.")}
            </li>
            <li>
              {t("In Notion, open each page or database you want read, choose Connections from its menu, and add the integration. Pages it is not added to are not read.")}
            </li>
          </ol>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              className={`${inputCls} min-w-0 flex-1 font-mono`}
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="secret_… / ntn_…"
              aria-label={t("Notion integration token")}
            />
            <button type="submit" disabled={busy || !token.trim()} className="rounded-md bg-accent px-3 py-1.5 text-white disabled:opacity-40 dark:text-black">
              {t("Connect")}
            </button>
            {st.connected && (
              <button type="button" onClick={() => setEditing(false)} className="text-soft hover:text-ink">
                {t("Cancel")}
              </button>
            )}
          </div>
          <p className="text-xs text-soft">{t("The token stays on this computer and is sent only to Notion. It is never shown again in full.")}</p>
        </form>
      )}
    </section>
  );
}

function SyncSummary({ result }: { result: NotionSyncResult }) {
  const { t } = useI18n();
  return (
    <div className="space-y-1 text-soft">
      <p>
        {t("Last sync: {added} added, {updated} updated, {unchanged} unchanged, {removed} removed.", {
          added: result.added,
          updated: result.updated,
          unchanged: result.unchanged,
          removed: result.removed,
        })}
      </p>
      {!result.complete && <p className="text-warn">{t("Notion shows more shared pages than were read ({n}). The rest are left as they are.", { n: result.found })}</p>}
      {result.failed.slice(0, 5).map((f) => (
        <p key={f.id} className="text-warn">
          {t("Could not read “{title}”: {error}", { title: f.title, error: f.error })}
        </p>
      ))}
    </div>
  );
}
