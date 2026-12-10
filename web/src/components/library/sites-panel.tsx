"use client";

import { useCallback, useEffect, useState } from "react";
import { addSite, deleteSite, getProjectLinks, getSites, openSite, setProjectLink, updateSite, type Site, type SiteSuggestion } from "@/lib/api";
import { alertError, btnSmall, cardBox, inputCls } from "@/components/settings/ui";
import { FileUseBadge } from "@/components/library/use-badge";
import { useI18n } from "@/lib/i18n";
import { parseSiteLines } from "@/lib/site-lines";

const KIND_LABEL: Record<string, string> = {
  regulator: "Regulator",
  database: "Database",
  journal: "Journal",
  company: "Company",
  news: "News",
  tool: "Tool",
  other: "Other",
};

type Draft = { url: string; title: string; note: string; tags: string; kind: string };
const EMPTY: Draft = { url: "", title: "", note: "", tags: "", kind: "" };

/** The directory of important websites: kept with what each is for and the question that found it, found by the agent with library_search, and counted when it is used. */
export function SitesPanel({ project = null, scope = "master" }: { project?: { id: string; name: string } | null; scope?: "project" | "master" }) {
  const { t } = useI18n();
  const inProject = scope === "project" && !!project; // level 1: only the sites this project uses; level 2 (master): all of them
  const [linked, setLinked] = useState<string[]>([]);
  const [sites, setSites] = useState<Site[] | null>(null);
  const [suggestions, setSuggestions] = useState<SiteSuggestion[]>([]);
  const [kinds, setKinds] = useState<string[]>(Object.keys(KIND_LABEL));
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set()); // the suggested hosts that are ticked
  const [bulk, setBulk] = useState<string | null>(null); // the text of "add several" (null: closed)
  const [adding, setAdding] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!project) return;
    let alive = true;
    getProjectLinks(project.id)
      .then((r) => alive && setLinked(r.site))
      .catch(() => alive && setLinked([]));
    return () => {
      alive = false;
    };
  }, [project]);
  const link = (siteId: string, on: boolean) => {
    if (!project) return;
    setProjectLink("site", siteId, project.id, on)
      .then((r) => setLinked(r.site))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  const load = useCallback(() => {
    getSites(q, kind)
      .then((r) => {
        setSites(r.sites);
        setSuggestions(r.suggestions);
        setKinds(r.kinds);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [q, kind]);

  useEffect(() => {
    const id = setTimeout(load, q ? 250 : 0);
    return () => clearTimeout(id);
  }, [load, q]);

  const save = () => {
    if (!draft) return;
    const done = () => {
      setDraft(null);
      setEditing(null);
      load();
    };
    const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e));
    if (editing) updateSite(editing, draft).then(done).catch(fail);
    else addSite({ ...draft }).then((made) => (inProject && project ? setProjectLink("site", made.id, project.id, true).then((r) => setLinked(r.site)) : undefined)).then(done).catch(fail);
  };

  /** Adds many at once: each is kept with its address and name (what it is for can be filled in afterwards, from the site's Edit). The report says how many went in. */
  const addMany = async (items: { url: string; title: string }[]) => {
    setAdding(true);
    setMessage(null);
    let added = 0;
    let failed = 0;
    for (const item of items) {
      try {
        const made = await addSite({ ...EMPTY, url: item.url, title: item.title });
        if (inProject && project) setLinked((await setProjectLink("site", made.id, project.id, true)).site);
        added++;
      } catch {
        failed++; // already there, or not an address
      }
    }
    setAdding(false);
    setMessage(failed ? t("{n} added, {m} could not be added (already kept, or not an address).", { n: added, m: failed }) : t("{n} added.", { n: added }));
    setPicked(new Set());
    setBulk(null);
    load();
  };

  const visit = (s: Site) => {
    openSite(s.id).catch(() => undefined); // counted as a use; the page opens either way
    window.open(s.url, "_blank", "noopener,noreferrer");
    setTimeout(load, 600);
  };

  const field = (label: string, value: string, onChange: (v: string) => void, placeholder = "") => (
    <label className="block text-sm">
      <span className="text-soft">{label}</span>
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className={`${inputCls} mt-1 w-full`} />
    </label>
  );

  return (
    <div className="space-y-5">
      {error && <div className={alertError}>{error}</div>}

      <div className="flex flex-wrap items-center gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Search the directory")} aria-label={t("Search the directory")} className={`${inputCls} w-64`} />
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label={t("Kind")} className={inputCls}>
          <option value="">{t("All")}</option>
          {kinds.map((k) => (
            <option key={k} value={k}>
              {t(KIND_LABEL[k] ?? k)}
            </option>
          ))}
        </select>
        <button type="button" className={`${btnSmall} ml-auto`} onClick={() => (setEditing(null), setDraft(EMPTY))}>
          {t("Add a website")}
        </button>
        <button type="button" className={btnSmall} onClick={() => setBulk(bulk === null ? "" : null)} aria-expanded={bulk !== null}>
          {t("Add several")}
        </button>
      </div>
      {message && <p className="text-xs text-soft">{message}</p>}

      {bulk !== null && (
        <div className={`${cardBox} space-y-2`}>
          <p className="text-sm font-medium">{t("Add several websites at once")}</p>
          <p className="text-xs text-soft">{t("One site per line: the address or host, then a name if you like. Lines that start with # are skipped.")}</p>
          <textarea
            value={bulk}
            onChange={(e) => setBulk(e.target.value)}
            rows={6}
            placeholder={"https://www.fda.gov FDA\nema.europa.eu EMA\nhttps://pubmed.ncbi.nlm.nih.gov PubMed"}
            aria-label={t("Add several websites at once")}
            className={`${inputCls} w-full font-mono text-xs`}
          />
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className={btnSmall} disabled={adding || parseSiteLines(bulk).length === 0} onClick={() => void addMany(parseSiteLines(bulk))}>
              {adding ? t("Adding…") : t("Add {n} websites", { n: parseSiteLines(bulk).length })}
            </button>
            <button type="button" className={btnSmall} onClick={() => setBulk(null)}>
              {t("Cancel")}
            </button>
          </div>
        </div>
      )}

      {draft && (
        <div className={`${cardBox} space-y-3`}>
          {field(t("Web address"), draft.url, (v) => setDraft({ ...draft, url: v }), "https://")}
          {field(t("Name"), draft.title, (v) => setDraft({ ...draft, title: v }))}
          <label className="block text-sm">
            <span className="text-soft">{t("What it is for")}</span>
            <textarea
              value={draft.note}
              onChange={(e) => setDraft({ ...draft, note: e.target.value })}
              rows={3}
              placeholder={t("What the site is for, what to find there, anything that makes it hard to open.")}
              className={`${inputCls} mt-1 w-full`}
            />
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            {field(t("Tags (comma separated)"), draft.tags, (v) => setDraft({ ...draft, tags: v }))}
            <label className="block text-sm">
              <span className="text-soft">{t("Kind")}</span>
              <select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value })} className={`${inputCls} mt-1 w-full`}>
                <option value="">{t("Not set")}</option>
                {kinds.map((k) => (
                  <option key={k} value={k}>
                    {t(KIND_LABEL[k] ?? k)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="flex gap-2">
            <button type="button" className={btnSmall} onClick={save} disabled={!draft.url.trim()}>
              {t("Save")}
            </button>
            <button type="button" className={btnSmall} onClick={() => (setDraft(null), setEditing(null))}>
              {t("Cancel")}
            </button>
          </div>
        </div>
      )}

      {!sites && !error && <p className="text-sm text-soft">{t("Loading…")}</p>}
      {sites && sites.length === 0 && <p className="text-sm text-soft">{q || kind ? t("No matching sites.") : t("No websites kept yet. Add the ones you come back to, or ask the agent to remember a site.")}</p>}
      {inProject && project && (sites ?? []).some((s) => !linked.includes(s.id)) && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <label htmlFor="site-from-master" className="text-soft">
            {t("Add from the master library")}
          </label>
          <select id="site-from-master" value="" onChange={(e) => e.target.value && link(e.target.value, true)} className={inputCls}>
            <option value="">{t("Choose a website…")}</option>
            {(sites ?? [])
              .filter((s) => !linked.includes(s.id))
              .map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title || s.host}
                </option>
              ))}
          </select>
        </div>
      )}
      {inProject && sites && sites.length > 0 && !sites.some((s) => linked.includes(s.id)) && <p className="text-sm text-soft">{t("This project uses no website yet. Add one from the master library, or add a new one here.")}</p>}
      {sites && sites.length > 0 && <h2 className="text-sm font-medium">{t("Saved websites")}</h2>}
      <ul className="grid gap-2 lg:grid-cols-2">
        {(sites ?? [])
          .filter((s) => !inProject || linked.includes(s.id))
          .map((s) => (
            <li
              key={s.id}
              className="flex items-center gap-2 rounded-lg border border-line bg-card px-3 py-2"
              title={[s.note, s.tags.join(", "), s.source_prompt ? t("Found for: {q}", { q: s.source_prompt }) : ""].filter(Boolean).join("\n") || s.url}
            >
              <div className="min-w-0 flex-1">
                <div className="flex min-w-0 items-center gap-1.5">
                  <button type="button" onClick={() => visit(s)} className="min-w-0 truncate text-left text-sm font-medium text-accent hover:underline">
                    {s.title || s.host}
                  </button>
                  {s.kind && <span className="shrink-0 rounded bg-codebg px-1.5 py-px text-[11px] text-soft">{t(KIND_LABEL[s.kind] ?? s.kind)}</span>}
                  {s.added_by === "agent" && <span className="shrink-0 rounded bg-codebg px-1.5 py-px text-[11px] text-soft">{t("Kept by the agent")}</span>}
                </div>
                <p className="truncate text-xs text-soft">
                  {s.host} · {t("Read by the agent {a} times", { a: s.use.agent })}
                  {" · "}
                  {t("Opened by you {u} times", { u: s.use.user })}
                </p>
              </div>
              {!inProject && project && (
                <label className="flex shrink-0 items-center gap-1 text-xs text-soft" title={t("Used by project {name}", { name: project.name })}>
                  <input type="checkbox" checked={linked.includes(s.id)} onChange={(e) => link(s.id, e.target.checked)} />
                  {t("Project")}
                </label>
              )}
              <div className="flex shrink-0 gap-1">
                <button
                  type="button"
                  className={btnSmall}
                  onClick={() => (setEditing(s.id), setDraft({ url: s.url, title: s.title, note: s.note, tags: s.tags.join(", "), kind: s.kind }))}
                >
                  {t("Edit")}
                </button>
                {inProject ? (
                  <button type="button" className={btnSmall} onClick={() => link(s.id, false)}>
                    {t("Take out of the project")}
                  </button>
                ) : (
                  <button
                    type="button"
                    className={btnSmall}
                    onClick={() => {
                      if (window.confirm(t("Move this site to the trash? You can bring it back from there."))) deleteSite(s.id).then(load).catch((e) => setError(e instanceof Error ? e.message : String(e)));
                    }}
                  >
                    {t("Delete")}
                  </button>
                )}
              </div>
            </li>
          ))}
      </ul>

      {suggestions.length > 0 && !q && !kind && (
        <section className={`${cardBox} space-y-2`}>
          <h2 className="text-sm font-medium">{t("Sites the agent keeps using")}</h2>
          <p className="text-xs text-soft">{t("These are not in the directory yet. Add the ones worth keeping, one at a time with a note on what they are for, or tick several and add them at once.")}</p>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <button type="button" className={btnSmall} onClick={() => setPicked(new Set(suggestions.map((x) => x.host)))}>
              {t("Select all")}
            </button>
            <button type="button" className={btnSmall} onClick={() => setPicked(new Set(suggestions.filter((x) => !picked.has(x.host)).map((x) => x.host)))}>
              {t("Invert selection")}
            </button>
            <button type="button" className={btnSmall} disabled={picked.size === 0} onClick={() => setPicked(new Set())}>
              {t("Clear")}
            </button>
            <span className="text-soft">{t("{n} selected", { n: picked.size })}</span>
            <button
              type="button"
              className={`${btnSmall} ml-auto`}
              disabled={picked.size === 0 || adding}
              onClick={() => void addMany(suggestions.filter((x) => picked.has(x.host)).map((x) => ({ url: `https://${x.host}`, title: x.host })))}
            >
              {adding ? t("Adding…") : t("Add the selected ({n})", { n: picked.size })}
            </button>
          </div>
          <ul className="divide-y divide-line">
            {suggestions.map((s) => (
              <li key={s.host} className="flex flex-wrap items-center gap-3 py-1.5 text-sm">
                <input
                  type="checkbox"
                  checked={picked.has(s.host)}
                  onChange={(e) =>
                    setPicked((prev) => {
                      const next = new Set(prev);
                      if (e.target.checked) next.add(s.host);
                      else next.delete(s.host);
                      return next;
                    })
                  }
                  aria-label={t("Select {name}", { name: s.host })}
                />
                <span className="font-mono text-xs">{s.host}</span>
                <span className="text-xs text-soft">
                  {t("read {n} times, {rate}% worked", { n: s.uses, rate: Math.round(s.success_rate * 100) })}
                </span>
                <button type="button" className={`${btnSmall} ml-auto`} onClick={() => (setEditing(null), setDraft({ ...EMPTY, url: `https://${s.host}`, title: s.host }))}>
                  {t("Add")}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
