"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import {
  addCommunityConnector,
  connectCommunityConnector,
  disconnectMcpOAuth,
  getMcpOAuth,
  putMcpOAuth,
  startMcpOAuth,
  type McpOAuthStatus,
  addMcp,
  checkPlugin,
  getCommunityConnectors,
  getPatentKeys,
  getPlugins,
  removeMcp,
  savePluginSettings,
  setConnectorAlways,
  setLensToken,
  setPluginEnabled,
  type CommunityConnectors,
  type PatentKeysState,
  type PluginItem,
  type PluginSetting,
  type PluginsState,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { UseBadge } from "@/components/library/use-badge";
import { Toggle, inputCls, btnSmall, cardBox } from "@/components/settings/ui";
import { LibraryCard } from "@/components/library/library-card";

/** One category of connectors, shown as its own tab on the Skills page. */
export type ConnectorKind = "database" | "knowledge" | "connectors" | "capabilities";

/**
 * The connectors of one category, as a grid of cards: research databases, knowledge sources, and the connectors (remote servers and
 * community entries). Each card has its switch, its check, and the credential it needs. Nothing here is listed in one long column.
 */
/** `hide`: the ids and addresses of the apps the apps page already shows as its own cards, so that each app appears once. */
export function ConnectorsPanel({ kind, hide = [] }: { kind: ConnectorKind; hide?: string[] }) {
  const { t } = useI18n();
  const [state, setState] = useState<PluginsState | null>(null);
  const [community, setCommunity] = useState<CommunityConnectors | null>(null);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [addresses, setAddresses] = useState<Record<string, string>>({});  // the address a server needs, typed by the user
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);  // the one item whose details are open (level two)

  const load = useCallback(async () => {
    try {
      setState(await getPlugins());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadCommunity = useCallback(() => {
    getCommunityConnectors()
      .then(setCommunity)
      .catch(() => setCommunity({ note: "", entries: [] }));
  }, []);

  useEffect(() => {
    load();
    loadCommunity();
  }, [load, loadCommunity]);

  /** Run one action on a card: show the error, and reload the list either way. */
  const act = async (id: string, fn: () => Promise<unknown>) => {
    setBusy(id);
    try {
      await fn();
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
      await load();
      loadCommunity();
    }
  };

  const toggle = (p: PluginItem, on: boolean) => act(p.id, () => setPluginEnabled(p.id, on));

  /** Allow a database in automatic tasks too (they cannot ask, so this is the consent they need). */
  const allowAuto = (p: PluginItem, on: boolean) => act(p.id, () => setConnectorAlways(p.id, on));

  const check = (p: PluginItem) => act(p.id, () => checkPlugin(p.id));

  const addPreset = (p: PluginItem) =>
    act(p.id, async () => {
      const address = p.needs_address ? (addresses[p.id] ?? "").trim() : (p.url ?? "");
      await addMcp({ name: p.title, url: address, key: keys[p.id] ?? "", header: "Authorization", note: p.note ?? "", preset_id: p.id });
      setKeys((cur) => ({ ...cur, [p.id]: "" }));  // the key is in the store now; the page keeps no copy
      setAddresses((cur) => ({ ...cur, [p.id]: "" }));
    });

  /** The one word that says what an item is doing. A missing address or token is said, not shown as On. */
  const stateNeeds = (p: PluginItem) => (p.kind === "mcp" && !p.added) || (!!p.requires && p.requirement_met === false);
  const stateLabel = (p: PluginItem) => {
    if (p.kind === "mcp" && !p.added) return p.needs_address ? t("Address needed") : t("Not added");
    if (p.requires && p.requirement_met === false) return t("Needs token");
    return p.enabled ? t("On") : t("Off");
  };

  const removeServer = (p: PluginItem) => {
    if (window.confirm(t("Remove this server and its key from this computer?"))) act(p.id, () => removeMcp(p.id));
  };

  // One click adds a community connector and tries it; a server that asks for a key shows one field, and the key is saved once.
  const [needKey, setNeedKey] = useState<Record<string, boolean>>({});
  const [keyFor, setKeyFor] = useState<Record<string, string>>({});
  const [connectErr, setConnectErr] = useState<Record<string, string>>({});
  const runCommunity = async (id: string, fn: () => Promise<{ needs_key: boolean; error: string }>) => {
    setBusy(id);
    try {
      const r = await fn();
      setNeedKey((n) => ({ ...n, [id]: r.needs_key }));
      setConnectErr((c) => ({ ...c, [id]: r.error || "" }));
      setKeyFor((k) => ({ ...k, [id]: "" }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
      await load();
      loadCommunity();
    }
  };
  const addCommunityItem = (id: string) => runCommunity(id, () => addCommunityConnector(id));
  const connectCommunityItem = (id: string) => runCommunity(id, () => connectCommunityConnector(id, keyFor[id] ?? ""));

  const rows = (k: PluginItem["kind"]) => (state?.plugins ?? []).filter((p) => p.kind === k && !(k === "mcp" && hide.includes(p.id)));

  const result = (p: PluginItem) => {
    if (!p.check) return <span className="text-xs text-soft">{t("Not checked yet")}</span>;
    if (p.check.ok === true) return <span className="text-xs text-accent">{t("Working")}</span>;
    if (p.check.ok === false) return <span className="text-xs text-warn">{t("Not working")}</span>;
    return <span className="text-xs text-soft">{t("Needs setup")}</span>;
  };

  /** The one-line summary of an item, shown in its row. */
  const summary = (p: PluginItem) =>
    p.kind === "database"
      ? `${p.tools.slice(0, 4).join(", ")}${p.tools.length > 4 ? ` +${p.tools.length - 4}` : ""}`
      : p.kind === "knowledge"
        ? `${p.count ?? 0} ${t("items")} · ${p.description}`
        : p.kind === "capability"
          ? `${t("Version {v}", { v: p.version ?? "" })} · ${p.tools.join(", ")}`
          : p.url || (p.needs_address ? t("Address needed") : "");

  /** Level one: a row with its state; a click opens the card (level two) under it. */
  const item = (p: PluginItem) => (
    <div key={p.id} className="border-b border-line last:border-b-0">
      <button
        type="button"
        onClick={() => setOpenId(openId === p.id ? null : p.id)}
        aria-expanded={openId === p.id}
        className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-paper"
      >
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{p.title}</span>
          <span className="block truncate text-xs text-soft">{summary(p)}</span>
          {p.enabled && (p.kind === "mcp" ? <UseBadge kind="mcp" prefix={`${p.id}/`} /> : <UseBadge kind={["database", "func", "tool", "library", "paper", "memory"]} names={p.tools} />)}
        </span>
        <span className={`shrink-0 text-xs ${stateNeeds(p) || !p.enabled ? "text-soft" : "text-accent"}`}>{stateLabel(p)}</span>
        <span className="shrink-0 text-soft" aria-hidden>
          {openId === p.id ? "−" : "›"}
        </span>
      </button>
      {openId === p.id && <div className="px-4 pb-4">{p.kind === "capability" ? capabilityDetail(p) : card(p)}</div>}
    </div>
  );

  /** Level two for a capability: what it is, its tools, its guidance, and the settings the user can change. */
  const capabilityDetail = (p: PluginItem) => (
    <div className={`space-y-3 ${cardBox}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-sm font-medium">{p.title}</div>
          <div className="text-xs text-soft">{t("Version {v}", { v: p.version ?? "" })}</div>
        </div>
        <Toggle checked={p.enabled} onChange={(on) => toggle(p, on)} label={p.enabled ? t("On") : t("Off")} />
      </div>
      <p className="text-xs text-soft">{p.description}</p>
      <p className="text-xs">
        <span className="text-soft">{t("Tools")}: </span>
        {p.tools.join(", ")}
      </p>
      {p.skill && <p className="text-xs text-soft">{t("Guidance: the built-in skill '{id}' in the Skills list.", { id: `${p.id}-guide` })}</p>}
      <CapabilitySettings key={p.id} p={p} onSaved={load} />
    </div>
  );

  const card = (p: PluginItem) => (
    <div key={p.id} className={`space-y-2 ${cardBox}`}>

      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-sm font-medium">{p.title}</div>
          <div className="truncate text-xs text-soft">
            {p.kind === "database"
              ? `${p.tools.slice(0, 4).join(", ")}${p.tools.length > 4 ? ` +${p.tools.length - 4}` : ""}`
              : p.kind === "knowledge"
                ? `${p.count ?? 0} ${t("items")} · ${p.description}`
                : `${p.url ?? ""}${p.key_hint ? ` · ${t("key")} ${p.key_hint}` : ""}`}
          </div>
        </div>
        {(p.kind !== "mcp" || p.added) && <Toggle checked={p.enabled} onChange={(on) => toggle(p, on)} label={stateLabel(p)} />}
      </div>

      {p.kind === "mcp" && !p.added && (
        <div className="space-y-2">
          {p.needs_address && p.note && <p className="text-xs text-soft">{p.note}</p>}
          <div className="flex flex-wrap items-center gap-2">
            {p.needs_address && (
              <input
                value={addresses[p.id] ?? ""}
                onChange={(e) => setAddresses({ ...addresses, [p.id]: e.target.value })}
                placeholder={t("Address of your server (https://…)")}
                aria-label={t("Address of your server (https://…)")}
                autoComplete="off"
                className={`${inputCls} min-w-[16rem] flex-1`}
              />
            )}
            <input
              type="password"
              autoComplete="off"
              value={keys[p.id] ?? ""}
              onChange={(e) => setKeys({ ...keys, [p.id]: e.target.value })}
              placeholder={t("Key (stored on this computer only)")}
              className={`${inputCls} min-w-[12rem] flex-1`}
            />
            <button
              type="button"
              onClick={() => addPreset(p)}
              disabled={busy === p.id || (!!p.needs_address && !(addresses[p.id] ?? "").trim())}
              className={`${btnSmall} disabled:opacity-50`}
            >
              {t("Add")}
            </button>
          </div>
        </div>
      )}

      {p.kind === "knowledge" && p.requires === "notion_token" && p.requirement_met === false && (
        <p className="text-xs text-soft">{t("Needs a Notion token: connect it in the Notion card on the Knowledge page.")}</p>
      )}

      {(p.kind === "database" || p.kind === "mcp") && (p.kind === "database" || p.added) && (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => check(p)}
            disabled={busy === p.id || (p.requires !== undefined && p.requirement_met === false)}
            className={`${btnSmall} disabled:opacity-50`}
          >
            {busy === p.id ? t("Checking…") : t("Check")}
          </button>
          {result(p)}
          {p.check?.detail && <span className="min-w-0 truncate text-xs text-soft">{p.check.detail}</span>}
          {p.kind === "mcp" && p.custom && (
            <button type="button" onClick={() => removeServer(p)} className="text-xs text-soft hover:text-warn">
              {t("Remove")}
            </button>
          )}
        </div>
      )}

      {p.kind === "database" && (
        <label className="flex items-center gap-2 text-xs text-soft">
          <input type="checkbox" checked={!!p.always} disabled={!p.enabled} onChange={(e) => allowAuto(p, e.target.checked)} />
          {t("Allow in automatic tasks too")}
        </label>
      )}

      {p.kind === "database" && p.requires === "lens_token" && <LensToken onChanged={load} />}
    </div>
  );

  return (
    <div className="space-y-6">
      {error && <p className="text-sm text-warn">{error}</p>}
      {!state && !error && <p className="text-sm text-soft">{t("Loading…")}</p>}

      {kind === "database" && (
        <Section
          title={t("Research databases")}
          hint={t("Research databases the agent calls directly. A switch off stops the agent using that database; Check runs one small, known query.")}
        >
          <div className="overflow-hidden rounded-xl border border-line bg-card">{rows("database").map(item)}</div>
        </Section>
      )}

      {kind === "knowledge" && (
        <>
          <Section
            title={t("Knowledge sources")}
            hint={t("Sources the knowledge base searches. Switch one off and its items are not searched or listed.")}
          >
            <div className="overflow-hidden rounded-xl border border-line bg-card">{rows("knowledge").map(item)}</div>
          </Section>
          <LibraryCard />
        </>
      )}

      {kind === "capabilities" && (
        <Section
          title={t("Capabilities")}
          hint={t("What the agent can make: documents, presentations and videos. Each is a folder of its own, with its tools, its guidance and the settings you can change here.")}
        >
          <div className="overflow-hidden rounded-xl border border-line bg-card">{rows("capability").map(item)}</div>
        </Section>
      )}

      {kind === "connectors" && (
        <>
          <Section
            title={t("Remote servers")}
            hint={t("Remote tool servers the agent can call. Add the key where one is needed, then switch the server on and check it. A server is used only when it is on.")}
          >
            <div className="overflow-hidden rounded-xl border border-line bg-card">{rows("mcp").map(item)}</div>
            <McpAddForm onDone={load} />
            <McpOAuthForm servers={(state?.plugins ?? []).filter((p) => p.kind === "mcp").map((p) => ({ id: p.id, title: p.title }))} />
          </Section>
          {community && community.entries.some((e) => !hide.includes(e.id) && !hide.includes(e.url)) && (
            <Section
              title={t("Community connectors")}
              hint={t("Remote connectors the vendors publish. One click adds one and tries it: it is switched on when its server answers. If it asks for a key, enter it once here.")}
            >
              <div className="grid gap-3 md:grid-cols-2">
                {community.entries.filter((e) => !hide.includes(e.id) && !hide.includes(e.url)).map((e) => (
                  <div key={e.id} className={`space-y-2 ${cardBox}`}>
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="text-sm font-medium">{e.name}</div>
                        <div className="truncate text-xs text-soft">
                          {e.vendor} · {e.url}
                        </div>
                      </div>
                      {!e.added && (
                        <button
                          type="button"
                          onClick={() => addCommunityItem(e.id)}
                          disabled={busy === e.id}
                          className={`shrink-0 ${btnSmall} disabled:opacity-50`}
                        >
                          {t("Add")}
                        </button>
                      )}
                      {e.added && e.enabled && <span className="shrink-0 text-xs text-accent">{t("Connected")}</span>}
                    </div>
                    <p className="text-xs text-soft">{e.description}</p>
                    {e.added && !e.enabled && (
                      <div className="space-y-2">
                        {needKey[e.id] && <p className="text-xs text-warn">{t("Needs a key")}</p>}
                        <div className="flex gap-2">
                          <input
                            type="password"
                            value={keyFor[e.id] ?? ""}
                            onChange={(ev) => setKeyFor((k) => ({ ...k, [e.id]: ev.target.value }))}
                            placeholder={t("Key")}
                            className={inputCls}
                          />
                          <button
                            type="button"
                            onClick={() => connectCommunityItem(e.id)}
                            disabled={busy === e.id}
                            className={`shrink-0 ${btnSmall} disabled:opacity-50`}
                          >
                            {t("Connect")}
                          </button>
                        </div>
                        {connectErr[e.id] && (
                          <p className="text-xs text-warn">
                            {t("Could not connect.")} {connectErr[e.id]}
                          </p>
                        )}
                      </div>
                    )}
                    {e.key && <p className="text-xs text-soft">{e.key}</p>}
                    {e.status && <p className="text-xs text-soft">{e.status}</p>}
                    <a href={e.source} target="_blank" rel="noreferrer" className="text-xs text-accent underline">
                      {t("Vendor's page")}
                    </a>
                  </div>
                ))}
              </div>
              {community.note && <p className="text-xs text-soft">{community.note}</p>}
            </Section>
          )}
        </>
      )}

      {state && state.errors.length > 0 && (
        <div className="rounded-lg border border-warn/40 p-3 text-xs text-warn">
          <div className="font-medium">{t("Skipped plugin files")}</div>
          {state.errors.map((e) => (
            <div key={e} className="break-all">
              {e}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Section({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-sm font-medium">{title}</h2>
        <p className="text-xs text-soft">{hint}</p>
      </div>
      {children}
    </section>
  );
}

/** The Lens.org token for the patent database: saved on this computer, sent only to Lens.org. */
function LensToken({ onChanged }: { onChanged: () => void }) {
  const { t } = useI18n();
  const [state, setState] = useState<PatentKeysState | null>(null);
  const [value, setValue] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    getPatentKeys()
      .then(setState)
      .catch(() => setState(null));
  }, []);

  const save = async (v: string | null) => {
    setMsg(null);
    try {
      setState(await setLensToken(v));
      setValue("");
      setMsg(v ? t("Saved on this computer.") : t("Removed."));
      onChanged();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="space-y-2 rounded-md bg-codebg p-3 text-xs">
      <div className="text-soft">
        {t("Lens.org needs your own token (a free account at lens.org gives one for non-commercial use). It stays on this computer and is sent only to Lens.org.")}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="password"
          autoComplete="off"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={state?.lens.set ? state.lens.hint : t("Lens.org token")}
          className={`${inputCls} min-w-[12rem] flex-1`}
        />
        <button
          type="button"
          disabled={!value.trim()}
          onClick={() => save(value.trim())}
          className="rounded-md border border-line px-2.5 py-1 hover:border-accent disabled:opacity-50"
        >
          {t("Save token")}
        </button>
        {state?.lens.set && (
          <button type="button" onClick={() => save(null)} className="text-soft hover:text-warn">
            {t("Remove")}
          </button>
        )}
      </div>
      {msg && <p className="text-soft">{msg}</p>}
    </div>
  );
}

/** Add a server by hand: its name, address and key (stored on this computer only). Switched off until it is tested. */
/** Sign in to an MCP server with OAuth (P3-1): save the provider's addresses and the client, then sign in on the provider's own page. */
function McpOAuthForm({ servers }: { servers: { id: string; title: string }[] }) {
  const { t } = useI18n();
  const [sid, setSid] = useState("");
  const [st, setSt] = useState<McpOAuthStatus | null>(null);
  const [form, setForm] = useState({ auth_url: "", token_url: "", client_id: "", client_secret: "", scope: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!sid && servers.length) setSid(servers[0].id);
  }, [servers, sid]);
  const loadStatus = useCallback(() => {
    if (!sid) return;
    getMcpOAuth(sid)
      .then((s) => {
        setSt(s);
        setForm({ auth_url: s.auth_url, token_url: s.token_url, client_id: s.client_id, client_secret: "", scope: s.scope });
      })
      .catch(() => setSt(null));
  }, [sid]);
  useEffect(() => loadStatus(), [loadStatus]);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      loadStatus();
    }
  };
  if (servers.length === 0) return null;
  return (
    <div className="space-y-2 rounded-xl border border-dashed border-line p-4">
      <div className="text-sm font-medium">{t("Sign in with OAuth")}</div>
      <p className="text-xs text-soft">{t("For services that sign you in on their own page. Enter the client the provider gave you; the secret stays on this computer.")}</p>
      <select value={sid} onChange={(e) => setSid(e.target.value)} className={inputCls}>
        {servers.map((s) => (
          <option key={s.id} value={s.id}>
            {s.title}
          </option>
        ))}
      </select>
      <div className="grid gap-2 sm:grid-cols-2">
        <input value={form.auth_url} onChange={(e) => setForm({ ...form, auth_url: e.target.value })} placeholder={t("Sign-in address (https://…)")} className={inputCls} />
        <input value={form.token_url} onChange={(e) => setForm({ ...form, token_url: e.target.value })} placeholder={t("Token address (https://…)")} className={inputCls} />
        <input value={form.client_id} onChange={(e) => setForm({ ...form, client_id: e.target.value })} placeholder={t("Client ID")} className={inputCls} />
        <input
          type="password"
          value={form.client_secret}
          onChange={(e) => setForm({ ...form, client_secret: e.target.value })}
          placeholder={st?.secret_set ? t("Secret saved; leave blank to keep it") : t("Client secret")}
          className={inputCls}
        />
        <input value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })} placeholder={t("Scope (optional)")} className={`${inputCls} sm:col-span-2`} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy || !sid}
          onClick={() => run(async () => { await putMcpOAuth(sid, form); setMsg(t("Saved.")); })}
          className={`${btnSmall} disabled:opacity-50`}
        >
          {t("Save")}
        </button>
        <button
          type="button"
          disabled={busy || !st?.configured}
          onClick={() => run(async () => { const r = await startMcpOAuth(sid); window.open(r.url, "_blank", "noopener"); setMsg(t("Finish the sign-in in the new page, then come back here.")); })}
          className={`${btnSmall} disabled:opacity-50`}
        >
          {t("Sign in")}
        </button>
        {st?.connected && (
          <button
            type="button"
            disabled={busy}
            onClick={() => run(async () => { await disconnectMcpOAuth(sid); setMsg(t("Signed out.")); })}
            className="rounded-md px-2.5 py-1 text-xs text-soft hover:text-warn"
          >
            {t("Sign out")}
          </button>
        )}
        <span className="text-xs text-soft">{st?.connected ? t("Signed in") : t("Not signed in")}</span>
      </div>
      {msg && <p className="text-xs text-soft">{msg}</p>}
    </div>
  );
}

function McpAddForm({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const empty = { name: "", url: "", key: "", header: "Authorization" };
  const [form, setForm] = useState(empty);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  return (
    <form
      className="grid gap-2 rounded-xl border border-dashed border-line p-4 sm:grid-cols-2"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setMsg(null);
        try {
          await addMcp({ name: form.name, url: form.url, key: form.key, header: form.header });
          setForm(empty);
          setMsg(t("Added. Test it, then switch it on."));
          onDone();
        } catch (err) {
          setMsg(err instanceof Error ? err.message : String(err));
        } finally {
          setBusy(false);
        }
      }}
    >
      <div className="text-xs font-medium text-soft sm:col-span-2">{t("Add a server")}</div>
      <label className="text-xs text-soft">
        {t("Name")}
        <input className={inputCls} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
      </label>
      <label className="text-xs text-soft">
        {t("Address (https://…)")}
        <input className={inputCls} value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} required />
      </label>
      <label className="text-xs text-soft">
        {t("Key (stored on this computer only)")}
        <input className={inputCls} type="password" value={form.key} onChange={(e) => setForm({ ...form, key: e.target.value })} autoComplete="off" />
      </label>
      <label className="text-xs text-soft">
        {t("Header that carries the key")}
        <input className={inputCls} value={form.header} onChange={(e) => setForm({ ...form, header: e.target.value })} />
      </label>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <button type="submit" disabled={busy || !form.url} className="rounded-md bg-accent px-3 py-1.5 text-white disabled:opacity-40 dark:text-black">
          {t("Add server")}
        </button>
        {msg && <span className="text-xs text-soft">{msg}</span>}
      </div>
    </form>
  );
}


/** The settings of one capability: each row is a label with its hint and the control for its type. Saved values are checked on the
 *  server against the manifest, so a bad value is refused with its reason. */
function CapabilitySettings({ p, onSaved }: { p: PluginItem; onSaved: () => void }) {
  const { t } = useI18n();
  const settings: PluginSetting[] = p.settings ?? [];
  // A secret starts empty: its saved value is never sent to the page, so an empty field keeps the saved key.
  const [values, setValues] = useState<Record<string, string | number | boolean | null>>(() =>
    Object.fromEntries(settings.map((x) => [x.key, x.type === "secret" ? "" : x.value])),
  );
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dirty = settings.some((x) => (x.type === "secret" ? values[x.key] !== "" : values[x.key] !== x.value));

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      // A secret is sent only when a new one has been typed; every other value is always sent.
      const payload = Object.fromEntries(settings.filter((x) => x.type !== "secret" || values[x.key] !== "").map((x) => [x.key, values[x.key]]));
      await savePluginSettings(p.id, payload);
      setValues((cur) => ({ ...cur, ...Object.fromEntries(settings.filter((x) => x.type === "secret").map((x) => [x.key, ""])) }));
      setMsg(t("Saved."));
      onSaved();
    } catch (e) {
      setMsg(e instanceof Error ? t(e.message) : String(e));
    } finally {
      setBusy(false);
    }
  };

  const removeKey = async (x: PluginSetting) => {
    setBusy(true);
    setMsg(null);
    try {
      await savePluginSettings(p.id, { [x.key]: null });
      setValues((cur) => ({ ...cur, [x.key]: "" }));
      setMsg(t("Key removed."));
      onSaved();
    } catch (e) {
      setMsg(e instanceof Error ? t(e.message) : String(e));
    } finally {
      setBusy(false);
    }
  };

  const control = (x: PluginSetting) => {
    const v = values[x.key];
    const set = (nv: string | number | boolean) => setValues((cur) => ({ ...cur, [x.key]: nv }));
    if (x.type === "bool") {
      return <input type="checkbox" checked={Boolean(v)} onChange={(e) => set(e.target.checked)} aria-label={t(x.label)} />;
    }
    if (x.type === "int") {
      return (
        <input
          type="number"
          min={x.min ?? undefined}
          max={x.max ?? undefined}
          value={Number(v)}
          onChange={(e) => set(Number(e.target.value))}
          aria-label={t(x.label)}
          className={`${inputCls} w-28`}
        />
      );
    }
    if (x.type === "choice") {
      return (
        <select value={String(v)} onChange={(e) => set(e.target.value)} aria-label={t(x.label)} className={`${inputCls} w-40`}>
          {x.options.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      );
    }
    if (x.type === "secret") {
      return (
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="password"
            value={String(v ?? "")}
            onChange={(e) => set(e.target.value)}
            placeholder={x.set ? t("Saved on this computer. Type a new key to replace it.") : t("Not set")}
            aria-label={t(x.label)}
            autoComplete="off"
            className={`${inputCls} min-w-[14rem] flex-1`}
          />
          {x.set && (
            <button
              type="button"
              onClick={() => removeKey(x)}
              disabled={busy}
              className="rounded-full border border-line px-3 py-1 text-xs text-soft disabled:opacity-40"
            >
              {t("Remove key")}
            </button>
          )}
        </div>
      );
    }
    return <input value={String(v ?? "")} onChange={(e) => set(e.target.value)} aria-label={t(x.label)} className={inputCls} />;
  };

  return (
    <div className="space-y-2">
      <p className="text-xs font-medium">{t("Settings")}</p>
      {settings.map((x) => (
        <div key={x.key} className="grid items-center gap-2 sm:grid-cols-[14rem_1fr]">
          <div>
            <div className="text-xs">{t(x.label)}</div>
            {x.hint && <div className="text-micro text-soft">{t(x.hint)}</div>}
          </div>
          <div>{control(x)}</div>
        </div>
      ))}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={save}
          disabled={!dirty || busy}
          className="rounded-full bg-accent px-3 py-1 text-xs text-white disabled:opacity-40 dark:text-black"
        >
          {busy ? t("Saving…") : t("Save settings")}
        </button>
        {msg && <span className="text-xs text-soft">{msg}</span>}
      </div>
    </div>
  );
}
