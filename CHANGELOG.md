# Changelog

All notable changes to **Micro-Planet Bioscience** are documented in this file.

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
