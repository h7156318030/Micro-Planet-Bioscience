import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { core } from "../src/lib/messages/zh/core.ts";
import { library } from "../src/lib/messages/zh/library.ts";
import { settings } from "../src/lib/messages/zh/settings.ts";
import { tools } from "../src/lib/messages/zh/tools.ts";

const MESSAGES_DIR = path.resolve(import.meta.dirname, "../src/lib/messages");
const ZH_DIR = path.join(MESSAGES_DIR, "zh");
const PAIR_RE = /"((?:\\.|[^"\\])*)"\s*:\s*"((?:\\.|[^"\\])*)"/g;

test("zh translation slices have zero duplicate keys within and across files", () => {
  const files = fs
    .readdirSync(ZH_DIR)
    .filter((f) => f.endsWith(".ts"))
    .sort()
    .map((f) => path.join(ZH_DIR, f));

  assert.deepEqual(
    files.map((f) => path.basename(f)),
    ["core.ts", "library.ts", "settings.ts", "tools.ts"],
  );

  const seen = new Map<string, string[]>();
  for (const file of files) {
    const lines = fs.readFileSync(file, "utf-8").split(/\r?\n/);
    for (let i = 0; i < lines.length; i += 1) {
      for (const m of lines[i].matchAll(PAIR_RE)) {
        const key = m[1];
        const loc = `${path.basename(file)}:${i + 1}`;
        const list = seen.get(key) ?? [];
        list.push(loc);
        seen.set(key, list);
      }
    }
  }

  const dups = [...seen.entries()].filter(([, locs]) => locs.length > 1);
  assert.deepEqual(dups, [], `Duplicate keys across zh/*.ts: ${JSON.stringify(dups)}`);
  assert.ok(seen.size >= 4932, `Expected >= 4932 keys, found ${seen.size}`);

  const barrel = fs.readFileSync(path.join(MESSAGES_DIR, "zh.ts"), "utf-8");
  for (const slice of ["core", "library", "settings", "tools"]) {
    assert.match(barrel, new RegExp(`\\.\\.\\.${slice}\\b`), `zh.ts must spread ...${slice}`);
  }
});

test("zh dictionary covers 100% of R3 QA keys (FFmpeg, Bio-Model Hub, status chips, paper_pdfs)", () => {
  const merged: Record<string, string> = { ...core, ...library, ...settings, ...tools };

  const requiredKeys = [
    // R3-2: FFmpeg CLI package description
    "Audio/video conversion for voice recording transcription and media analysis.",
    // R3-2: Bio-Model Hub status tokens & UI strings
    "Online",
    "ready",
    "online",
    "configured",
    "offline",
    "not_found",
    "verified_live",
    "endpoint_required",
    "key_required",
    "auth_required",
    "unreachable",
    "Configure in Settings",
    "Run prediction",
    "Export .mvsj",
    // R3-2: All 7 Bio-Model Hub cards (modality, provider, description)
    "Structure + Affinity",
    "MIT / Recursion (API or self-hosted)",
    "Co-folds protein-ligand/DNA/RNA complexes and predicts binding affinity (IC50/pKd).",
    "Structure Prediction",
    "Google DeepMind (AFDB / Cloud)",
    "Precomputed AlphaFold Database structures + self-hosted AF3 / Kinome pSer/pThr scoring.",
    "Variant & Regulatory DNA",
    "Google DeepMind API",
    "Single-variant functional impact, splicing, chromatin, and expression predictions (GRCh38/mm10).",
    "Genome Foundation Model",
    "Arc Institute / NVIDIA NIM",
    "Zero-shot DNA variant likelihood scoring and long-context genomic sequence generation.",
    "Protein Language & Design",
    "EvolutionaryScale Forge API",
    "Multimodal protein sequence, structure, and function reasoning & inverse folding.",
    "Therapeutics / ADMET",
    "Google Health AI / Local Ollama / HF",
    "Small-molecule ADMET, toxicity, PK, and clinical trial success prediction on TDC tasks.",
    "Single-Cell Transcriptomics",
    "Yale / Google (self-hosted or HF)",
    "LLM reasoning over single-cell RNA-seq rank-ordered gene sentences for annotation & perturbation.",
    // R3-3: App Store state labels
    "not_added",
    "needs_client",
    "needs_sign_in",
    "needs_key",
    "connected",
    "added_off",
    // R3-5: Paper PDFs helper text
    "Downloaded paper PDFs are kept in this folder. Changing the folder copies existing PDFs to the new one.",
  ];

  const missing = requiredKeys.filter((k) => !merged[k] || !merged[k].trim());
  assert.deepEqual(missing, [], `Missing R3 translations in zh: ${JSON.stringify(missing)}`);
});

test("app_store_catalog.json has complete English *_en fields", () => {
  const catalogPath = path.resolve(import.meta.dirname, "../../biomni_ui/connect/app_store_catalog.json");
  const catalog = JSON.parse(fs.readFileSync(catalogPath, "utf-8")) as {
    note_en?: string;
    categories: { id: string; title_en?: string }[];
    packs: { id: string; title_en?: string; what_en?: string; skill_en?: string }[];
    entries: { id: string; name: string; vendor: string; name_en?: string; vendor_en?: string; description_en?: string; capabilities_en?: string; note?: string; note_en?: string }[];
    sources: { id: string; name: string; name_en?: string; what_en?: string }[];
  };

  assert.ok(catalog.note_en, "catalog.note_en must be present");
  for (const c of catalog.categories) assert.ok(c.title_en, `category ${c.id} missing title_en`);
  for (const p of catalog.packs) {
    assert.ok(p.title_en && p.what_en && p.skill_en, `pack ${p.id} missing *_en fields`);
  }
  for (const e of catalog.entries) {
    assert.ok(e.description_en && e.capabilities_en, `entry ${e.id} missing description_en or capabilities_en`);
    if (e.note) assert.ok(e.note_en, `entry ${e.id} missing note_en`);
  }
  for (const s of catalog.sources) {
    assert.ok(s.what_en, `source ${s.id} missing what_en`);
  }
});
