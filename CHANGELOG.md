# Changelog

All notable changes to **Micro-Planet Bioscience** are documented in this file.

## [v0.2.4.5] - 2026-12-31

### Changed
- **First-Launch Welcome & Researcher Profile Setup (Removed Verification-Code Gate):** Replaced the mandatory email/OTP verification modal with a friendly bilingual Welcome Screen offering zero-login CV upload/paste (PDF, Word, PPT, TXT, MD) and Smart Academic Search (OpenAlex + ORCID + PubMed + Exa) with auto-populated editable profile fields and one-click skip.

### Fixed
- **Packaged `.exe` Version Self-Update Loop:** Copied `pyproject.toml` into `stage\app\` inside `build-windows.ps1` so packaged builds report their true version instead of `0.0.0`.
- **In-App PDF & Office Viewing in Packaged `.exe`:** Added `pymupdf==2.0` and `psutil==7.2.2` to `core-requirements.txt`, added `pdfplumber`/`PyPDF2`/`pypdfium2` fallbacks in `office.py` and `pdf_review.py`, and guarded `psutil` in `compute_status.py` (fixing `/api/compute/notebooks` HTTP 500 + CORS errors in Diagnostics).
- **Attachments, Results & `ui_data/workspace_data` Guards:** Allowed user files inside `ui_data/workspace_data/`, `papers_pdf/`, and `profile_cv/` across `files.py`, `office.py`, `file_tools.py`, and `native_agent.py`; switched remaining `srv.manager.roots` routes (`_reviewable`, `/api/office-text`, `/api/files/sheet`, `/api/files/pdf`, `/api/files/zip`, `/api/mentions`, project/assistant audit exports) to include uploads & results; resolved `file`/`skill` mentions even before `agent_ready`; upgraded `_adopt_draft` to return exact per-file path mappings.
- **CV Recognition & Multi-Source Smart Search:** Added `<think>` stripping and deterministic local heuristic CV parsing fallback (`profile.py`), upgraded `/api/profile/import/search` to aggregate OpenAlex + ORCID + PubMed + Exa with zero-LLM support, and added `auto_save` toggle (default ON) in Settings → Profile.
- **Papers Duplicate Migration Race & Updater 404:** Guarded `ALTER TABLE` migrations in `papers._db()` with a lock and duplicate-column handling; forced GitHub re-check in `POST /api/update/download-installer` when `force=true` or `installer_url` is absent.
- **Static Export & Navigation Polish:** Silenced Next.js RSC `.txt` prefetch 404 spam in `launcher.py`, fixed home `"Literature & Data Extraction"` link target to `/knowledge?tab=papers`, and cleaned mixed Chinese strings in English UI (`data_lake.py`, `proactive_jobs.py`).

## [v0.2.4.4] - 2026-12-28

### Fixed
- **Duplicate Attachment Chip & File-Only Send (`workspace.ts`, `composer.tsx`):** Prefer server-persisted `attachments` events over optimistic `seq: 0` draft events and deduplicate by both path and filename so attached files never appear twice after sending; enable submitting file-only messages with a default analysis prompt when no text is typed.

## [v0.2.4.3] - 2026-12-28

### Fixed
- **Clean File Attachments in Composer & Chat Bubbles (`use-workspace-tasks.ts`, `composer.tsx`, `conversations.py`, `workspace.ts`, `workspace-turn-list.tsx`):** Stopped inserting `@filename` text into the composer textarea when dragging/picking files (files show cleanly as cards above the box only), persisted attached file metadata as an `attachments` task event, and rendered clickable attachment cards inside sent user message bubbles.

## [v0.2.4.2] - 2026-12-28

### Fixed
- **Non-image File Upload, Attachment & Preview (`files.py`, `conversations.py`, `use-workspace-tasks.ts`, `composer.tsx`, `attachment-cards.tsx`):** Allowed `ui_data/uploads/` and `ui_data/results/` in `files.is_app_data()` while keeping secrets/settings/DB blocked; expanded allowed source, office, and bioinformatics extensions (`.py`, `.r`, `.sh`, `.yaml`, `.yml`, `.toml`, `.xml`, `.sql`, `.log`, `.vcf`, `.gff`, `.gff3`, `.gtf`, `.sam`, `.bam`, `.gb`, `.gbk`, `.ab1`, `.doc`, `.ppt`, `.rtf`, `.odt`, `.ods`, `.htm`, `.bmp`, `.tif`, `.tiff`, `.npy`, `.npz`, `.h5`, `.hdf5`, `.rds`, `.mtx`, `.tar`, `.bz2`, `.xz`); added `_allowed_roots()` for `/api/files`, `/api/files/chem`, `/api/open`, and prompt mention injection; stopped drag/drop bubbling out of the composer; always included attached file mentions on submit; made attached file cards clickable to open directly.
- **Windows Updater Launches Installer Directly (`updater.py`, `update-section.tsx`, `update-banner.tsx`):** Replaced the hidden PowerShell silent `/S /D=...` script with opening the downloaded `.exe` installer GUI directly via `os.startfile()` (with detached `Popen` fallback), preventing silent stalls, resetting state to `ready_to_install`, guarding null backup metadata, and updating UI labels.
- **Task Artifact Recognition & Classification (`artifact-groups.ts`, `artifact-role.ts`, `runner.py`):** Merged all `deliver` events per turn so fallback deliveries never demote earlier results to working files; classified `.csv` and `.tsv` tables as final deliverables when no specific filenames are named; skipped `plan.md` and working folders in the answer fallback `deliver` emitter.

## [v0.2.4.1] - 2026-12-27

### Added
- **6-Connection Parallel Installer Download (`updater.py`):** Uses concurrent HTTP `Range` requests (with seamless fallback to resumable single-stream download) to accelerate large GitHub Release installer downloads.

### Changed
- **Deduplicated Update Settings UI (`update-section.tsx`):** Removed duplicate download/install buttons from the release-notes card so controls live cleanly in the primary update card while keeping version title and release notes visible.

## [v0.2.4] - 2026-12-27

### Added
- **Optional Biomni Data Lake Manager (`biomni_ui/store/data_lake.py`, `Settings → Optional Components`):** Stratified on-demand downloads from the official Biomni S3 bucket (`starter` ~16 MB, `core` ~276 MB recommended, `depmap` ~1.3 GB, `full` 76 files ~11 GB) with incremental skip, atomic `.part` writes, local directory mounting, and README guidance. Core tools fall back smoothly to zero-key online APIs when absent.
- **High-Concurrency Biomni-Eval1 (`1/2/3/4/6/8/12`):** Optional concurrency selector in Settings (`evalbench-card.tsx`), raising the backend cap from `3/4` to `12`.
- **Offline Local Bio Helpers (`mpb_sdk.py`):** Added `gwas_local`, `rank_causal_genes`, `gtrd_targets`, `disgenet`, `virus_host_ppi`, `mirdb_targets`, `depmap_scores`, `omim_local`, `identify_protein_sequence`, and full-ancestor IC-weighted HPO BMA scoring (`hp.obo`) for `hpo_match_genes` and `rare_disease_diagnose`.

### Changed
- **Fast Backup-Free Auto-Update (`updater.py`, `installer.nsi`):** Replaced slow synchronous `ui_data/` zip snapshots during updates with instant SQLite WAL checkpoints, force-closing all processes under the install directory, clean `cmd.exe /c` NSIS `/S /D=...` invocation with diagnostic logging, and switching NSIS compression from `/SOLID lzma` to fast `zlib`.
- **Workspace UI & Artifact Delivery Polish (`runner.py`, `events.py`, `answer.tsx`, `steps.tsx`, `workspace-turn-list.tsx`):** Fixed conversation-dir artifact resolution (`.txt`/`.png` now appear in the right Results panel, backticked filenames render as clickable chips, inline PNGs display without broken-image fallbacks); merged duplicate execution pills into a single sleek disclosure row with real total runtime and static leading planet icon (only the top-right running badge pulses); replaced thumbs up/down with a compact leftmost `☆ 评分` action button; cleared stale deleted project IDs on `404`.
- **Biomni-Eval1 P0 Tool Fixes:** Defaulted `digest_sequence` / `find_restriction_sites` to linear DNA and dropped verbose `explanation` headers; stripped dose/time noise and conference abstracts in `crispr_screen_search` and parsed BioGRID ORCS screens; added GWAS `rsids`/`p_str`, hyphen normalization, and unique-trait auto-fetch; expanded Windows Git Bash discovery (`D:\Program Files\Git\bin\bash.exe`).

## [v0.2.1] - 2026-12-26

### Added
- **Proactive Biomedical Model Architecture (`/agent`):** Live workspace Session Bridge linking active projects and memory, read-only knowledge-folder watchers, and proactive suggestion cards with strict draft-first approval and cross-project isolation.
- **38 Cached Biomedical Connectors & Jev Screening:** Persistent SQLite WAL TTL caching, pooled HTTP connections, progressive bilingual skill/connector routing, 80/20 context budgeting, and 4-way concurrent literature screening.
- **KB Autodiscovery & Hybrid Bi-Temporal Memory:** One-click local research folder discovery and unified full-text + vector recall with bi-temporal conflict resolution.
- **2026 Bio-Model Hub & Hypothesis Exploration:** Zero-bloat adapter hub with live connectivity probes for Boltz-2, AlphaFold 3/Kinome, AlphaGenome, Evo 2, ESM3, TxGemma, and Cell2Sentence; hypothesis branching trees and automated figure quality critique.
- **Open Scientific Export Stack & Live MCP Diagnostics:** Export to Marimo (`.py`), Typst, MolViewSpec (`.mvsj`), W3C RO-Crate, sandboxed MCP Apps (`ui://`), and A2A Agent Card (`/.well-known/agent.json`); live MCP store probe and one-click connection for 5 zero-auth biomedical MCP servers.
- **Autonomous Auto-Updater & One-Click Runtime Installers:** Background release checks, SHA-256 verification, pre-upgrade snapshots, 180-day offline grace, silent persistent scientific pack setup, and one-click R & bioinformatics CLI installers.

