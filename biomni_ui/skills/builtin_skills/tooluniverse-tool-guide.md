---
title: Using ToolUniverse, the maintained database tools
description: Find and run one of about 2,700 maintained database and API tools (ToolUniverse) for a biological, chemical or clinical fact, instead of reading a web page for it
category: Tools
when_to_use: The question asks for a fact that a database or public API holds: a gene, protein, variant, drug, target, bioactivity, clinical trial, publication record, expression level, pathway, structure or regulatory label
avoid: News, company or product status, policies and anything no database holds (use web_search and read_webpage for those); a Biomni function that already answers the question directly is faster (find it with find_tools)
uses: tooluniverse_search, tooluniverse_run
chain: Upstream is usually the question itself; downstream the analysis, a table, or a report with charts
---
## Steps
1. Search with English keywords by the kind of data and the source name: `tooluniverse_search` with, for example, "ChEMBL molecule", "UniProt protein", "GTEx expression", "ClinVar variant", "FDA adverse event", "ENCODE experiment". It lists each tool's exact name, what it does and its required arguments.
2. Run the chosen tool with its exact name and an arguments object: `tooluniverse_run` with `name` and `arguments`. The result is JSON (truncated when long; ask for fewer rows when that happens).
3. If the call fails, the message says why. Fix the argument (the name, the identifier form, a required parameter that was left out) and try once more; if it still fails, try another tool that returns the same kind of fact.
4. Record the source and the version the tool reports (for example a dataset or release field in the result) in the answer.

## Common families
- Proteins and genes: UniProt, Ensembl, InterPro, KEGG, Reactome, STRING, HPA
- Drugs and chemistry: ChEMBL (molecules, targets, activities, drugs), PubChem, DrugBank, DailyMed, OpenTargets (drug mechanisms, indications, adverse events)
- Clinical and safety: FDA (openFDA, FAERS adverse events, labels), ClinicalCalc, RxNorm, CPIC, PharmGKB
- Variants and population genetics: ClinVar, gnomAD, GWAS Catalog, CIViC, ClinGen, dbSNP
- Expression and regulation: GTEx, ENCODE, cBioPortal, GDC, IDR
- Literature: PubMed, Europe PMC, Semantic Scholar, OpenAlex, Crossref

## Cautions
- Identifiers differ by tool: a ChEMBL molecule is `chembl_id` (for example CHEMBL25), a GTEx gene is a `gencode_id` (ENSG with version), a UniProt entry is an accession. Read the required parameters that `tooluniverse_search` prints.
- The GTEx tool in this collection reports the v8 dataset. For GTEx v10 numbers use the built-in `biomni_ui.dbtools.gtex_expression` (v10), and say which version the answer uses.
- A database answer is only as current as the database. State the query date when the answer depends on recent records.
- Prefer one good tool call with the right arguments over many guesses: read the parameter list first.
