<div align="center">

# Micro-Planet Bioscience

**The local-first biomedical research agent that plans, delegates, cites, reviews, and proves its work.**

*Bilingual (English / 中文) · Built on Stanford's [Biomni](https://github.com/snap-stanford/Biomni) · 100% Local Data Boundary*

[![Latest Release](https://img.shields.io/github/v/release/h7156318030/Micro-Planet-Bioscience?color=2f6b57&style=flat-square)](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-2f6b57?style=flat-square)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-5b6b62?style=flat-square)](#quick-start)

[**Download Windows Installer**](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest) · [**Why Micro-Planet**](#why-micro-planet-bioscience) · [**Workspace Tour**](#workspace-tour) · [**Architecture**](#under-the-hood) · [**Quick Start**](#quick-start) · [**简体中文**](#简体中文)

</div>

<br />

![Micro-Planet Bioscience Workspace](docs/images/01-home.png)

---

## Why Micro-Planet Bioscience?

Most biomedical AI tools stop at a chat box and a wall of unverified prose. **Micro-Planet Bioscience** is a local-first research workbench designed for real scientific work—from literature triage and database queries to persistent Python analysis, manuscript revision, and offline-verifiable audit trails.

Every conversation, PDF, annotated manuscript, and API key stays on your own computer.

---

## What Makes It Different

### 1. Multi-Role Scientific Agent & Parallel Subagents
*Plans before it acts. Delegates in parallel. Steers mid-flight.*
- **Explicit planning:** Complex research questions produce a numbered plan and clarifying questions that you can approve, edit, or skip before computation begins.
- **Specialized model roles:** Assign distinct models and reasoning effort levels to **Main**, **Planner**, **Subagent**, **Reviewer**, and **Vision** roles—pair a fast model for triage with a deep reasoning model for synthesis and review.
- **Parallel subagent pool & live steering:** Dispatch subtasks concurrently and inject mid-run guidance without losing context.
- **Persistent Python kernel per session:** Dataframes, statistical models, and generated plots stay alive across follow-up turns.

### 2. Verifiable Science — Zero Hallucinated Citations
*Every claim is audited against real tool outputs; every run can be replayed offline.*
- **Automated citation audit:** Every cited PMID, DOI, NCT number, or URL is verified against what the agent actually read—anything unseen in a tool output is flagged immediately.
- **Second-opinion review:** Run an independent Reviewer model over any finished answer to catch reasoning gaps or overclaims.
- **Audit ZIP & offline replay:** Export any conversation as a self-contained audit archive with an interactive offline timeline (`replay.html`) and a re-runnable Python script (`replay.py`)—no network required to verify your work.

### 3. A Living Literature, Regulatory & Skill Ecosystem
*Not disposable searches—a structured, searchable lab knowledge base.*
- **Full literature manager:** Import and export **RIS, BibTeX, EndNote, and CSL-JSON**; run full-text indexing; manage collections, duplicates, and citation styles; and connect with Zotero (experimental).
- **PDF annotations & standardized naming:** Read full-screen PDFs, write highlights and comments directly into PDFs, and batch-rename papers cleanly with an index CSV.
- **One-click web & regulatory archiving:** Save cited web pages and regulatory guidelines directly from answers into categorized Markdown + source manifests.
- **116+ built-in skills + 965-skill Community Hub:** Start directly from proven protocols for single-cell RNA-seq, ADME/QSAR, antibody developability, Nextflow pipelines, and clinical trial landscapes—or scan and import community scientific skills with one click.

### 4. In-App Manuscript, Spreadsheet & Document Review
*Revise deliverables right where your analysis lives.*
- **Direct spreadsheet viewer:** Inspect `.xlsx`, `.xlsm`, `.csv`, and `.tsv` tables natively with multi-sheet tabs, formatting, merged cells, frozen headers, and full-sheet search.
- **Native Microsoft Word review:** Read text and tables, add standard Word comments and tracked changes (suggest edit / suggest delete), and accept or reject revisions individually or in bulk—with automatic original-file backup before the first edit.
- **Expandable full-screen sidebar:** Keep your conversation, files, sources, and deliverables side by side, or expand any document full-screen (`Esc` to exit).

### 5. Local Privacy, Open Connectivity & Scheduled Automation
*Runs on your models, connects to your databases, never phones home.*
- **225+ biomedical tools & live Resource Center:** Direct fast access to PubMed, Europe PMC, OpenAlex, ORCID, UniProt, Ensembl, ClinVar, gnomAD, GTEx, STRING, Reactome, CIViC, ChEMBL, Open Targets, openFDA, ClinicalTrials.gov, GEO, and ENA—plus an MCP App Store, local folder mounts, live `app_inventory`, and WSL/Nextflow checks.
- **Model freedom:** Log in with a ChatGPT subscription, connect any of 16+ OpenAI-compatible providers, run **100% offline with Ollama or LM Studio**, or opt in to **free Kilo Gateway models** with a one-time consent prompt.
- **Opt-in scheduled research:** Set up recurring literature digests or database monitors in isolated projects with full run history (strictly off until you turn them on).

---

## Workspace Tour

| Resource Center — 116+ Built-In Skills, Databases, MCP & Tools | Community Hub — 965 Scanned Scientific Agent Skills |
|---|---|
| ![Resource Center Skills](docs/images/06-skills.png) | ![Community Hub](docs/images/07-library.png) |

| Literature Manager — Papers, Regulations & Citations | Scheduled Research Tasks (Opt-In Automation) |
|---|---|
| ![Literature Manager](docs/images/08-papers.png) | ![Schedules](docs/images/09-schedules.png) |

---

## Under the Hood

![Micro-Planet Bioscience System Architecture](docs/images/architecture.svg)

![End-to-End Research Workflow](docs/images/task-flow.svg)

### How It Compares to Open-Source Biomni

Micro-Planet Bioscience builds on Stanford SNAP Lab's [Biomni](https://github.com/snap-stanford/Biomni) (Apache-2.0), preserving its biomedical tool foundation while re-architecting the runtime and experience into a complete local research workbench:

| Capability | Open-Source Biomni | Micro-Planet Bioscience |
|---|---|---|
| **Form factor** | Python library + demo UI | Windows desktop app & local Next.js 16 + FastAPI workbench |
| **Agent runtime** | Single-agent loop | Multi-role agent (**Main / Planner / Subagent / Reviewer / Vision**), parallel subagent pool, mid-run steering, lazy tool groups |
| **Evidence & reproducibility** | Console logs | Automated citation audit, second-opinion review, Audit ZIP, offline `replay.html`, re-runnable `replay.py` |
| **Knowledge & literature** | One-off search | Full local literature manager (RIS/BibTeX/EndNote/CSL-JSON, PDF annotations, Zotero, web/regulatory archive) |
| **Document review** | — | Direct Excel/CSV sheet viewer, native Word track-changes & comments (with auto original backup), PDF highlighting |
| **Skills & ecosystem** | Core know-how docs | 116+ bundled bilingual skills, 965-skill scanned Community Hub, MCP App Store, live `app_inventory`, WSL Nextflow checks |
| **Models & privacy** | Configured in code | ChatGPT login, 16+ API presets, local Ollama/LM Studio, opt-in free Kilo Gateway; 100% local `ui_data/` with zero telemetry |
| **Automation** | — | Opt-in scheduled research workflows with per-schedule project isolation |

---

## Quick Start

### Windows & macOS (Recommended — Desktop Installers)

- **Windows (10 / 11):** Download **`MicroPlanetBioscience-Setup-*.exe`** from the [**Latest Release**](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest) (per-user install, no administrator rights needed).
- **macOS (Apple Silicon & Intel):** Download **`MicroPlanetBioscience-*-macOS-arm64.dmg`** (M-series) or **`MicroPlanetBioscience-*-macOS-x64.dmg`** (Intel), open it, and drag **Micro-Planet Bioscience** into **Applications**.
- Launch **Micro-Planet Bioscience**, choose whether to enable free Kilo Gateway models on first run (or add your own provider / local Ollama in **Settings → Models**), and optionally install scientific extension packs (`analysis`, `genomics`, `office-extra`) right inside the app.

*(Installers are currently self-signed / unsigned; on Windows SmartScreen choose **More info → Run anyway**, and on macOS right-click → **Open** on first launch.)*

### From Source (Windows, macOS, or Linux)

Requires **Python 3.12+** and **Node.js 20+**.

- **Windows:** run `install.bat` (or `install.ps1`), then `start.bat`.
- **macOS / Linux:**
  ```bash
  ./install.sh
  ./start.sh
  ./stop.sh
  ```

Pass `--core` (or `-Core` on Windows) to skip heavy optional scientific packages (`scanpy`, `rdkit`, etc.). Open **http://localhost:3001** once the service is ready.

---

## Documentation & Development

- **Guides:** [Product Guide](docs/GUIDE.md) · [Skill Catalogue](docs/SKILLS.md) · [Tool Catalogue](docs/TOOLS.md) · [Changelog](CHANGELOG.md)
- **Run backend:** `python -m biomni_ui.server` (FastAPI on port `8765`)
- **Run frontend:** `cd web && npm install && npm run build && npm run start` (Next.js 16 on port `3001`)
- **Test suites:** `python -m unittest discover -s biomni_ui -t . -p "test_*.py"` and `cd web && npx tsc --noEmit && npm test`

---

## 简体中文

![Micro-Planet Bioscience 中文工作台](docs/images/02-home-zh.png)

**Micro-Planet Bioscience** 是一款**本地优先（Local-First）的生物医学科研智能体工作台**（中英文一键切换），基于斯坦福大学 SNAP 实验室开源的 [Biomni](https://github.com/snap-stanford/Biomni)（Apache-2.0）深度重构。

与停留在「聊天框 + 未核实文本」的通用问答工具不同，Micro-Planet Bioscience 将**规划执行、并行子代理、引文核查、文献管理、办公文档审阅与离线审计复现**整合为一套完全运行在你本机的科研操作系统——所有对话、文献 PDF、修订稿件与 API Key 均留在本地，不收集任何遥测。

### 核心特色

- **多角色科研智能体与并行子代理**：复杂任务先规划再执行（支持审批/编辑/跳过）；可为 **主模型、规划、子代理、审阅、视觉** 独立配置模型与推理强度；支持并发子代理池、运行中实时纠偏，以及按会话隔离的持久化 Python 内核。
- **可验证科研，拒绝幻觉引文**：自动核对每个 PMID、DOI、NCT 编号与网址是否真实出自工具结果；支持独立审阅模型复核；一键导出 **审计 ZIP**（内含无需联网即可回放的 `replay.html` 与可独立复现的 `replay.py`）。
- **活的文献库、法规库与 965 社区技能市场**：内置完整文献管理器（RIS/BibTeX/EndNote/CSL-JSON、全文索引、PDF 高亮批注与规范命名、Zotero 同步、网页与监管法规一键归档），并附带 116+ 中英双语内置科研技能与支持入库前安全扫描的 965 项社区科研技能市场。
- **应用内文稿与表格审阅**：Excel / CSV / TSV 直接表格浏览与整表搜索；Microsoft Word 应用内标准批注与修订追踪（首次修改前自动保留原件副本）；侧边栏支持放大与全屏审阅。
- **开放工具生态、定时研究与本地隐私边界**：内置 225+ 生物医学工具（PubMed、Europe PMC、OpenAlex、UniProt、ClinVar、gnomAD、GTEx、ChEMBL、Open Targets、openFDA、ClinicalTrials.gov、GEO 等）、MCP 应用商店、本地挂载与默认关闭的定时科研任务；支持本地 Ollama / LM Studio 完全离线运行、ChatGPT 登录、16+ API 服务商以及一次性同意启用的 Kilo 免费模型。

> 下载 Windows 一键安装包与查看版本历史请前往 [**GitHub Releases**](https://github.com/h7156318030/Micro-Planet-Bioscience/releases/latest) 与 [**CHANGELOG.md**](CHANGELOG.md)。