### Changed
- **Non-Backtracking Concurrent Execution:** Removed mechanical regex tool-stripping and legacy `A1` pre-loading; switched to unified model-autonomous epistemic routing, zero post-answer rollbacks, concurrent multi-session execution, parallel file reads, deterministic result-file hand-over, whole-filename matching (`plan.md` placed under working files), and publisher URL suffix normalization during DOI verification.

## [v0.2.0] - 2026-12-12

### Added
- **OS-Level Proactive System Agent (`biomni_ui/tools/os_operator.py`, `proactive_tools.py`, `assistant.py`):** Full integration and architectural upgrade of the proactive agent into an OS-level autonomous computer operator with direct system telemetry (`os_system_info`), window control (`os_windows`), process inspection & app launch/termination (`os_processes`), Unicode-safe clipboard read/write (`os_clipboard`), native desktop notifications (`os_notify`), and direct OS shell execution (`os_shell`), alongside hybrid Windows UI Automation (`ui_tree`, `ui_click`, `ui_set_text`, `ui_read`), vision/mouse/keyboard desktop control, browser automation, and background daemon jobs (Idle Watch, Daily Brief, Commitments Scan, Inbox, Dream Pass memory consolidation).
- **Highest-Privilege `system` Permission Tier (`OS System Operator`):** Added the `system` tier (`action_rules.py`, `prefs.py`, `file_tools.py`, `code_review.py`, `device_agent.py`, `GET/PUT /api/os-operator`, `OsOperatorCard`) unlocking full autonomous OS-level authority with mandatory audit logging (`ui_data/action_rules.jsonl`) and an instant Emergency Pause / Resume switch.
- **Desktop Floating Orb & Real-Time Live Voice UI (`companion.py`, `/agent`, `ProactiveAgent`, `live-voice.tsx`, `voice-chat.tsx`):** Always-on-top edge-docking desktop floating orb (now dynamically wired to active desktop launcher ports `BIOMNI_API_PORT` / `BIOMNI_WEB_PORT`) with full-duplex live voice conversation and background keep-talking mode.
- **60-Second Newcomer Quick Start Wizard (`/setup`, `FirstRun`):** Replaced the overwhelming technical diagnostics checklist on first launch with a calm 3-step onboarding wizard (Language switch, 1-click free model or mainstream API key presets with live test, Floating Orb & OS Operator mode selection) plus one-click Quick Start cards on the home workspace.
- **Smart Kilo Auto-Best Free Model Selector (`biomni_ui/models/kilo_selector.py`, `GET /api/models/kilo-best`, `POST /api/models/kilo-auto-setup`, `KiloQuickCard`):** Replaces manual hunting through raw free model IDs with a parallel live speed/availability probe across curated tool-capable free models (`nvidia/nemotron-3.5-lightning:free`, `nvidia/nemotron-3.5-super-vl:free`, `recursive/flint-v1.1:free`) and updates fresh installer defaults to the fast 1M-context `nvidia/nemotron-3.5-lightning:free`.

### Changed
- **Streamlined Functional Settings (21 → 12 sections):** Removed non-functional and stub settings (`Compute` SSH echo-only hosts, `Classification service` proprietary Jev stub, uninstalled external `Agent framework` CLI stubs, CLI-only `Quality` tab) and consolidated secondary system pages into 3 clean groups (**AI**, **Workspace**, **System**) with full legacy URL alias compatibility.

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
