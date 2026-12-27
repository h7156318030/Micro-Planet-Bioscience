<div align="center">

# Micro-Planet Bioscience

**The world's first proactive, local-first biomedical research model & workbench—anticipating your next step, executing in parallel, citing only verified sources, and proving every run.**

*Bilingual (English / 中文) · Built on Stanford's [Biomni](https://github.com/snap-stanford/Biomni) · 100% Local Data Boundary*

[![Latest Release](https://img.shields.io/github/v/release/h7156318030/Micro-Planet-Bioscience?color=2f6b57&style=flat-square)](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-2f6b57?style=flat-square)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-5b6b62?style=flat-square)](#quick-start)

[**Download Windows Installer**](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest) · [**Proactive Bio Model**](#1-the-worlds-first-proactive-biomedical-research-model-architecture) · [**Benchmarks**](#biomni-eval1-benchmark-results) · [**Why Micro-Planet**](#what-makes-it-different) · [**Workspace Tour**](#workspace-tour) · [**Quick Start**](#quick-start) · [**简体中文**](#简体中文)

</div>

<br />

![Micro-Planet Bioscience Workspace](docs/images/01-home.png)

---

## Why Micro-Planet Bioscience?

Most biomedical AI tools are purely reactive: you prompt a chat box, wait through slow serial steps, and receive unverified prose. **Micro-Planet Bioscience** turns that model upside down—combining an **always-ready Proactive Biomedical Model** with a **high-speed, local-first scientific workbench** where every conversation, PDF, dataset, annotated manuscript, and API key stays strictly on your own computer.

---

## What Makes It Different

### 1. The World's First Proactive Biomedical Research Model Architecture
*From passive Q&A to an always-aware research partner with OS-level agency and strict draft-first safety.*

| Proactive Biomedical Assistant (`/agent`) — Voice, Session Bridge & Quick Actions | OS-Level Proactive System Operator & Floating Desktop Orb |
|---|---|
| ![Proactive Biomedical Agent](docs/images/11-proactive-agent-en.png) | ![Proactive OS Agent](docs/images/15-proactive-os-en.png) |

- **Live Workspace Session Bridge:** Fuses the proactive assistant directly with your active project's conversations, findings, and generated artifacts—while strictly isolating memory across projects and sessions.
- **Knowledge Folder Watchers & Daily Research Briefs:** Continuously watches mounted local research folders for new papers or datasets, prepares proactive literature summaries and weekly plans, and surfaces actionable suggestion cards.
- **OS-Level Agency & Floating Desktop Orb:** An always-on-top edge-docking orb paired with full-duplex live voice conversation, system telemetry, window/app automation, and instant Emergency Pause—with **mandatory draft-first human confirmation** before anything ever leaves your computer.

### 2. Autonomous Parallel Execution & Concurrent Multi-Session Workbench
*Answers stay visible without rollbacks. Clean separation of final Results vs. Working Files.*
- **Model-Autonomous Reasoning & Parallel Batching:** Instead of rigid rule-based loops, the agent matches effort to the task—responding in one pass for translations or calculations while dispatching parallel batches of database lookups, file reads, and multi-step Python/R scripts for scientific queries.
- **True Multi-Session Concurrency & Persistent Kernels:** Run multiple research conversations side-by-side without blocking, each backed by its own warm persistent Python session and strictly separated **Results** vs. **Working Files**.
- **2026 Bio-Model Hub & Hypothesis Exploration:** Built-in zero-bloat adapter hub for **Boltz-2**, **AlphaFold 3 / Kinome**, **AlphaGenome**, **Evo 2**, **ESM3**, **TxGemma**, and **Cell2Sentence**, alongside BFTS hypothesis branching and automated figure quality critique.

### 3. Verifiable Science — Zero Hallucinated Citations
*Every claim is audited against real tool outputs; every run can be exported cleanly.*
- **Automated Identifier & Statistical Audit:** Verifies cited PMIDs, DOIs, NCT IDs, and confidence-interval / *p*-value consistency against retrieved tool outputs before delivery.
- **Open Scientific Export Formats:** Export workflows to reactive **Marimo** (`.py`) notebooks, **Typst** publication sources, declarative **MolViewSpec** (`.mvsj`) 3D molecular scenes, **W3C RO-Crate** bundles, offline `replay.html`, and re-runnable `replay.py` scripts.

### 4. Living Literature, Auto-Discovery & Manuscript Review
*Turn scattered local PDFs, guidelines, and drafts into a structured lab brain.*
- **One-Click Research Folder Discovery & Bi-Temporal Memory:** Automatically discovers unmounted folders on Desktop, Documents, Downloads, and Zotero (literature, regulations, protocols, datasets) and unifies full-text FTS5 search with bi-temporal memory that supersedes outdated facts without erasing history.
- **Full Reference & PDF Manager:** Import/export **RIS, BibTeX, EndNote, CSL-JSON**, annotate PDFs, archive web/regulatory guidelines, and manage citations alongside **116+ bilingual skills** and community scientific hubs.
- **In-App Spreadsheet & Word Track-Changes Review:** Inspect multi-sheet Excel/CSV/TSV workbooks and add/review native Microsoft Word comments and tracked changes with automatic backup of the original file.

### 5. Fast Cached Bio Connectors, Local Privacy & Effortless Setup
*38 cached connectors, live MCP diagnostics, and one-click runtime installers.*
- **38 Cached Biomedical Connectors + Live MCP Store:** High-speed local WAL-cached access to PubMed, Europe PMC, OpenAlex, UniProt, Ensembl, ClinVar, gnomAD, GTEx, STRING, Reactome, ChEMBL, Open Targets, openFDA, ClinicalTrials.gov, GEO, and more—plus live MCP probing and one-click connection to 5 zero-auth biomedical MCP servers.
- **Model & Runtime Freedom:** Log in with ChatGPT, connect 16+ providers, run **100% offline with Ollama / LM Studio**, or opt into curated free Kilo Gateway models. Built-in one-click installers handle **R**, scientific Python packs, and core bioinformatics CLI tools (`plink2`, `iqtree2`, `muscle`, `diamond`, `vina`, `ffmpeg`).
- **Zero-Loss Autonomous Updates:** Pre-upgrade database snapshots, Junction-protected user data, and **180-day offline grace** keep every conversation, paper, skill, and package intact across upgrades.

---

## Workspace Tour

| 2026 Bio-Model Hub (`Resource Center → Bio-Models`) | Performance & Accelerators Telemetry |
|---|---|
| ![Bio-Model Hub](docs/images/13-biomodels-en.png) | ![Performance Diagnostics](docs/images/14-diagnostics-en.png) |

| Literature Manager — Papers, Regulations & Citations | Resource Center — Skills, Databases, MCP & Tools |
|---|---|
| ![Literature Manager](docs/images/08-papers.png) | ![Resource Center Skills](docs/images/06-skills.png) |

---

## Under the Hood

![Micro-Planet Bioscience System Architecture](docs/images/architecture.svg)

![End-to-End Research Workflow](docs/images/task-flow.svg)

### Biomni-Eval1 Benchmark Results

Evaluated end-to-end on the full **433-question official Stanford Biomni-Eval1 suite** in real visible Task Windows (`v0.2.4.1` · `gpt-6.1-terra`, 100% completed, **0 errors / 0 empty answers**):

- **Overall:** **`345 / 433` (`79.7%`)** — up **+18.3 pts** from the `v0.2.2` full baseline (`266 / 433`, `61.4%`).
- **`LAB-Bench SeqQA`:** **`98.0%` (`49/50`)** vs. Stanford Biomni-A1 `81.9%` / Human `78.8%`.
- **`LAB-Bench DbQA`:** **`90.0%` (`45/50`)** vs. Stanford Biomni-A1 `74.4%` / Human `74.7%`.

| Task Category | Passed / Total | Accuracy | Reference |
| --- | ---: | ---: | --- |
| `lab_bench_seqqa` | **49 / 50** | **98.0%** | Biomni-A1: 81.9% · Human: 78.8% |
| `lab_bench_dbqa` | **45 / 50** | **90.0%** | Biomni-A1: 74.4% · Human: 74.7% |
| `gwas_variant_prioritization` | **38 / 43** | **88.4%** | `v0.2.2`: 76.7% |
| `gwas_causal_gene_opentargets` | **40 / 50** | **80.0%** | `v0.2.2`: 78.0% |
| `patient_gene_detection` | **39 / 50** | **78.0%** | `v0.2.2`: 56.0% |
| `screen_gene_retrieval` | **37 / 50** | **74.0%** | `v0.2.2`: 58.0% |
| `gwas_causal_gene_pharmaprojects` | **36 / 50** | **72.0%** | `v0.2.2`: 64.0% |
| `rare_disease_diagnosis` | **21 / 30** | **70.0%** | `v0.2.2`: 53.3% |
| `gwas_causal_gene_gwas_catalog` | **35 / 50** | **70.0%** | `v0.2.2`: 62.0% |
| `crispr_delivery` | **5 / 10** | **50.0%** | `v0.2.2`: 40.0% |
| **Total** | **345 / 433** | **79.7%** | `v0.2.2`: 61.4% |

---

### How It Compares to Open-Source Biomni

Micro-Planet Bioscience builds on Stanford SNAP Lab's [Biomni](https://github.com/snap-stanford/Biomni) (Apache-2.0), re-architecting the runtime into a proactive, concurrent, local-first scientific workbench:

| Capability | Open-Source Biomni | Micro-Planet Bioscience |
|---|---|---|
| **Form factor & Agency** | Passive Python library | **Proactive Biomedical Research Model** (`/agent`, live Session Bridge, voice, floating orb, OS Operator) + desktop app |
| **Execution engine** | Serial single-turn loop | Autonomous epistemic routing, concurrent multi-session pool, parallel batches, warm Python kernels, zero answer rollbacks |
| **Bio-Model ecosystem** | Classic sequence/tool wrappers | Integrated **2026 Bio-Model Hub** (Boltz-2, AlphaFold 3, AlphaGenome, Evo 2, ESM3, TxGemma, Cell2Sentence) + 38 cached connectors + 235 verified tools |
| **Evidence & exports** | Console logs | Automated citation & statistical audit, **Marimo / Typst / MolViewSpec / RO-Crate** exports, offline `replay.html` & `replay.py` |
| **Memory & knowledge** | Stateless / basic files | Auto-discovered local research folders + FTS5/vector hybrid bi-temporal memory + strict project/session isolation |
| **Maintenance & privacy** | Manual pip setup | Autonomous verified auto-updater, 1-click R & bioinformatics CLI installers, 180-day offline grace, 100% local `ui_data/` |

---

## Quick Start

### Windows & macOS (Recommended — Desktop Installers)

- **Windows (10 / 11):** Download **`MicroPlanetBioscience-Setup-*.exe`** from the [**Latest Release**](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest) (per-user install, no administrator rights needed).
- **macOS (Apple Silicon & Intel):** Download **`MicroPlanetBioscience-*-macOS-arm64.dmg`** (M-series) or **`MicroPlanetBioscience-*-macOS-x64.dmg`** (Intel), open it, and drag **Micro-Planet Bioscience** into **Applications**.
- Launch **Micro-Planet Bioscience**, pick a free starter model, ChatGPT login, API provider, or local Ollama in **Settings → Models**, and let background packs & one-click R/CLI installers configure your environment automatically.

*(Installers are currently unsigned; on Windows SmartScreen choose **More info → Run anyway**, and on macOS right-click → **Open** on first launch.)*

### From Source (Windows, macOS, or Linux)

Requires **Python 3.12+** and **Node.js 20+**.

- **Windows:** run `install.bat` (or `install.ps1`), then `start.bat`.
- **macOS / Linux:**
  ```bash
  ./install.sh
  ./start.sh
  ./stop.sh
  ```

---

### Optional Biomni Data Lake (Not Bundled)

The installer stays lean and does **not** bundle the 9.5 GB Biomni data lake. Core tools automatically fall back to zero-key online APIs when no local files are present. For offline speed and higher benchmark accuracy (eliminating transient `rest.ensembl.org` 500s), open **Settings → Optional Components → Data lake datasets** to either:
- **Download stratified packs** directly from the official Biomni release bucket: **Starter** (`~16 MB`: `gene_info`, `omim`, `hp.obo`), **Core** (`~276 MB`, recommended: adds DisGeNET, Virus-Host PPI, MSigDB/MouseMine, GWAS Catalog, miRDB), or **DepMap** (`~1.3 GB`).
- **Mount an existing local directory** (e.g. from a Biomni-Lite install) or set `BIOMNI_DATA_LAKE_DIR`.

---

## Documentation

- **Guides:** [Product Guide](docs/GUIDE.md) · [Skill Catalogue](docs/SKILLS.md) · [Tool Catalogue](docs/TOOLS.md) · [Changelog](CHANGELOG.md)

---

## 简体中文

<div align="center">

![Micro-Planet Bioscience 全球首个主动生物医学科研模型](docs/images/12-proactive-agent-zh.png)

</div>

**Micro-Planet Bioscience** 基于斯坦福大学 [Biomni](https://github.com/snap-stanford/Biomni)（Apache-2.0）深度重构，将**「全球首个主动生物医学科研智能体模型架构」**与**本地优先（Local-First）的高速科研工作台**融为一体——所有会话、文献 PDF、实验数据、修订文稿与 API Key 均 100% 留在你本机。

### 核心能力亮眼升级

- **全球首个主动生物医学模型架构（`/agent`）**：通过 **实时会话桥接（Session Bridge）** 直接感知当前项目进度、记忆与产物；持续监听挂载资料库中的新增文献与数据并生成科研建议卡片；支持双工实时语音对话、桌面置顶悬浮球与系统级操作代理——所有对外发送或写入操作严格执行**「草稿先行、人工确认」**。
- **零退回极速执行与真多会话并发**：采用**模型自主决策 + 同轮并行批处理**（纯翻译/计算 1 步直出，专业科学问题自主并行查库与文献核实），彻底消除答案闪现后退回重跑的卡顿；支持**多会话并发执行**、每会话独立热持久化 Python 内核，并严格区分**「最终结果」**与**「中间产物」**。
- **38 个高速缓存科研直连器 & 2026 生物基座模型枢纽**：本地 SQLite TTL 缓存与连接池加速常用生物医学数据库检索；内置轻量级 **2026 Bio-Model Hub**（统一接入 Boltz-2、AlphaFold 3 / Kinome、AlphaGenome、Evo 2、ESM3、TxGemma、Cell2Sentence），配合假设树推演（BFTS）与图表质量自动审查。
- **活的知识库与双时态记忆**：一键只读发现桌面/文档/Zotero 中的本地科研目录，融合 FTS5 全文与向量混合检索（自动识别新旧冲突并覆盖过期事实），并严格隔离跨项目/跨会话上下文，绝不串台。
- **开放科研导出、一键环境安装与无损自动更新**：支持导出 **Marimo (`.py`)**、**Typst**、**MolViewSpec (`.mvsj`)** 与 **W3C RO-Crate** 标准包；支持设置页**一键安装 R** 与主流生信命令行工具；自带 SHA-256 校验后台静默自动更新、升级前快照备份、180 天离线宽限期与目录保护，升级永不丢数据。

> **Biomni-Eval1 全量 433 题实测（`v0.2.4.1` · `gpt-6.1-terra`）：** 总分 **`345 / 433（79.7%）`**（全部有效完成，`0` 报错/`0` 空答，较 `v0.2.2` 的 `61.4%` 提升 **`+18.3%`**）；其中 **`LAB-Bench SeqQA 98.0% (49/50)`**（官方 Biomni-A1 `81.9%` / 人类 `78.8%`）、**`LAB-Bench DbQA 90.0% (45/50)`**（官方 `74.4%` / 人类 `74.7%`）。

> **可选 Biomni 数据湖（不打入安装包）：** 安装包保持轻量，未装数据湖时核心工具自动回退零密钥在线 API。如需毫秒级离线查询与更稳定评测表现，可在 **「设置 → 可选组件 → Data lake datasets」** 中一键下载分层包（精简验证包 `~16 MB` / 高频核心包 `~276 MB` / DepMap `~1.3 GB`），或直接挂载已有本地 `data_lake` 目录（也可设置环境变量 `BIOMNI_DATA_LAKE_DIR`）。

> 下载最新桌面安装包与查看完整更新日志请前往 [**GitHub Releases**](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest) 与 [**CHANGELOG.md**](CHANGELOG.md)。
