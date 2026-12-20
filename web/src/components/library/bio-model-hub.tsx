"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  exportBioHubMvsj,
  getBioHubModels,
  predictBioHubModel,
  probeBioHubModel,
  type BioHubInferResult,
  type BioHubModel,
} from "@/lib/api/bio-hub";
import { useI18n, type Translate } from "@/lib/i18n";
import { cardBox } from "@/components/settings/ui";

function renderSetupHint(m: BioHubModel, t: Translate): string {
  if (m.id === "alphafold3" && (m.endpoint ?? "").startsWith("https://alphafold.ebi.ac.uk")) {
    return t("Public AlphaFold DB lookup ready (no API key required).");
  }
  if (m.status === "endpoint_required") {
    return t("Set {endpoint} (and {key} if required) to enable live inference.", {
      endpoint: m.env_endpoint,
      key: m.env_key,
    });
  }
  if (m.status === "key_required") {
    return t("Endpoint set; configure {key} to authenticate.", {
      key: m.env_key,
    });
  }
  return t("Endpoint and credentials configured.");
}

type DraftInputs = Record<string, Record<string, string>>;

function defaultInputsFor(id: string): Record<string, string> {
  if (id === "alphafold3") return { uniprot_id: "P04637" };
  if (id === "boltz-2") return { sequence: "", smiles: "" };
  if (id === "alphagenome") return { chromosome: "chr17", position: "7674220", ref: "C", alt: "T", organism: "human" };
  if (id === "evo-2") return { sequence: "ATGGAGGAGCCGCAGTCAGATCCTAGC", num_tokens: "64" };
  if (id === "esm3") return { sequence: "", task: "embeddings" };
  if (id === "txgemma") return { smiles: "CC(=O)OC1=CC=CC=C1C(=O)O", task: "admet" };
  return { cell_sentence: "TP53 CDKN1A MDM2 BAX", tissue: "lung", organism: "Homo sapiens" };
}

