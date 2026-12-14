# Changelog

All notable changes to **Micro-Planet Bioscience** are documented in this file.

## [v0.1.9] - 2026-12-14

### Added
- **60-Second Newcomer Quick Start Wizard (`/setup`, `FirstRun`, `ProjectsHome`):** Replaced the technical diagnostics checklist on first launch with a calm 2-step onboarding flow (instant EN/ZH toggle, one-click free Kilo model auto-connection or mainstream API key presets with live verification) plus four one-click Quick Start cards on empty workspaces.
- **Smart Kilo Best-Free Model Auto-Selector (`biomni_ui/models/kilo_selector.py`, `GET /api/models/kilo-best`, `POST /api/models/kilo-auto-setup`, `KiloQuickCard`):** Probes curated tool-capable free Kilo models in parallel, displays live response latencies in milliseconds, and activates the fastest reliable model in one click. Updated fresh-install defaults to the fast 1M-context `nvidia/nemotron-3.5-lightning:free` alongside `nvidia/nemotron-3.5-super-vl:free` and `recursive/flint-v1.1:free`.
- **One-Click & Multi-Select Batch Package Installer (`biomni_ui/store/availability.py`, `POST /api/resources/install-batch`, `software-list.tsx`):** Added multi-select checkboxes, per-package One-Click Install buttons, selectable PyPI mirrors (Official PyPI, Tsinghua, Aliyun), automatic Rust `uv pip install` acceleration (with `pip` fallback), and a live batch progress bar with succeeded/failed summaries in Resource Center -> Packages.
- **Backend-Persisted Interface Language (`ui_lang` in `prefs.py` & `i18n.tsx`):** Synchronizes EN/ZH interface language with `ui_data/prefs.json` so language choices persist cleanly across windows and browser sessions, and completed Chinese translations for all streamlined Settings subtitles and new controls.

### Changed
- **Streamlined Settings Navigation (21 -> 11 Functional Sections):** Removed non-functional and stub pages (`Compute` SSH echo-only hosts, `Classification service` proprietary Jev stub, uninstalled external `Agent framework` CLI stubs, CLI-only `Quality` tab) and reorganized Settings into three clean groups (**AI**, **Workspace**, **System**) with full legacy URL alias compatibility.

### Fixed
- **Embedded Settings "Back to workspace" Button (`settings-shell.tsx`):** Fixed the top-left "Back to the workspace" control failing to close the embedded Settings modal when already on the home route (`/`).
- **Non-Intrusive First-Run Redirect (`first-run.tsx`):** First-run onboarding now opens only when no AI model is configured yet, never interrupting newcomers over optional dependencies such as R or Scanpy.

## [v0.1.8] - 2026-12-12

### Added
- **Code Mode Parallel Biomedical SDK (`biomni_ui/tools/mpb_sdk.py`):** Pre-injected into every Python kernel as `mpb` with `mpb.parallel({...})` concurrent thread-pool fan-out and 23 typed biomedical wrappers (PubMed, OpenAlex, Open Targets, ClinicalTrials, ChEMBL, gnomAD, ClinVar, UniProt, PDB, AlphaFold, GTEx, HPA, Reactome, STRING, openFDA, PubChem, GEO, MyGene, cBioPortal, InterPro, Enrichr, DGIdb). Collapses 6–12 sequential tool-call turns into a single parallel Python step (**6.0×** faster 6-database fan-out).
- **Warm PyKernel Standby Pool (`biomni_ui/tools/pykernel.py`, `pykernel_server.py`):** Pre-warms a background Python kernel with scientific libraries and `mpb` pre-loaded, then claims it via fast `chdir` + `rebind` IPC on new tasks while replenishing the standby slot in the background (**100.5×** faster first-step startup: `135.7 ms → 1.4 ms` P50).
- **Multi-Provider Prompt Caching & Persistent HTTP/2 Connection Pools (`messages_api.py`, `chat_api.py`, `responses_api.py`, `dbtools.py`, `lit.py`):** Strict `tools → system → penultimate message` Anthropic ephemeral cache breakpoints, unified TTFT and cached-token telemetry across Anthropic / OpenAI Chat / Responses APIs, persistent pooled `httpx.Client` (HTTP/2 via `h2`), and shared `requests.Session` connection pools (`pool_maxsize=32`) for literature and biomedical databases.
- **Bundled Rust Hot-Path Accelerators (`ripgrep`, `orjson`, `uv` fast-path):** Ships official Rust `ripgrep 16.0.0` (`rg` / `rg.exe`) in Windows and macOS installers for `search_files` with strict privacy/binary exclusions (**15.0×** faster 1,000-file regex search: `846.6 ms → 56.3 ms` P50), Rust `orjson` (`biomni_ui/core/fast_json.py`, **2.2×** faster 15k-event JSON roundtrip), and automatic `uv pip install` acceleration for scientific extension packs with seamless `pip` fallback.
- **Live Performance & Accelerator Telemetry (`GET /api/perf`, `Settings → General → Diagnostics`):** Bilingual performance card showing active accelerator engines (`Code Mode SDK`, `Rust ripgrep`, `orjson`, `Prompt caching`, `HTTP connection pool`, `uv`), average TTFT, prompt cache hit rate, warm kernel hit rate, and accelerated operation counts.

