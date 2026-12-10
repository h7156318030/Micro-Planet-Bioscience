"use client";

import { useCallback, useEffect, useState } from "react";
import {
  addRemoteHost,
  cancelJob,
  deleteRemoteHost,
  fetchSlurmResults,
  getJob,
  listJobs,
  listRemoteHosts,
  probeSlurmHost,
  refreshSlurmJob,
  slurmJobLog,
  startJob,
  submitSlurmJob,
  type Job,
  type RemoteHost,
  type SlurmProbe,
} from "@/lib/api";
import { LazyDetails } from "@/components/conversation/lazy-details";
import { DEFAULT_OPTIONS, formProblems, isActive, isSlurm, resultsLine, schedulerState, toOptions, toRefresh, type SlurmForm } from "@/lib/slurm-jobs";
import { useI18n } from "@/lib/i18n";

const TONE: Record<Job["status"], string> = {
  queued: "text-soft",
  running: "text-accent",
  done: "text-accent",
  failed: "text-warn",
  cancelled: "text-soft",
  lost: "text-warn",
};

const STATUS: Record<Job["status"], string> = {
  queued: "Queued",
  running: "Running",
  done: "Done",
  failed: "Failed",
  cancelled: "Stopped",
  lost: "Lost",
};

const EMPTY_HOST = { name: "", host: "", user: "", port: "22", key_file: "", base_dir: "~" };

/** Background jobs of this conversation: a command run in its folder while the app keeps going, here or on a remote host the user has
 *  set up (over ssh, with their own key). Each job shows its state and, when opened, its output. A running job can be cancelled. The
 *  action rules apply: a refused command is not started. */
