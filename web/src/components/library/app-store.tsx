"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  addMcp,
  connectAppStore,
  connectFreeMcpServers,
  getAppStore,
  probeAppStore,
  setMcpEnabled,
  testMcp,
  type AppStore,
  type AppStoreItem,
  type AppStoreSource,
  type McpProbeResult,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { btnSmall, cardBox, chipBox, chipWarn, inputCls } from "@/components/settings/ui";

// The connected-apps store (PLAN.md P9): the vendors' own remote servers, grouped by category. Each card connects in the way its server
// allows: one step (the app registers itself, then the sign-in opens), a client the researcher sets up first, a key the vendor gives, or
// nothing to sign in to. Below the cards: the sources library (where to find more apps) and a form to add an address by hand.

type LocalizedCategory = AppStore["categories"][number] & { title_en?: string };
type LocalizedPack = AppStore["packs"][number] & { title_en?: string; what_en?: string; skill_en?: string };
type LocalizedItem = AppStoreItem & {
  name_en?: string;
  vendor_en?: string;
  description_en?: string;
  capabilities_en?: string;
  note_en?: string;
};
type LocalizedSource = AppStoreSource & { name_en?: string; what_en?: string };
type LocalizedStore = Omit<AppStore, "categories" | "packs" | "items" | "sources"> & {
  note_en?: string;
  categories: LocalizedCategory[];
  packs: LocalizedPack[];
  items: LocalizedItem[];
  sources: LocalizedSource[];
};

/** The button and the state label of one card, from its state. */
function actionFor(item: AppStoreItem, t: (s: string) => string): { label: string; disabled: boolean } {
  switch (item.state) {
    case "connected":
      return { label: t("Connected"), disabled: true };
    case "needs_sign_in":
      return { label: t("Sign in"), disabled: false };
    case "needs_client":
      return { label: t("Set up first"), disabled: false };
    default:
      return { label: t("Connect"), disabled: false };
  }
}

/** The label of a source: a community directory, or how far an official address has been checked. */
function sourceLabel(s: AppStoreSource, t: (s: string) => string): string {
  if (s.kind === "community") return t("Community directory");
  if (s.status === "verified") return t("Verified");
  if (s.status === "pending") return t("To check");
  return t("No official address found");
}

