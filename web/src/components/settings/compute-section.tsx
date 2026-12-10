"use client";

import { useEffect, useState } from "react";
import { addComputeHost, listComputeHosts, removeComputeHost, testComputeHost, type ComputeHost } from "@/lib/api";
import { Card, alertError, btnSecondary, useUrlTab, Tabs } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";
import { NotebookResources } from "@/components/settings/notebook-resources";

const input = "w-full rounded-md border border-line bg-card px-3 py-2 text-sm";

/** Compute hosts: the SSH machines the user adds. Adding one records it; a test connects and runs one echo. Analyses still run on
 *  this computer, so the page says so. The hosts and the form for adding one are in two tabs. */
export function ComputeSection() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["notebooks", "hosts", "add"] as const, "notebooks");
  const [hosts, setHosts] = useState<ComputeHost[] | null>(null);
  const [tests, setTests] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "", host: "", user: "", port: "22" });

  const load = () =>
    listComputeHosts()
      .then((r) => setHosts(r.items))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));

  useEffect(() => {
    load();
  }, []);

  const add = async () => {
    setError(null);
    try {
      await addComputeHost({ name: form.name, host: form.host, user: form.user, port: Number(form.port) || 22 });
      setForm({ name: "", host: "", user: "", port: "22" });
      await load();
      setTab("hosts");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const test = async (h: ComputeHost) => {
    setBusy(h.id);
    try {
      const r = await testComputeHost(h.id);
      setTests((prev) => ({ ...prev, [h.id]: r.ok ? t("Connected.") : `${t("Not connected:")} ${r.output}` }));
    } catch (e) {
      setTests((prev) => ({ ...prev, [h.id]: e instanceof Error ? e.message : String(e) }));
    } finally {
      setBusy(null);
    }
  };

  const remove = async (h: ComputeHost) => {
    if (!window.confirm(t("Remove the host {name}? Only the record is removed.", { name: h.name }))) return;
    await removeComputeHost(h.id).catch((e) => setError(e instanceof Error ? e.message : String(e)));
    await load();
  };

  return (
    <div className="space-y-4">
      <Tabs
        label={t("Compute")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "notebooks", label: t("Notebooks") },
          { id: "hosts", label: t("Hosts") },
          { id: "add", label: t("Add a host") },
        ]}
      />

      {tab === "notebooks" && <NotebookResources />}

      {tab === "hosts" && (
        <Card
          title={t("Compute hosts")}
          hint={t("Machines you add over SSH. Adding a host only records it, and Test connects and runs one echo. Analyses still run on this computer.")}
        >
          {error && <div className={alertError}>{error}</div>}
          {hosts === null && !error && <p className="text-sm text-ink-2">{t("Loading…")}</p>}
          {hosts && hosts.length === 0 && <p className="text-sm text-ink-2">{t("No hosts yet.")}</p>}
          {hosts && hosts.length > 0 && (
            <ul className="divide-y divide-line">
              {hosts.map((h) => (
                <li key={h.id} className="flex flex-wrap items-center gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium">{h.name}</div>
                    <div className="truncate text-xs text-ink-2">
                      {h.user}@{h.host}:{h.port}
                    </div>
                  </div>
                  <button type="button" onClick={() => test(h)} disabled={busy === h.id} className={btnSecondary}>
                    {busy === h.id ? t("Testing…") : t("Test connection")}
                  </button>
                  <button type="button" onClick={() => remove(h)} className="rounded-md px-2 py-1 text-xs text-ink-2 hover:text-red-600">
                    {t("Remove")}
                  </button>
                  {tests[h.id] && <span className="w-full break-words text-xs text-ink-2">{tests[h.id]}</span>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {tab === "add" && (
        <Card hint={t("Use a key that is already set up for SSH on this computer. Passwords are not stored here.")}>
          {error && <div className={alertError}>{error}</div>}
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="text-sm font-medium">{t("Name")}</span>
              <input className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder={t("Lab server")} />
            </label>
            <label className="space-y-1">
              <span className="text-sm font-medium">{t("Address")}</span>
              <input className={input} value={form.host} onChange={(e) => setForm({ ...form, host: e.target.value })} placeholder="lab.example.org" />
            </label>
            <label className="space-y-1">
              <span className="text-sm font-medium">{t("User")}</span>
              <input className={input} value={form.user} onChange={(e) => setForm({ ...form, user: e.target.value })} />
            </label>
            <label className="space-y-1">
              <span className="text-sm font-medium">{t("Port")}</span>
              <input className={input} inputMode="numeric" value={form.port} onChange={(e) => setForm({ ...form, port: e.target.value })} />
            </label>
          </div>
          <button
            type="button"
            onClick={add}
            disabled={!form.name.trim() || !form.host.trim() || !form.user.trim()}
            className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
          >
            {t("Add host")}
          </button>
        </Card>
      )}
    </div>
  );
}
