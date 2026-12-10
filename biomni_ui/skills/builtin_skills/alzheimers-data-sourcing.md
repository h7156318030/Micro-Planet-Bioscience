---
title: Find extra data for Alzheimer's and related dementia tasks (BiomniAD)
description: For an Alzheimer's disease or dementia question, read the local BiomniAD dataset catalogs first, pick only the datasets that would change the answer, and download just those subsets
category: Data
when_to_use: The question mentions Alzheimer's disease, dementia, MCI, amyloid, tau, neurodegeneration or cognition, or common AD cohorts, and more data than the databases hold could help (cohort data, brain or iPSC screens, NIAGADS and Sinai ADRD datasets)
avoid: Downloading whole datasets before deciding they matter. Questions that a database lookup already answers (use the database tools first)
uses: local resource biomni/know_how/resource (BiomniAD_Discovery.json, NIAGADS_datasets_with_files.json, SinaiADRD.json, CRISPRbrain links), python, requests
chain: Upstream: the research question. Downstream: the analysis of the downloaded subset
source: Carried over from the original Biomni know-how library (the catalogs are the package's own)
---
Short, actionable guidance for when a task involves Alzheimer's disease (AD) or related dementias and may benefit from additional data.

---

## When to use
Use this guide if the user's query mentions any of: "Alzheimer", "AD", "dementia", "MCI", "amyloid", "tau", "neurodegeneration", "cognition", or datasets/cohorts common in AD research.

## What to do (agent instructions)
1) Inspect local BiomniAD catalogs first (no downloads yet):
	- Read and print all JSON files in this folder that match `resource/BiomniAD*.json`.
	- Each entry typically includes: `id`, `title`, `dataset_url`, `open_access_portal_url`, optional `manifest_url`, and `files[]` with per-file `uri` download links.
	- Summarize the relevant datasets that are available (dataset name, modality, and recommended use).
	- CRISPRbrain of brain and iPSC datasets are available through API directly (described below).
2) Decide whether specific datasets could materially improve the task. If helpful, download only the needed subsets to the data lake (e.g., `./data/biomniad/`).
3) Cache paths and reference them in subsequent tool calls.

## Minimal code to scan catalogs
```python
import os, glob, json

import biomni
resource_dir = os.path.join(os.path.dirname(biomni.__file__), "know_how", "resource")  # the catalogs sit beside the package, wherever the task runs
catalog_paths = glob.glob(os.path.join(resource_dir, "BiomniAD*.json"))

catalogs = []
for p in catalog_paths:
	try:
		with open(p, "r") as f:
			catalogs.append(json.load(f))
	except Exception as e:
		print(f"Failed to load {p}: {e}")

# Flatten dataset entries and print titles
datasets = []
for c in catalogs:
	if isinstance(c, dict) and "datasets" in c:
		datasets.extend(c["datasets"])

print(f"Loaded {len(datasets)} datasets from {len(catalog_paths)} catalogs")
for d in datasets:
	print(f"- {d.get('title', d.get('id'))}")
```

## Find a dataset's download links
Load the catalogs as above, index the entries by `title` and by `id` (lower-case), and print the `files[].uri` of the entry you chose. Download only those files, into `./data/biomniad/`, and keep the paths.


## Available AD datasets (titles)

Below are the dataset titles currently present in the local BiomniAD catalogs. Refer to the code above to map any title to its download URLs.

### NIAGADS (NG*)
About 25 datasets (NG00049 to NG00182): the ADSP umbrella and sequencing association results, summary statistics, proteomic and microglia atlases, sex-specific and resilience studies. The code above prints every title.

### Sinai/Other (Huang Lab)
- RADR – Repository for Rare Alzheimer’s Disease and Related Dementia Variants
- SingleBrain – Single-nucleus eQTL Meta-analysis across Human Brain Cohorts
- isoMiGA – Microglia Genomic Atlas (Expression/Splicing QTLs)

### Major Open Discovery Datasets (External)
- **SEA-AD** – Seattle Alzheimer’s Disease Brain Cell Atlas (snRNA-seq, ATAC-seq, Pathology)
- **ssREAD** – Integrated Single-cell and Spatial RNA-seq Database for AD
- **HCP** – Human Connectome Project (Structural/Functional MRI)
- **ABC Atlas** – Allen Brain Cell Atlas / BRAIN Initiative Cell Census

## Major AD Discovery Portals (External)
If local catalogs don't suffice, explore these high-impact portals:
- **ssREAD** ([bmblx.bmi.osumc.edu/ssread/](https://bmblx.bmi.osumc.edu/ssread/)): Largest integrated scRNA-seq/Spatial database for AD.
- **Alzheimer DataLENS** ([alzdatalens.partners.org](https://alzdatalens.partners.org)): Harmonized analytics for AMP-AD and other omics.
- **SEA-AD Portal** ([sea-ad.org](https://sea-ad.org)): Comprehensive brain cell atlas for AD pathology.
- **AD Knowledge Portal** ([adknowledgeportal.org](https://adknowledgeportal.org)): Home of AMP-AD (Synapse account recommended).
- **HCP Open Access** (S3: `s3://hcp-openaccess/`): Huge repository of MRI data.

## CRISPRbrain API
CRISPRbrain provides access to CRISPR screening data of cells in the brain.
### Installation
```bash
pip install crisprbrain
```
### Usage
```python
import crisprbrain
# Initialize the CRISPRbrain API Client
client = crisprbrain.Client()
# List Available Screens
print("Available Screens are:", str.join(", ", client.screens.keys()))
# Access a Screen
screen = client.screens["Glutamatergic Neuron-Survival-CRISPRi"]
screen_type = screen.metadata["Screen Type"]
print(screen_type, "RNA-seq")
# Access the Screen Data
df = screen.to_data_frame()
print(df.describe())
```

## Decision rule
- Download using the `files[].uri` or `manifest_url`/`dataset_url` if the dataset's modality and "recommended_for" align with the task (e.g., genetics, transcriptomics, imaging, clinical outcomes) and expected benefit > cost (size/time/license).
- Prefer smaller, directly relevant subsets first; escalate to larger downloads only if needed.

## One-liner the agent should follow
"Because this is an AD/dementia task, I first scan local BiomniAD catalogs (*BiomniAD*.json), identified datasets aligned to the task and proceed accordingly."
