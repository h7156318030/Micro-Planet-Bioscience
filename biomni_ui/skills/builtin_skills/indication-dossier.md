---
title: Target and indication due-diligence dossier (genetics, trials, pharmacology)
description: Build a structured biotech target and indication due-diligence dossier combining genetic evidence (OpenTargets/ClinVar/gnomAD), clinical trials, pharmacology (ChEMBL/DGIdb/openFDA), and verified DOI literature
category: Drug discovery & safety
when_to_use: Evaluating a drug target, disease indication, repurposing opportunity, or competitive biotech clinical pipeline
avoid: Presenting unverified DOIs, omitting genetic safety constraint (pLI/LOEUF), or mixing preclinical and clinical phases without distinction
uses: fast_connector, expand_citations, verify_dois
---

# Biotech Target & Indication Due-Diligence Dossier

Follow this parallel multi-source workflow using fast cached connectors (`call_connector`) before writing the dossier:

## Step 1 — Parallel Core Evidence Sweep (Zero Code-Gen)
Query in parallel:
1. **Gene & Constraint**: `hgnc_gene`, `ensembl_gene`, `gnomad_gene` (pLI / LOEUF safety signal), `uniprot_entry`.
2. **Disease & Genetics**: `opentargets_target` (associatedDiseases + knownDrugs), `clinvar_search`, `gwas_associations`.
3. **Clinical & Competitive Pipeline**: `clinicaltrials_search` (filter by condition + drug/target), `chembl_target` / `chembl_molecule`, `openfda_drug_label`.
4. **Literature & Citation Graph**: `pubmed_search` + `europepmc_search`, then call `expand_citations(doi)` on the 2–3 landmark papers and `verify_dois(...)` to confirm zero retracted citations.

## Step 2 — Structured Dossier Sections
1. **Executive Verdict & Go/No-Go Scorecard** (Biological rationale, Human genetics, Clinical precedent, Competitive differentiation, Key safety risks).
2. **Target Biology & Human Genetic Validation** (LoF constraint, Mendelian/GWAS links, pathway context).
3. **Competitive Clinical Pipeline Table** (Drug, Modality, Sponsor, Phase, NCT ID, Enrollment, Status, Primary Endpoint).
4. **Biomarker & Patient Stratification Strategy**.
5. **Key Risks, Open Gaps & Verified References** (every claim anchored to PMID/DOI/NCT ID).