### Changed
- **Native-First Execution Guidance (`biomni_ui/agent/runner.py`):** Directs the agent to prefer native Rust-backed `search_files`, `read_file`, and `mpb.parallel(...)` over cold-spawning shell subshells.

## [v0.1.7] - 2026-12-11

### Added
- **Deterministic Scientific Recipes Engine (`/recipe`):** Parameterized, preflight-checked pipelines (`biomni_ui/agent/recipes.py`) for batch literature curation, Bulk RNA-seq (`PyDESeq2` + `GSEApy`), Single-Cell QC (`Scanpy`), and Word manuscript review with inline missing-pack detection and one-click launch.
- **Missing-Package Auto-Detect & One-Click Install:** Automatically detects `ModuleNotFoundError` during task runs and surfaces an inline banner with mirror selection (`Official PyPI`, `Tsinghua`, `Aliyun`) to install the matching scientific extension pack and retry the task.
- **Batch Structured Literature Dataset Extractor:** Extract custom or preset tabular schemas (`Drug & Target`, `Clinical Trial`, `Biomarker`) across library papers or pasted abstracts with verbatim provenance quotes, one-click Excel (`.xlsx`) / CSV export, and direct import into the Project Research World Model.
- **Institutional Literature Access (EZproxy / OpenURL):** Locally stored university/hospital EZproxy prefix and OpenURL resolver settings (`Settings → Credentials`) for direct access via institutional subscriptions.
- **Upgraded Offline 3D Molecular & Protein Workbench:** Enhanced `StructureView` (bundled offline `3Dmol.js`) with representation switching (`Cartoon` / `Stick` / `Sphere` / `Surface`), color schemes (`Chain Spectrum`, `AlphaFold pLDDT / B-factor`, `Secondary Structure`, `Element CPK`), ligand highlighting, spin/reset/theme controls, chain/atom/ligand statistics, and PNG export.
- **Reproducibility Bundle (`.zip`) & Shareable Project Packs (`.mpbpack`):** Export submission-ready project archives (`world_model.md`, `citations_audit.json`, `requirements.lock.txt`, privacy-scrubbed transcripts & scripts) and export/import portable `.mpbpack` research templates + custom skills.
- **Built-in Biomedical Model Benchmark (`EvalBench Lite`):** Curated 6-item biomedical reasoning and fabricated-PMID anti-hallucination test suite under `Settings → Models → Benchmark` with persistent side-by-side model comparison history.

### Changed
- **Full EN / 中文 Coverage:** Added complete English and Chinese translations for all 123 new strings across recipes, extractor, EZproxy, 3D viewer, reproducibility export, and EvalBench Lite.

## [v0.1.6] - 2026-12-10

### Added
- **Project-Level Research World Model:** Structured, persistent research state per project (`objective`, `hypotheses` with status/supporting/counter evidence, citation-grounded `findings` where uncited claims are automatically flagged `unverified`, key data `assets`, and `open_questions`), with 20-version snapshot history, one-click rollback, automatic prompt brief injection for new tasks in the same project, a **Research Model** tab on every project page, and a one-click **Add to Research Model** button under task answers.
- **Closed-Loop Self-Improving Skills:** Zero-extra-token post-task detector (`biomni_ui/skills/evolution.py`) that surfaces a lightweight suggestion banner after error recovery, mid-run user steering, or multi-step workflows, drafting either a new skill or a unified-diff revision to an existing user skill with mandatory user review before saving.
- **Adversarial Hypothesis Red-Team Debate Mode (`/debate`):** Structured anti-confirmation-bias research protocol (`/debate` / `/假设对抗`) that generates 3–5 competing mechanistic hypotheses, runs skeptical peer-reviewer counter-evidence checks across biomedical databases, produces a ranked hypothesis scorecard with minimal decisive falsification experiments, and imports directly into the Project Research World Model.

