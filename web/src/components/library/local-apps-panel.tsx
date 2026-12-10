"use client";

import { useCallback, useEffect, useState } from "react";
import { addLocalApp, deleteLocalApp, listLocalApps, listProjects, localAppCommand, mountLocalApp, type LocalApp, type Project } from "@/lib/api";
import { UseBadge } from "@/components/library/use-badge";
import { alertError, btnSmall, cardBox, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

type Entry = { text: string; ok: boolean; message: string };

/** The programs on this computer that a project may control: found automatically, added with +, removed, and mounted on the chosen project. Below them a command box that really
 *  starts them ("打开酷我音乐放首周杰伦的歌"). A project can start only the apps mounted on it. */
export function LocalAppsPanel({ projectId: fixed }: { projectId?: string }) {
  const { t } = useI18n();
  const [projects, setProjects] = useState<Project[]>([]);
  const [chosen, setProjectId] = useState("quick");
  const projectId = fixed ?? chosen;
  const [apps, setApps] = useState<LocalApp[] | null>(null);
  const [supported, setSupported] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ name: string; path: string } | null>(null);
  const [text, setText] = useState("");
  const [history, setHistory] = useState<Entry[]>([]);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState("");

  const load = useCallback(
    (scan = false) => {
      if (scan) setScanning(true);
      listLocalApps(projectId, scan)
        .then((r) => {
          setApps(r.apps);
          setSupported(r.supported);
          if (r.scan) setNote(t("Found {found} apps: {added} new, {removed} gone.", { found: r.scan.found, added: r.scan.added, removed: r.scan.removed }));
          setError(null);
        })
        .catch((e) => setError(e instanceof Error ? e.message : String(e)))
        .finally(() => setScanning(false));
    },
    [projectId, t],
  );

  useEffect(() => {
    listProjects().then(setProjects).catch(() => undefined);
  }, []);
  useEffect(() => {
    load(false);
  }, [load]);

  // The first visit: nothing is known yet, so look at the computer once.
  useEffect(() => {
    if (apps && apps.length === 0 && supported && !scanning && !note) load(true);
  }, [apps, supported, scanning, note, load]);

  const toggle = (a: LocalApp) =>
    mountLocalApp(a.id, projectId, !a.mounted)
      .then((r) => setApps(r.apps))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  const remove = (a: LocalApp) => {
    if (!window.confirm(t("Remove {name} from the list? The app itself stays on this computer.", { name: a.name }))) return;
    deleteLocalApp(a.id)
      .then(() => load(false))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  const run = () => {
    const command = text.trim();
    if (!command || busy) return;
    setBusy(true);
    localAppCommand(command, projectId)
      .then((r) => {
        setHistory((h) => [{ text: command, ok: r.ok, message: r.message }, ...h].slice(0, 20));
        setApps(r.apps);
        setText("");
      })
      .catch((e) => setHistory((h) => [{ text: command, ok: false, message: e instanceof Error ? e.message : String(e) }, ...h]))
      .finally(() => setBusy(false));
  };

  const shown = (apps ?? []).filter((a) => !filter || a.name.toLowerCase().includes(filter.toLowerCase()));
  const mountedCount = (apps ?? []).filter((a) => a.mounted).length;

  return (
    <div className="space-y-6">
      <div className="space-y-6">
        <div className="space-y-2">
          <p className="text-sm text-soft">
            {t("Apps on this computer that a project may control. Mount an app on a project and the project, and its agent, can start it. Nothing that is not mounted is started.")}
          </p>
        </div>

        {error && <div className={alertError}>{error}</div>}
        {!supported && <p className="text-sm text-warn">{t("Finding apps automatically works on Windows only. You can still add apps by hand.")}</p>}

        <section className={`${cardBox} space-y-3`}>
          <div className="flex flex-wrap items-center gap-3">
            {!fixed && <label className="flex items-center gap-2 text-sm">
              <span className="text-soft">{t("Project")}</span>
              <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={inputCls}>
                <option value="quick">{t("Quick task")}</option>
                {projects.filter((p) => p.id !== "quick").map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.default ? t(p.name) : p.name}
                  </option>
                ))}
              </select>
            </label>}
            <span className="text-xs text-soft">{t("{n} apps mounted on this project", { n: mountedCount })}</span>
          </div>
          <div className="flex gap-2">
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && run()}
              placeholder={t("Tell it what to do, for example: 打开酷我音乐放首周杰伦的歌")}
              aria-label={t("Command")}
              className={`${inputCls} min-w-0 flex-1`}
            />
            <button type="button" className={btnSmall} onClick={run} disabled={busy || !text.trim()}>
              {busy ? t("Running…") : t("Run")}
            </button>
          </div>
          {history.length > 0 && (
            <ul className="space-y-1 text-sm">
              {history.map((h, i) => (
                <li key={i} className={h.ok ? "text-ink-2" : "text-warn"}>
                  <span className="mr-2">{h.ok ? "✓" : "✗"}</span>
                  <span className="font-medium">{h.text}</span>
                  <span className="text-soft"> — {h.message}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t("Search apps")} aria-label={t("Search apps")} className={`${inputCls} w-56`} />
            <button type="button" className={btnSmall} onClick={() => load(true)} disabled={scanning}>
              {scanning ? t("Looking…") : t("Find apps automatically")}
            </button>
            <button type="button" className={btnSmall} onClick={() => setDraft({ name: "", path: "" })} aria-label={t("Add an app")}>
              ＋ {t("Add an app")}
            </button>
            {note && <span className="text-xs text-soft">{note}</span>}
          </div>

          {draft && (
            <div className={`${cardBox} grid gap-3 sm:grid-cols-[1fr_2fr_auto]`}>
              <input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder={t("Name")} aria-label={t("Name")} className={inputCls} />
              <input
                value={draft.path}
                onChange={(e) => setDraft({ ...draft, path: e.target.value })}
                placeholder={t("Path of the program, for example C:\\Program Files\\App\\app.exe")}
                aria-label={t("Path")}
                className={inputCls}
              />
              <div className="flex gap-2">
                <button
                  type="button"
                  className={btnSmall}
                  disabled={!draft.name.trim() || !draft.path.trim()}
                  onClick={() =>
                    addLocalApp(draft.name, draft.path)
                      .then(() => (setDraft(null), load(false)))
                      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
                  }
                >
                  {t("Save")}
                </button>
                <button type="button" className={btnSmall} onClick={() => setDraft(null)}>
                  {t("Cancel")}
                </button>
              </div>
            </div>
          )}

          {!apps && !error && <p className="text-sm text-soft">{t("Loading…")}</p>}
          {apps && shown.length === 0 && <p className="text-sm text-soft">{t("No apps yet. Use “Find apps automatically” or add one.")}</p>}
          <ul className="divide-y divide-line rounded-xl border border-line bg-card">
            {shown.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-3">
                  <input type="checkbox" className="mt-1.5" checked={a.mounted} onChange={() => toggle(a)} aria-label={t("Mount {name} on this project", { name: a.name })} />
                  <span className="min-w-0">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">{a.name}</span>
                      <span className="rounded bg-codebg px-1.5 py-px text-[11px] text-soft">{a.source === "auto" ? t("Found") : t("Added")}</span>
                      {a.actions.includes("play") && <span className="rounded bg-accent-soft px-1.5 py-px text-[11px] text-accent">{t("Can play music")}</span>}
                    </span>
                    <span className="block truncate text-xs text-soft">{a.path}</span>
                    <UseBadge kind="app" name={`local:${a.name}`} />
                  </span>
                </label>
                <span className="text-xs text-soft">{a.mounted ? t("Mounted") : t("Not mounted")}</span>
                <button type="button" className={btnSmall} onClick={() => remove(a)} aria-label={t("Remove {name} from the list", { name: a.name })}>
                  {t("Delete")}
                </button>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