function SourcesLibrary({ sources }: { sources: LocalizedSource[] }) {
  const { t, lang } = useI18n();
  if (sources.length === 0) return null;
  return (
    <div className="space-y-3">
      <div>
        <h3 className="text-sm font-medium">{t("Where to find more apps")}</h3>
        <p className="text-xs text-soft">
          {t("Each source says how far its address was checked. Community directories list many servers: check the vendor and the address before adding one.")}
        </p>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {sources.map((s) => (
          <div key={s.id} className={`space-y-1.5 ${cardBox}`}>
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 text-sm font-medium">{lang === "en" && s.name_en ? s.name_en : s.name}</div>
              <span className={`${chipBox} shrink-0 text-[11px] ${s.status === "none" || s.status === "pending" ? "border-warn text-warn" : ""}`}>
                {sourceLabel(s, t)}
              </span>
            </div>
            <p className="text-xs text-ink">{lang === "en" && s.what_en ? s.what_en : s.what}</p>
            <a href={s.url} target="_blank" rel="noreferrer" className="text-xs text-accent underline">
              {t("Open")}
            </a>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Adds an address the researcher has by hand, then tries it, and switches it on when it answers. */
function ManualAdd({ onAdded }: { onAdded: () => void }) {
  const { t } = useI18n();
  const empty = { name: "", url: "", key: "", header: "", note: "" };
  const [form, setForm] = useState(empty);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const set = (k: keyof typeof empty, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const submit = async () => {
    setBusy(true);
    setMsg("");
    try {
      const added = await addMcp({
        name: form.name.trim() || form.url.trim(),
        url: form.url.trim(),
        key: form.key.trim(),
        header: form.header.trim() || "Authorization",
        note: form.note.trim(),
      });
      setForm(empty);
      onAdded();
      try {
        const r = await testMcp(added.id);
        if (r.ok) {
          await setMcpEnabled(added.id, true);
          setMsg(t("Added and connected."));
        } else {
          setMsg(t("Added, but it did not answer. It is kept in Settings, so you can check it there."));
        }
      } catch (e) {
        setMsg(`${t("Added, but it did not answer. It is kept in Settings, so you can check it there.")} ${e instanceof Error ? e.message : String(e)}`);
      }
      onAdded();
    } catch (e) {
      setMsg(`${t("Could not add it.")} ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className={`space-y-3 ${cardBox}`}>
      <div>
        <h3 className="text-sm font-medium">{t("Add an app by hand")}</h3>
        <p className="text-xs text-soft">
          {t("For an address from the sources above, or one of your own. The address must start with https://, and the key is kept in the encrypted store.")}
        </p>
      </div>
      <div className="grid gap-2 md:grid-cols-2">
        <input value={form.name} onChange={(e) => set("name", e.target.value)} placeholder={t("Name")} aria-label={t("Name")} className={inputCls} />
        <input
          value={form.url}
          onChange={(e) => set("url", e.target.value)}
          placeholder={t("Address (https://…)")}
          aria-label={t("Address (https://…)")}
          className={inputCls}
        />
        <input
          type="password"
          value={form.key}
          onChange={(e) => set("key", e.target.value)}
          placeholder={t("Key (optional)")}
          aria-label={t("Key (optional)")}
          autoComplete="off"
          className={inputCls}
        />
        <input
          value={form.header}
          onChange={(e) => set("header", e.target.value)}
          placeholder={t("Header (optional)")}
          aria-label={t("Header (optional)")}
          className={inputCls}
        />
        <input
          value={form.note}
          onChange={(e) => set("note", e.target.value)}
          placeholder={t("Note (optional)")}
          aria-label={t("Note (optional)")}
          className={`${inputCls} md:col-span-2`}
        />
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy || !form.url.trim()} onClick={submit} className={`${btnSmall} disabled:opacity-50`}>
          {t("Add and connect")}
        </button>
        {msg && <span className="text-xs text-soft">{msg}</span>}
      </div>
    </section>
  );
}

export function AppStorePanel() {
  const { t, lang } = useI18n();
  const [store, setStore] = useState<LocalizedStore | null>(null);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState<"app" | "database">("app");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<Record<string, string>>({});
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [probing, setProbing] = useState(false);
  const [connectingFree, setConnectingFree] = useState(false);
  const [probeMap, setProbeMap] = useState<Record<string, McpProbeResult>>({});
  const [probeSummary, setProbeSummary] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    getAppStore()
      .then((s) => {
        setStore(s as LocalizedStore);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const byId = useMemo(() => new Map((store?.items ?? []).map((i) => [i.id, i] as const)), [store]);
  const packs = store?.packs ?? [];

  // Apps and databases are two lists: a database or a literature source is not an app to connect, and the other way round.
  const kindCats = useMemo(
    () => new Set((store?.categories ?? []).filter((c) => (c.kind ?? "app") === kind).map((c) => c.id)),
    [store, kind],
  );
  const items = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (store?.items ?? []).filter(
      (i) =>
        kindCats.has(i.category) &&
        (!category || i.category === category) &&
        (!q || `${i.name} ${i.name_en ?? ""} ${i.vendor} ${i.vendor_en ?? ""} ${i.description} ${i.description_en ?? ""}`.toLowerCase().includes(q)),
    );
  }, [store, query, category, kindCats]);

  const connect = async (item: LocalizedItem) => {
    setBusy(item.id);
    setMsg((m) => ({ ...m, [item.id]: "" }));
    try {
      const r = await connectAppStore(item.id, keys[item.id] ?? "");
      if (r.status === "sign_in" && r.url) {
        window.open(r.url, "_blank", "noopener");
        setMsg((m) => ({ ...m, [item.id]: t("Finish the sign-in in the new page, then press refresh here.") }));
      } else if (r.status === "needs_client") {
        const noteText = lang === "en" && item.note_en ? item.note_en : r.message;
        setMsg((m) => ({ ...m, [item.id]: noteText || t("Set up the client first; the note explains how.") }));
      } else if (r.status === "needs_key") {
        const noteText = lang === "en" && item.note_en ? item.note_en : r.message;
        setMsg((m) => ({ ...m, [item.id]: noteText || t("Enter the key first.") }));
      } else if (r.status === "failed") {
        setMsg((m) => ({ ...m, [item.id]: `${t("Could not connect.")} ${r.message}` }));
      } else {
        setKeys((k) => ({ ...k, [item.id]: "" })); // a stored key is not kept on the page
        setMsg((m) => ({ ...m, [item.id]: t("Connected.") }));
      }
    } catch (e) {
      setMsg((m) => ({ ...m, [item.id]: `${t("Could not connect.")} ${e instanceof Error ? e.message : String(e)}` }));
    } finally {
      setBusy(null);
      load();
    }
  };

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("Search apps")} className={`${inputCls} flex-1`} />
        <button type="button" onClick={load} className="rounded-md border border-line px-2.5 py-1 text-xs text-soft hover:text-ink">
          {t("Refresh")}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-2" role="tablist">
          {(["app", "database"] as const).map((k) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={kind === k}
              onClick={() => {
                setKind(k);
                setCategory("");
              }}
              className={`rounded-md border px-3 py-1.5 text-sm ${kind === k ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
            >
              {k === "app" ? t("Apps") : t("Databases and literature")}
            </button>
          ))}
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={probing}
            onClick={async () => {
              setProbing(true);
              setProbeSummary("");
              try {
                const res = await probeAppStore();
                const map: Record<string, McpProbeResult> = {};
                for (const r of res.results) map[r.id] = r;
                setProbeMap(map);
                setProbeSummary(
                  t("Live probe complete: {live}/5 zero-auth bio MCPs online · {reach}/{total} reachable", {
                    live: res.verified_zero_auth_live,
                    reach: res.reachable,
                    total: res.total,
                  }),
                );
              } catch (e) {
                setError(e instanceof Error ? e.message : String(e));
              } finally {
                setProbing(false);
              }
            }}
            className={btnSmall}
          >
            {probing ? t("Probing…") : t("Live-probe all MCPs")}
          </button>
          <button
            type="button"
            disabled={connectingFree}
            onClick={async () => {
              setConnectingFree(true);
              setProbeSummary("");
              try {
                const res = await connectFreeMcpServers();
                setProbeSummary(
                  t("Connected {n}/{total} zero-auth biomedical MCP servers.", {
                    n: res.connected,
                    total: res.total,
                  }),
                );
                await load();
              } catch (e) {
                setError(e instanceof Error ? e.message : String(e));
              } finally {
                setConnectingFree(false);
              }
            }}
            className={`${btnSmall} border-accent/50 bg-accent-soft text-accent`}
          >
            {connectingFree ? t("Connecting…") : t("Connect 5 free bio MCPs")}
          </button>
        </div>
      </div>
      {probeSummary && <p className="rounded-md border border-emerald-500/30 bg-emerald-500/5 px-3 py-1.5 text-xs text-ink">{probeSummary}</p>}
      <div className="flex flex-wrap gap-1.5">
        <button
          type="button"
          onClick={() => setCategory("")}
          className={`rounded-full border px-3 py-1 text-xs ${category === "" ? "border-accent text-accent" : "border-line text-soft"}`}
        >
          {t("All")}
        </button>
        {(store?.categories ?? []).filter((c) => (c.kind ?? "app") === kind).map((c) => (
          <button
            key={c.id}
            type="button"
            onClick={() => setCategory(c.id)}
            className={`rounded-full border px-3 py-1 text-xs ${category === c.id ? "border-accent text-accent" : "border-line text-soft"}`}
          >
            {lang === "en" && c.title_en ? c.title_en : c.title}
          </button>
        ))}
      </div>
      {error && <p className="text-sm text-warn">{error}</p>}
      {(lang === "en" && store?.note_en ? store.note_en : store?.note) && (
        <p className="text-xs text-soft">{lang === "en" && store?.note_en ? store.note_en : store?.note}</p>
      )}
      {packs.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-medium">{t("Life packs")}</h3>
          <div className="grid gap-3 md:grid-cols-2">
            {packs.map((p) => (
              <div key={p.id} className={`space-y-2 ${cardBox}`}>
                <div className="text-sm font-medium">{lang === "en" && p.title_en ? p.title_en : p.title}</div>
                <p className="text-xs text-ink">
                  {t("What it can do")}：{lang === "en" && p.what_en ? p.what_en : p.what}
                </p>
                <p className="text-xs text-soft">
                  {t("How the agent uses it")}：{lang === "en" && p.skill_en ? p.skill_en : p.skill}
                </p>
                <div className="flex flex-wrap gap-2">
                  {p.members.map((mid) => {
                    const it = byId.get(mid);
                    if (!it) return null;
                    const act = actionFor(it, t);
                    return (
                      <button
                        key={mid}
                        type="button"
                        disabled={act.disabled || busy === mid}
                        onClick={() => connect(it)}
                        className={`${btnSmall} disabled:opacity-50`}
                      >
                        {lang === "en" && it.name_en ? it.name_en : it.name} · {act.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {items.map((item) => {
          const act = actionFor(item, t);
          const needsKey = item.auth === "key" && item.state !== "connected";
          const keyMissing = needsKey && !(keys[item.id] ?? "").trim();
          const itemName = lang === "en" && item.name_en ? item.name_en : item.name;
          const itemVendor = lang === "en" && item.vendor_en ? item.vendor_en : item.vendor;
          const itemDesc = lang === "en" && item.description_en ? item.description_en : item.description;
          const itemCaps = lang === "en" && item.capabilities_en ? item.capabilities_en : item.capabilities;
          const itemNote = lang === "en" && item.note_en ? item.note_en : item.note;
          return (
            <div key={item.id} className={`space-y-2 ${cardBox}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 text-sm font-medium">
                    <span>{itemName}</span>
                    {probeMap[item.id] && (
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[10px] font-normal ${
                          probeMap[item.id].status === "verified_live"
                            ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                            : probeMap[item.id].reachable
                              ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                              : "bg-red-500/15 text-red-700 dark:text-red-300"
                        }`}
                      >
                        {probeMap[item.id].status === "verified_live"
                          ? `● ${t("verified_live")} · ${probeMap[item.id].latency_ms}ms`
                          : probeMap[item.id].reachable
                            ? `${t(probeMap[item.id].status)} · ${probeMap[item.id].latency_ms}ms`
                            : t("unreachable")}
                      </span>
                    )}
                  </div>
                  <div className="truncate text-xs text-soft">
                    {itemVendor} · {itemDesc}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={act.disabled || busy === item.id || keyMissing}
                  onClick={() => connect(item)}
                  className={`shrink-0 ${btnSmall} disabled:opacity-50`}
                >
                  {act.label}
                </button>
              </div>
              {needsKey && (
                <input
                  type="password"
                  value={keys[item.id] ?? ""}
                  onChange={(e) => setKeys((k) => ({ ...k, [item.id]: e.target.value }))}
                  placeholder={t("Paste the key")}
                  aria-label={`${itemName}: ${t("Paste the key")}`}
                  autoComplete="off"
                  className={inputCls}
                />
              )}
              {itemCaps && (
                <p className="text-xs text-ink">
                  {t("What it can do")}：{itemCaps}
                </p>
              )}
              <div className="flex flex-wrap gap-1.5 text-[11px]">
                <span className={chipBox}>{item.changes_data ? t("Changes data") : t("Read only")}</span>
                <span className={item.sends_outside ? chipWarn : chipBox}>
                  {item.sends_outside ? t("Can send outside") : t("Does not send outside")}
                </span>
                <span className={chipBox}>
                  {item.auth === "dcr"
                    ? t("One click")
                    : item.auth === "client"
                      ? t("Needs a client")
                      : item.auth === "key"
                        ? t("Needs a key")
                        : t("No sign-in")}
                </span>
              </div>
              {itemNote && (item.state === "needs_client" || needsKey) && <p className="text-xs text-soft">{itemNote}</p>}
              {msg[item.id] && <p className="text-xs text-soft">{msg[item.id]}</p>}
              <a href={item.source} target="_blank" rel="noreferrer" className="text-xs text-accent underline">
                {t("Vendor's page")}
              </a>
            </div>
          );
        })}
        {store && items.length === 0 && <p className="text-sm text-soft">{t("No app matches.")}</p>}
      </div>
      {store && <p className="text-xs text-soft">{t("Checked on {date}", { date: store.checked_on })}</p>}
      {store && <SourcesLibrary sources={store.sources ?? []} />}
      <ManualAdd onAdded={load} />
    </section>
  );
}