export function JobsPanel({ conversationId }: { conversationId: string | null }) {
  const { t } = useI18n();
  const [items, setItems] = useState<Job[]>([]);
  const [command, setCommand] = useState("");
  const [hostId, setHostId] = useState("");
  const [hosts, setHosts] = useState<RemoteHost[]>([]);
  const [showHosts, setShowHosts] = useState(false);
  const [form, setForm] = useState(EMPTY_HOST);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [scheduler, setScheduler] = useState<"direct" | "slurm">("direct");
  const [slurm, setSlurm] = useState<SlurmForm>(DEFAULT_OPTIONS);
  const [probe, setProbe] = useState<SlurmProbe | null>(null);
  const [probing, setProbing] = useState(false);

  const load = useCallback(() => {
    if (!conversationId) return;
    listJobs(conversationId)
      .then((r) => setItems(r.jobs))
      .catch(() => {});
  }, [conversationId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    listRemoteHosts()
      .then((r) => setHosts(r.hosts))
      .catch(() => {});
  }, []);

  // while a job is queued or running, the list is refreshed every few seconds; nothing is polled once all have ended
  const anyRunning = items.some(isActive);
  useEffect(() => {
    if (!anyRunning) return;
    const i = setInterval(load, 3000);
    return () => clearInterval(i);
  }, [anyRunning, load]);

  // a job on a cluster is asked about at the scheduler every 15 seconds (the list above only reads the app's own record)
  const clusterJobs = toRefresh(items).join(",");
  useEffect(() => {
    if (!clusterJobs) return;
    const ids = clusterJobs.split(",");
    const ask = () => Promise.all(ids.map((id) => refreshSlurmJob(id).catch(() => null))).then(load);
    const i = setInterval(ask, 15000);
    return () => clearInterval(i);
  }, [clusterJobs, load]);

  if (!conversationId) return null;

  const host = hosts.find((h) => h.id === hostId);
  const useSlurm = scheduler === "slurm" && !!host;
  const problems = useSlurm ? formProblems(slurm) : [];

  const checkSlurm = async () => {
    if (!host) return;
    setProbing(true);
    setError(null);
    try {
      setProbe(await probeSlurmHost(host.id));
    } catch (e) {
      setProbe(null);
      setError(e instanceof Error ? t(e.message) : String(e));
    } finally {
      setProbing(false);
    }
  };

  const submit = async () => {
    const text = command.trim();
    if (!text) return;
    if (useSlurm && problems.length) return;
    setBusy(true);
    setError(null);
    try {
      if (useSlurm && host) await submitSlurmJob(conversationId, host.id, text, text.slice(0, 60), toOptions(slurm));
      else await startJob(conversationId, text, text.slice(0, 60), hostId);
      setCommand("");
      load();
    } catch (e) {
      setError(e instanceof Error ? t(e.message) : String(e));
    } finally {
      setBusy(false);
    }
  };

  const stop = async (id: string) => {
    try {
      await cancelJob(id);
      load();
    } catch (e) {
      setError(e instanceof Error ? t(e.message) : String(e));
    }
  };

  const saveHost = async () => {
    setError(null);
    const port = form.port.trim() ? Number(form.port) : 22;
    if (!Number.isInteger(port)) {
      setError(t("The port must be a number."));
      return;
    }
    try {
      const r = await addRemoteHost({
        name: form.name.trim(),
        host: form.host.trim(),
        user: form.user.trim(),
        port,
        key_file: form.key_file.trim(),
        base_dir: form.base_dir.trim() || "~",
      });
      setHosts(r.hosts);
      setForm(EMPTY_HOST);
    } catch (e) {
      setError(e instanceof Error ? t(e.message) : String(e));
    }
  };

  const removeHost = async (id: string) => {
    try {
      const r = await deleteRemoteHost(id);
      setHosts(r.hosts);
      if (hostId === id) setHostId("");
    } catch (e) {
      setError(e instanceof Error ? t(e.message) : String(e));
    }
  };

  const field = "min-w-0 flex-1 rounded-md border border-line bg-card px-2 py-1 text-xs outline-none focus:border-accent";

  return (
    <div className="space-y-2 text-sm">
      <div className="flex items-center gap-2">
        <select
          value={hostId}
          onChange={(e) => setHostId(e.target.value)}
          aria-label={t("Where the command runs")}
          className="max-w-[9rem] shrink-0 rounded-md border border-line bg-card px-1.5 py-1 text-xs outline-none focus:border-accent"
        >
          <option value="">{t("This computer")}</option>
          {hosts.map((h) => (
            <option key={h.id} value={h.id}>
              {h.name}
            </option>
          ))}
        </select>
        <input
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void submit();
          }}
          placeholder={t("A command to run in the background, in this task's folder")}
          className={field}
        />
        <button
          type="button"
          onClick={submit}
          disabled={busy || !command.trim() || problems.length > 0}
          className="shrink-0 rounded-full border border-line px-2.5 py-0.5 text-xs text-soft hover:border-accent disabled:opacity-40"
        >
          {useSlurm ? t("Submit to Slurm") : t("Run in background")}
        </button>
      </div>
      {host && (
        <div className="space-y-2 rounded-md border border-line bg-card p-2 text-xs">
          <div className="flex flex-wrap items-center gap-3" role="radiogroup" aria-label={t("How the command is run on this host")}>
            <label className="flex items-center gap-1.5">
              <input type="radio" name="scheduler" checked={scheduler === "direct"} onChange={() => setScheduler("direct")} />
              {t("Run it directly over ssh")}
            </label>
            <label className="flex items-center gap-1.5">
              <input type="radio" name="scheduler" checked={scheduler === "slurm"} onChange={() => setScheduler("slurm")} />
              {t("Submit it to Slurm")}
            </label>
          </div>
          {scheduler === "slurm" && (
            <>
              <p className="text-soft">
                {t("The command goes into a batch script on the cluster and Slurm runs it, so it keeps running if this app closes. Slurm submission has not been tested against a real cluster: start with a one-minute test job.")}
              </p>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                <label className="flex flex-col gap-0.5">
                  <span className="text-soft">{t("Job name")}</span>
                  <input value={slurm.name} onChange={(e) => setSlurm({ ...slurm, name: e.target.value })} className={field} />
                </label>
                <label className="flex flex-col gap-0.5">
                  <span className="text-soft">{t("Partition")}</span>
                  <input value={slurm.partition} onChange={(e) => setSlurm({ ...slurm, partition: e.target.value })} placeholder={t("Cluster default")} className={field} />
                </label>
                <label className="flex flex-col gap-0.5">
                  <span className="text-soft">{t("Time limit")}</span>
                  <input value={slurm.time} onChange={(e) => setSlurm({ ...slurm, time: e.target.value })} placeholder="01:00:00" className={field} />
                </label>
                <label className="flex flex-col gap-0.5">
                  <span className="text-soft">{t("CPUs")}</span>
                  <input value={slurm.cpus} onChange={(e) => setSlurm({ ...slurm, cpus: e.target.value })} inputMode="numeric" className={field} />
                </label>
                <label className="flex flex-col gap-0.5">
                  <span className="text-soft">{t("Memory limit")}</span>
                  <input value={slurm.mem} onChange={(e) => setSlurm({ ...slurm, mem: e.target.value })} placeholder="16G" className={field} />
                </label>
                <label className="flex flex-col gap-0.5">
                  <span className="text-soft">{t("GPUs")}</span>
                  <input value={slurm.gpus} onChange={(e) => setSlurm({ ...slurm, gpus: e.target.value })} inputMode="numeric" className={field} />
                </label>
              </div>
              {problems.length > 0 && (
                <ul className="list-disc space-y-0.5 pl-4 text-warn">
                  {problems.map((p) => (
                    <li key={p.key}>{t(p.key)}</li>
                  ))}
                </ul>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" onClick={checkSlurm} disabled={probing} className="rounded-md border border-line px-2 py-0.5 hover:border-accent disabled:opacity-50">
                  {probing ? t("Checking…") : t("Check Slurm on this host")}
                </button>
                {probe && !probe.ok && <span className="text-warn">{probe.message}</span>}
              </div>
              {probe?.ok && (
                <div className="flex flex-wrap gap-1.5">
                  {probe.partitions.map((p) => (
                    <button
                      key={p.name}
                      type="button"
                      onClick={() => setSlurm({ ...slurm, partition: p.name })}
                      title={`${p.state} · ${p.limit} · ${p.nodes} nodes`}
                      className={`rounded-full border px-2 py-0.5 ${slurm.partition === p.name ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"}`}
                    >
                      {p.name}
                      {p.default ? ` · ${t("default")}` : ""}
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
      <div className="flex items-center gap-2 text-xs text-soft">
        <button type="button" onClick={() => setShowHosts((s) => !s)} className="hover:text-accent">
          {showHosts ? t("Hide remote hosts") : t("Remote hosts")} ({hosts.length})
        </button>
      </div>
      {showHosts && (
        <div className="space-y-2 rounded-md border border-line bg-card p-2 text-xs">
          <p className="text-soft">
            {t("A host is reached over ssh with your own key. The app stores no password; run ssh to the host once in a terminal first, to trust it.")}
          </p>
          {hosts.map((h) => (
            <div key={h.id} className="flex items-center gap-2">
              <span className="min-w-0 flex-1 truncate">
                {h.name} · {h.user}@{h.host}:{h.port} · {h.base_dir}
              </span>
              <button type="button" onClick={() => removeHost(h.id)} className="shrink-0 text-soft hover:text-warn">
                {t("Remove")}
              </button>
            </div>
          ))}
          <div className="grid grid-cols-2 gap-2">
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder={t("Name")} className={field} />
            <input value={form.host} onChange={(e) => setForm({ ...form, host: e.target.value })} placeholder={t("Host or address")} className={field} />
            <input value={form.user} onChange={(e) => setForm({ ...form, user: e.target.value })} placeholder={t("User")} className={field} />
            <input value={form.port} onChange={(e) => setForm({ ...form, port: e.target.value })} placeholder={t("Port")} className={field} />
            <input
              value={form.key_file}
              onChange={(e) => setForm({ ...form, key_file: e.target.value })}
              placeholder={t("Key file on this computer (optional)")}
              className={field}
            />
            <input value={form.base_dir} onChange={(e) => setForm({ ...form, base_dir: e.target.value })} placeholder={t("Folder on the host")} className={field} />
          </div>
          <div className="flex justify-end">
            <button
              type="button"
              onClick={saveHost}
              disabled={!form.name.trim() || !form.host.trim() || !form.user.trim()}
              className="rounded-full border border-line px-2.5 py-0.5 text-soft hover:border-accent disabled:opacity-40"
            >
              {t("Save host")}
            </button>
          </div>
        </div>
      )}
      {error && <p className="text-xs text-warn">{error}</p>}
      {items.length === 0 ? (
        <p className="text-xs text-soft">{t("No background jobs in this task.")}</p>
      ) : (
        <ul className="space-y-1.5">
          {items.map((j) => (
            <li key={j.id}>
              <LazyDetails
                className="rounded-md border border-line bg-card"
                summaryClassName="flex cursor-pointer select-none items-center gap-2 px-2 py-1.5 text-xs"
                summary={
                  <>
                    <span className={`shrink-0 ${TONE[j.status]} ${j.status === "running" ? "pulse" : ""}`}>{t(STATUS[j.status])}</span>
                    {j.host && <span className="shrink-0 rounded-full border border-line px-1.5 text-micro text-soft">{j.host}</span>}
                    {isSlurm(j) && (
                      <span className="shrink-0 rounded-full border border-line px-1.5 text-micro text-soft" title={t("Slurm job number and the scheduler's own state")}>
                        Slurm #{j.slurm_id}
                        {schedulerState(j) ? ` · ${schedulerState(j)}` : ""}
                      </span>
                    )}
                    <span className="min-w-0 flex-1 truncate">{j.title}</span>
                    {isActive(j) && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.preventDefault();
                          void stop(j.id);
                        }}
                        className="shrink-0 text-soft hover:text-warn"
                      >
                        {t("Stop")}
                      </button>
                    )}
                  </>
                }
              >
                {isSlurm(j) ? <SlurmJobBody job={j} onChange={load} /> : <JobLog id={j.id} status={j.status} />}
              </LazyDetails>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A job on a cluster: the end of its log on the cluster, a button to ask the scheduler now, and one to bring the results back into this
 *  task's folder (they then show with the other results). The log is read when the job is opened and when its state changes. */
function SlurmJobBody({ job, onChange }: { job: Job; onChange: () => void }) {
  const { t } = useI18n();
  const [log, setLog] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<"refresh" | "fetch" | null>(null);

  useEffect(() => {
    let alive = true;
    slurmJobLog(job.id)
      .then((r) => alive && setLog(r.log))
      .catch((e) => alive && setLog(e instanceof Error ? e.message : ""));
    return () => {
      alive = false;
    };
  }, [job.id, job.status]);

  const run = async (kind: "refresh" | "fetch") => {
    setBusy(kind);
    setMessage(null);
    try {
      if (kind === "refresh") await refreshSlurmJob(job.id, true);
      else await fetchSlurmResults(job.id);
      onChange();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const brought = resultsLine(job);
  return (
    <div className="space-y-2 px-2 pb-2 text-xs">
      <p className="break-all text-soft">
        {t("On the cluster")}: <span className="font-mono">{job.remote_dir}</span>
      </p>
      <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-codebg p-2 font-mono text-micro leading-snug">
        {log === null ? t("Loading…") : log || t("No log on the cluster yet.")}
      </pre>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => run("refresh")} disabled={busy !== null || !isActive(job)} className="rounded-md border border-line px-2 py-0.5 hover:border-accent disabled:opacity-40">
          {busy === "refresh" ? t("Asking…") : t("Ask the scheduler now")}
        </button>
        <button type="button" onClick={() => run("fetch")} disabled={busy !== null} className="rounded-md border border-line px-2 py-0.5 hover:border-accent disabled:opacity-40">
          {busy === "fetch" ? t("Bringing back…") : isActive(job) ? t("Bring back what is there so far") : t("Bring the results back")}
        </button>
        {brought && <span className="text-soft">{t(brought.key, brought.vars)}</span>}
      </div>
      {message && <p className="text-warn">{message}</p>}
    </div>
  );
}

/** The output of one job, read when it is opened and again when its state changes. */
function JobLog({ id, status }: { id: string; status: Job["status"] }) {
  const { t } = useI18n();
  const [log, setLog] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    getJob(id)
      .then((j) => alive && setLog(j.log ?? ""))
      .catch(() => alive && setLog(""));
    return () => {
      alive = false;
    };
  }, [id, status]);
  return (
    <>
      <pre className="mx-2 mb-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-codebg p-2 font-mono text-micro leading-snug">
        {log === null ? t("Loading…") : log || t("No output yet.")}
      </pre>
      {log === "" && status === "failed" && (
        <p className="mx-2 mb-2 text-xs text-warn">
          {t("The command failed and printed nothing. For a remote host, exit code 255 usually means it could not be reached or its key was not accepted.")}
        </p>
      )}
    </>
  );
}