export function BioModelHub() {
  const { t } = useI18n();
  const [models, setModels] = useState<BioHubModel[]>([]);
  const [probing, setProbing] = useState<string | null>(null);
  const [probeMsg, setProbeMsg] = useState<Record<string, string>>({});
  const [openDrawer, setOpenDrawer] = useState<Record<string, boolean>>({});
  const [drafts, setDrafts] = useState<DraftInputs>({});
  const [running, setRunning] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, BioHubInferResult>>({});
  const [exporting, setExporting] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    getBioHubModels()
      .then((r) => setModels(r.models))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, []);

  const probe = async (id: string) => {
    setProbing(id);
    try {
      const r = await probeBioHubModel(id);
      setProbeMsg((prev) => ({
        ...prev,
        [id]: r.ok ? `${t("Online")} · ${r.latency_ms ?? 0} ms` : `${t(r.status)}${r.error ? `: ${r.error}` : ""}`,
      }));
    } catch (e) {
      setProbeMsg((prev) => ({ ...prev, [id]: e instanceof Error ? e.message : String(e) }));
    } finally {
      setProbing(null);
    }
  };

  const getField = (id: string, key: string): string => {
    return drafts[id]?.[key] ?? defaultInputsFor(id)[key] ?? "";
  };

  const setField = (id: string, key: string, value: string) => {
    setDrafts((prev) => ({
      ...prev,
      [id]: { ...defaultInputsFor(id), ...(prev[id] ?? {}), [key]: value },
    }));
  };

  const runPredict = async (m: BioHubModel) => {
    setRunning(m.id);
    try {
      const vals = { ...defaultInputsFor(m.id), ...(drafts[m.id] ?? {}) };
      const payload: Record<string, unknown> = { ...vals };
      if (m.id === "alphagenome" && vals.position) payload.position = Number(vals.position) || 7674220;
      if (m.id === "evo-2" && vals.num_tokens) payload.num_tokens = Number(vals.num_tokens) || 64;
      const res = await predictBioHubModel(m.id, payload);
      setResults((prev) => ({ ...prev, [m.id]: res }));
    } catch (e) {
      setResults((prev) => ({
        ...prev,
        [m.id]: {
          ok: false,
          model_id: m.id,
          status: "error",
          error: e instanceof Error ? e.message : String(e),
        },
      }));
    } finally {
      setRunning(null);
    }
  };

  const exportMvsj = async (m: BioHubModel, structureUrl: string, label?: string | null) => {
    setExporting(m.id);
    try {
      const scene = await exportBioHubMvsj({
        structure_url: structureUrl,
        label: label || m.name,
      });
      const blob = new Blob([JSON.stringify(scene, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(label || m.id).replace(/[^a-zA-Z0-9._-]+/g, "_")}.mvsj`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setExporting(null);
    }
  };

  return (
    <section className={cardBox}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-medium">{t("2026 Bio-Model Hub")}</h3>
          <p className="mt-0.5 text-xs text-soft">
            {t("Zero-bloat adapters for structure, DNA, protein, therapeutics, and single-cell foundation models. No multi-GB weights bundled locally.")}
          </p>
        </div>
        <Link
          href="/settings?section=models"
          className="rounded-lg border border-line bg-surface px-2.5 py-1 text-xs text-ink hover:border-accent"
        >
          {t("Configure in Settings")}
        </Link>
      </div>
      {err && <p className="mb-2 text-xs text-warn">{err}</p>}
      <ul className="grid gap-3 sm:grid-cols-2">
        {models.map((m) => {
          const isOpen = !!openDrawer[m.id];
          const res = results[m.id];
          const structUrl = res?.summary?.cif_url || res?.summary?.pdb_url || "";
          return (
            <li key={m.id} className="rounded-xl border border-line bg-surface p-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-sm font-medium">{m.name}</p>
                  <p className="text-[11px] text-soft">
                    {t(m.modality)} · {t(m.provider)}
                  </p>
                </div>
                <span
                  className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                    m.status === "ready" ? "bg-accent/15 text-accent" : "bg-codebg text-soft"
                  }`}
                >
                  {t(m.status)}
                </span>
              </div>
              <p className="mt-2 text-xs text-soft">{t(m.description)}</p>
              <p className="mt-1.5 text-[11px] text-soft">{renderSetupHint(m, t)}</p>
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void probe(m.id)}
                    disabled={probing === m.id}
                    className="rounded-lg border border-line bg-card px-2.5 py-1 text-xs hover:border-accent disabled:opacity-50"
                  >
                    {probing === m.id ? t("Probing…") : t("Test connection")}
                  </button>
                  <button
                    type="button"
                    onClick={() => setOpenDrawer((prev) => ({ ...prev, [m.id]: !prev[m.id] }))}
                    aria-expanded={isOpen}
                    className="rounded-lg border border-line bg-card px-2.5 py-1 text-xs hover:border-accent"
                  >
                    {isOpen ? t("Hide prediction") : t("Run prediction")}
                  </button>
                </div>
                {probeMsg[m.id] && <span className="truncate text-[11px] text-soft">{probeMsg[m.id]}</span>}
              </div>

              {isOpen && (
                <div className="mt-3 space-y-2 rounded-lg border border-line bg-card p-2.5 text-xs">
                  {m.id === "alphafold3" && (
                    <label className="block space-y-1">
                      <span className="text-[11px] text-soft">{t("UniProt accession")}</span>
                      <input
                        type="text"
                        value={getField(m.id, "uniprot_id")}
                        onChange={(e) => setField(m.id, "uniprot_id", e.target.value)}
                        placeholder="P04637"
                        className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                    </label>
                  )}
                  {m.id === "boltz-2" && (
                    <>
                      <label className="block space-y-1">
                        <span className="text-[11px] text-soft">{t("Protein sequence")}</span>
                        <input
                          type="text"
                          value={getField(m.id, "sequence")}
                          onChange={(e) => setField(m.id, "sequence", e.target.value)}
                          placeholder="MEEPQSDPSV..."
                          className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                        />
                      </label>
                      <label className="block space-y-1">
                        <span className="text-[11px] text-soft">{t("Ligand SMILES (optional)")}</span>
                        <input
                          type="text"
                          value={getField(m.id, "smiles")}
                          onChange={(e) => setField(m.id, "smiles", e.target.value)}
                          placeholder="CCO"
                          className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                        />
                      </label>
                    </>
                  )}
                  {m.id === "alphagenome" && (
                    <div className="grid grid-cols-2 gap-1.5">
                      <input
                        type="text"
                        value={getField(m.id, "chromosome")}
                        onChange={(e) => setField(m.id, "chromosome", e.target.value)}
                        placeholder="chr17"
                        aria-label={t("Chromosome")}
                        className="rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                      <input
                        type="text"
                        value={getField(m.id, "position")}
                        onChange={(e) => setField(m.id, "position", e.target.value)}
                        placeholder="7674220"
                        aria-label={t("Position")}
                        className="rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                      <input
                        type="text"
                        value={getField(m.id, "ref")}
                        onChange={(e) => setField(m.id, "ref", e.target.value)}
                        placeholder="C"
                        aria-label={t("Ref allele")}
                        className="rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                      <input
                        type="text"
                        value={getField(m.id, "alt")}
                        onChange={(e) => setField(m.id, "alt", e.target.value)}
                        placeholder="T"
                        aria-label={t("Alt allele")}
                        className="rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                    </div>
                  )}
                  {(m.id === "evo-2" || m.id === "esm3") && (
                    <label className="block space-y-1">
                      <span className="text-[11px] text-soft">{m.id === "evo-2" ? t("DNA sequence") : t("Protein sequence")}</span>
                      <input
                        type="text"
                        value={getField(m.id, "sequence")}
                        onChange={(e) => setField(m.id, "sequence", e.target.value)}
                        placeholder={m.id === "evo-2" ? "ATGGAGGAGCCGCAG..." : "MEEPQSDPSV..."}
                        className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                    </label>
                  )}
                  {m.id === "txgemma" && (
                    <label className="block space-y-1">
                      <span className="text-[11px] text-soft">{t("SMILES")}</span>
                      <input
                        type="text"
                        value={getField(m.id, "smiles")}
                        onChange={(e) => setField(m.id, "smiles", e.target.value)}
                        placeholder="CC(=O)OC1=CC=CC=C1C(=O)O"
                        className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                    </label>
                  )}
                  {m.id === "cell2sentence" && (
                    <label className="block space-y-1">
                      <span className="text-[11px] text-soft">{t("Rank-ordered genes")}</span>
                      <input
                        type="text"
                        value={getField(m.id, "cell_sentence")}
                        onChange={(e) => setField(m.id, "cell_sentence", e.target.value)}
                        placeholder="TP53 CDKN1A MDM2 BAX"
                        className="w-full rounded-md border border-line bg-paper px-2 py-1 text-xs outline-none focus:border-accent"
                      />
                    </label>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => void runPredict(m)}
                      disabled={running === m.id}
                      className="rounded-md bg-accent px-2.5 py-1 text-xs text-white disabled:opacity-50 dark:text-black"
                    >
                      {running === m.id ? t("Running…") : t("Submit")}
                    </button>
                    <Link href="/settings?section=models" className="text-[11px] text-accent hover:underline">
                      {t("Configure in Settings")}
                    </Link>
                  </div>

                  {res && (
                    <div className="space-y-1.5 rounded-md border border-line bg-surface p-2 text-[11px]">
                      {res.ok ? (
                        <>
                          <p className="font-medium text-accent">
                            {t("Prediction complete")} {res.latency_ms !== undefined ? `· ${res.latency_ms} ms` : ""}
                          </p>
                          {res.summary ? (
                            <div className="space-y-1 text-soft">
                              <p className="text-ink">
                                {res.summary.entry_id}
                                {res.summary.gene ? ` (${res.summary.gene})` : ""}
                                {res.summary.plddt !== undefined && res.summary.plddt !== null
                                  ? ` · pLDDT ${res.summary.plddt}`
                                  : ""}
                              </p>
                              {res.summary.organism && <p>{res.summary.organism}</p>}
                              {res.summary.description && <p className="line-clamp-2">{res.summary.description}</p>}
                              <div className="flex flex-wrap items-center gap-2 pt-1">
                                {structUrl && (
                                  <button
                                    type="button"
                                    onClick={() => void exportMvsj(m, structUrl, res.summary?.entry_id)}
                                    disabled={exporting === m.id}
                                    className="rounded border border-line bg-card px-2 py-0.5 text-[11px] text-ink hover:border-accent disabled:opacity-50"
                                  >
                                    {exporting === m.id ? t("Exporting…") : t("Export .mvsj")}
                                  </button>
                                )}
                                {res.summary.cif_url && (
                                  <a
                                    href={res.summary.cif_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-accent hover:underline"
                                  >
                                    mmCIF
                                  </a>
                                )}
                                {res.summary.pdb_url && (
                                  <a
                                    href={res.summary.pdb_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-accent hover:underline"
                                  >
                                    PDB
                                  </a>
                                )}
                              </div>
                            </div>
                          ) : (
                            <pre className="max-h-32 overflow-auto whitespace-pre-wrap font-mono text-[10px] text-soft">
                              {JSON.stringify(res.data, null, 2)}
                            </pre>
                          )}
                        </>
                      ) : (
                        <div className="space-y-1 text-warn">
                          <p className="font-medium">
                            {t(res.status)}
                            {res.error ? `: ${res.error}` : ""}
                          </p>
                          {res.guidance && <p className="text-soft">{res.guidance}</p>}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