### Changed
- **Full EN / 中文 Coverage:** Added complete English and Chinese translations across all Research World Model, self-improving skill diff, and `/debate` UI views.

## [v0.1.5] - 2026-12-10

### Added
- **In-App Scientific Extension Pack Installer:** One-click installation from Settings / Resource Center for three curated scientific bundles (`analysis`: matplotlib/scipy/scikit-learn/statsmodels/lifelines; `genomics`: scanpy/pydeseq2/gseapy/rdkit/primer3-py; `office-extra`: python-pptx/XlsxWriter/pymupdf/tooluniverse) without bloating the base desktop installer.
- **Persistent User Package Storage (`ui_data/packages/`):** Installed extension packs are saved inside the local user data folder and automatically loaded on startup (`biomni_ui/__init__.py` and Windows/macOS launchers), surviving app upgrades and reinstalls.
- **Selectable PyPI Mirrors:** Built-in download source selector supporting Official PyPI, Tsinghua Mirror, and Aliyun Mirror for fast, reliable downloads worldwide and in mainland China, with full English / 中文 UI support.

## [v0.1.4] - 2026-12-10

### Added
- **Bundled 34 Official Plugins (`plugins/`):** Added all 34 database, knowledge, and capability plugin manifests (including `plugins/office/tools.py`, `plugins/video/`, and 32 scientific database/knowledge descriptors) to both the source repository and desktop installers.
- **Dynamic Local Port Assignment:** Both the Electron desktop shell and Python launcher now automatically pick free localhost ports when default ports (`18765` / `13001`) are occupied, injecting the active API URL via `/runtime-config.js`.
- **Automated macOS `.dmg` Builds (Apple Silicon & Intel):** Added a GitHub Actions workflow (`.github/workflows/release-macos.yml`) and portable macOS packaging scripts (`scripts/macos/`) that build, ad-hoc sign, smoke-test, and attach `arm64` and `x64` `.dmg` installers to each release.

## [v0.1.3] - 2026-12-10

### Added
- **Workspace & Modular Architecture:** Refactored `biomni_ui/` into 14 modular subpackages and upgraded `web/` to Next.js 16.4.6 with 16 workspace views, an expandable/full-screen sidebar, and grouped settings.
- **Audit Export & Offline Replay:** Export conversations as self-contained audit ZIP archives with offline `replay.html` and re-runnable `replay.py`.
- **Literature Library & Web Archiving:** Full reference manager (`papers/`) supporting RIS, BibTeX, EndNote, CSL-JSON, full-text indexing, citation formatting, Zotero sync (experimental), in-app PDF highlighting/annotations, structured PDF naming, and one-click web/regulatory document saving.
- **Files, In-App Office Review & Resource Center:** Direct spreadsheet viewer/search for Excel/CSV/TSV, in-app Microsoft Word comments and tracked changes (with automatic original-file backup), Resource Center, MCP App Store, local mounts, live `app_inventory`, and WSL Nextflow pipeline checks.
- **Scheduled Research Tasks:** Opt-in recurring research schedules with dedicated project isolation, run history, and manual *Run now*.
- **Multi-Model Roles & Subagent Pool:** Separate model and reasoning-effort settings for Main, Planner, Subagent, Reviewer, and Vision roles; parallel subagent pool; mid-run steering; and lazy tool groups.
- **Windows Installer (`MicroPlanetBioscience-Setup-0.1.3.exe`):** Updated desktop installer with bundled Python 3.12 runtime, office/document review dependencies, fixed static subpage routing, and port-conflict detection.

### Changed
- Updated repository metadata and update checker (`core/updater.py`) to `h7156318030/Micro-Planet-Bioscience`.
- Updated GitHub homepage (`README.md`) and architecture/capability/workflow diagrams.
- Preserved v0.1.1's Kilo Gateway free model consent flow and graceful startup without a configured model.

## [v0.1.1] - 2026-11-26

### Added
- First Windows graphical installer (`MicroPlanetBioscience-Setup-0.1.1.exe`) with bundled Python 3.12 runtime and Electron desktop window.
- Built-in free Kilo Gateway models with one-time consent prompt before first use.
- Graceful startup without a configured model; automatic agent warm-up once configured.

### Changed
- Default model list narrowed to Kilo free models; additional providers configurable in Settings → Models.
- Removed legacy Docker/Gradio deployment scripts and personal settings screenshot.

## [v0.1.0] / [v0.1] - 2026-11-21

### Added
- Initial lean public release of Micro-Planet Bioscience: bilingual chat & plan review, provider/model management, projects & history, file uploads & shareable result pages, 225 bundled tools, and 98 built-in biomedical skills.
