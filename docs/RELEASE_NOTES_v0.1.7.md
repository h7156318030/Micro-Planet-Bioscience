# Micro-Planet Bioscience v0.1.7

**Micro-Planet Bioscience v0.1.7** introduces deterministic scientific recipes, automatic missing-package installation, batch provenance-backed literature data extraction, institutional EZproxy/OpenURL access, an upgraded offline 3D molecular viewer, submission-ready reproducibility bundles, shareable project packs, and a built-in biomedical model benchmark.

---

## What's New / 更新内容

### 1. Deterministic Scientific Recipes & Missing-Pack Auto-Install / 确定性科研配方引擎与缺包一键补齐
- **Parameterized Recipes (`/recipe`):** Launch standardized workflows for **Literature Batch Curation**, **Bulk RNA-seq (`PyDESeq2` + `GSEApy`)**, **Single-Cell QC (`Scanpy`)**, and **Manuscript / Grant Word Review** with built-in package preflight checks to reduce model turns and runtime.
- **Inline Missing-Package Auto-Detect:** When a code step hits `ModuleNotFoundError` (e.g., `scanpy`, `rdkit`, `lifelines`, `pymupdf`), the conversation automatically surfaces a one-click installer for the matching scientific extension pack (with Official / Tsinghua / Aliyun mirror selection) and a **Retry task** button.

### 2. Batch Structured Literature Extractor & Institutional Access / 批量文献结构化抽取与高校代理
- **Structured Literature Dataset Extractor (`Library → Data extraction`):** Choose preset schemas (**Drug & Target**, **Clinical Trial**, **Biomarker**) or custom columns to extract tabular datasets across library papers or pasted abstracts. Every extracted value links to its verbatim evidence quote, with one-click export to **Excel (`.xlsx`)**, **CSV**, or your **Project Research Model**.
- **Institutional EZproxy / OpenURL (`Settings → Credentials`):** Configure your university or hospital library EZproxy prefix and OpenURL resolver locally to access subscribed journals directly.

### 3. Upgraded Offline 3D Molecular & Protein Workbench / 离线 3D 蛋白与分子交互预览
- Enhanced the bundled offline 3D viewer (`.pdb`, `.cif`, `.mmcif`, `.sdf`, `.mol`) with **Cartoon / Stick / Sphere / Surface** modes, **Chain Spectrum / AlphaFold pLDDT / Secondary Structure / Element (CPK)** coloring, automatic **Ligand highlighting**, chain/atom/ligand counts, dark/light canvas toggle, spin/reset, and **Export PNG**.

### 4. Reproducibility Bundles, Shareable Packs & Built-in Model Benchmark / 可复现性归档、课题包与模型评测
- **Reproducibility Bundle (`.zip`):** Export a submission-ready project archive containing `world_model.md`, `citations_audit.json`, `requirements.lock.txt`, and privacy-scrubbed transcripts and extracted scripts.
- **Shareable Project Packs (`.mpbpack`):** Export and import portable Research World Model templates and custom skills without leaking API keys or local paths.
- **EvalBench Lite (`Settings → Models → Benchmark`):** Benchmark your configured cloud or local models on a curated 6-item biomedical reasoning & fabricated-PMID refusal suite and compare accuracy, hallucination safety, and latency side-by-side.

---

## Installers / 安装包

- **Windows (x64):** `MicroPlanetBioscience-Setup-0.1.7.exe`
- **macOS (Apple Silicon `arm64`):** `MicroPlanetBioscience-0.1.7-macOS-arm64.dmg`
- **macOS (Intel `x64`):** `MicroPlanetBioscience-0.1.7-macOS-x64.dmg`
