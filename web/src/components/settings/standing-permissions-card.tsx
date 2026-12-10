"use client";

import { useEffect, useState } from "react";
import { GrantConflict, listGrants, listProjects, revokeGrant, type Grant, type Project } from "@/lib/api";
import { Card, inputCls } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";
import { filterGrants, grantScopeCounts, type GrantFilter } from "@/lib/grants";

/** The permissions the agent was given to query a connector without asking again. Revoke one and the agent asks next time.
 *  The list can be narrowed to one place, and the shown ones can be revoked together (AIPOCH's filter and "revoke all"). */
export function StandingPermissionsCard() {
  const { t } = useI18n();
  const [projects, setProjects] = useState<Project[]>([]);
  const [grants, setGrants] = useState<Grant[] | null>(null);
  const [revision, setRevision] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [filter, setFilter] = useState<GrantFilter>("all");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listProjects()
      .then(setProjects)
      .catch(() => setProjects([]));
    listGrants()
      .then((r) => {
        setGrants(r.grants);
        setRevision(r.revision);
      })
      .catch(() => setGrants([]));
  }, []);

  const shown = grants ? filterGrants(grants, filter) : [];
  const counts = grantScopeCounts(grants ?? []);

  const unlock = async (g: Grant) => {
    try {
      const r = await revokeGrant(g, revision);
      setGrants(r.grants);
      setRevision(r.revision);
      setMsg(null);
    } catch (e) {
      if (e instanceof GrantConflict) {
        // Revoking from an out-of-date list could remove the wrong thing: show the current list and let the user decide again.
        setGrants(e.current.grants);
        setRevision(e.current.revision);
        setMsg(t("The permissions changed since you opened this list. It was refreshed. Check it and revoke again if you still want to."));
        return;
      }
      setMsg(t("Could not save. Please try again."));
    }
  };

  // One after another, each with the revision the last one returned, so a change made elsewhere stops the run instead of
  // revoking something the user has not looked at.
  const revokeShown = async () => {
    setBusy(true);
    setMsg(null);
    let rev = revision;
    let list = grants ?? [];
    try {
      for (const g of shown) {
        const r = await revokeGrant(g, rev);
        rev = r.revision;
        list = r.grants;
      }
      setMsg(null);
    } catch (e) {
      if (e instanceof GrantConflict) {
        list = e.current.grants;
        rev = e.current.revision;
        setMsg(t("The permissions changed since you opened this list. It was refreshed. Check it and revoke again if you still want to."));
      } else {
        setMsg(t("Could not save. Please try again."));
      }
    } finally {
      setGrants(list);
      setRevision(rev);
      setBusy(false);
      setConfirming(false);
    }
  };

  const scope = (g: Grant) =>
    g.scope === "global" ? t("Everywhere") : g.scope === "project" ? `${t("Project")}: ${projects.find((p) => p.id === g.key)?.name ?? g.key}` : t("This conversation");

  return (
    <Card title={t("Standing permissions")} hint={t("Connectors the agent may query without asking again. Revoke one here and the agent asks next time.")}>
      {grants === null ? (
        <p className="text-sm text-soft">{t("Loading…")}</p>
      ) : grants.length === 0 ? (
        <p className="text-sm text-soft">{t("No standing permissions. The agent asks you the first time it queries a database.")}</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label={t("Show permissions for")}
              value={filter}
              onChange={(e) => {
                setFilter(e.target.value as GrantFilter);
                setConfirming(false);
              }}
              className={`${inputCls} w-auto`}
            >
              <option value="all">{t("All")} ({grants.length})</option>
              <option value="global">{t("Everywhere")} ({counts.global})</option>
              <option value="project">{t("Project")} ({counts.project})</option>
              <option value="conversation">{t("This conversation")} ({counts.conversation})</option>
            </select>
            <span className="flex-1" />
            {confirming ? (
              <span className="flex flex-wrap items-center gap-2 text-sm">
                <span className="text-warn">{t("Revoke {n} permissions? The agent will ask again next time.", { n: shown.length })}</span>
                <button type="button" onClick={() => void revokeShown()} disabled={busy} className="rounded-md border border-warn px-2.5 py-1 text-xs text-warn hover:bg-paper-2 disabled:opacity-50">
                  {busy ? t("Revoking…") : t("Revoke")}
                </button>
                <button type="button" onClick={() => setConfirming(false)} disabled={busy} className="rounded-md px-2 py-1 text-xs text-soft hover:text-ink">
                  {t("Cancel")}
                </button>
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setConfirming(true)}
                disabled={shown.length === 0 || busy}
                className="rounded-md border border-line px-2.5 py-1 text-xs hover:border-accent disabled:opacity-40"
              >
                {filter === "all" ? t("Revoke all") : t("Revoke these")}
              </button>
            )}
          </div>
          {shown.length === 0 ? (
            <p className="text-sm text-soft">{t("Nothing in this place.")}</p>
          ) : (
            <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {shown.map((g) => (
                <li key={`${g.scope}:${g.key}:${g.tool}`} className="flex items-center justify-between gap-3 rounded-md border border-line px-3 py-2">
                  <span className="text-sm">
                    {g.tool} <span className="text-xs text-soft">· {scope(g)}</span>
                  </span>
                  <button type="button" onClick={() => unlock(g)} disabled={busy} className="shrink-0 text-xs text-soft hover:text-warn disabled:opacity-50">
                    {t("Revoke")}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {msg && <p className="text-sm text-warn">{msg}</p>}
    </Card>
  );
}
