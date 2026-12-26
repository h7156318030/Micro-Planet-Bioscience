# Micro-Planet Bioscience v0.2.1

**Micro-Planet Bioscience v0.2.1** delivers a faster, cleaner, non-backtracking research workflow alongside a **Proactive Biomedical Agent** architecture, high-speed cached database connectors, an interactive **2026 Bio-Model Hub**, automated local research-folder discovery, open scientific export formats, and seamless zero-data-loss updates.

---

## What's New

### 1. Proactive Biomedical Model Architecture (`/agent`)
- **Live Workspace Session Bridge:** Connects the proactive assistant directly to your active project's sessions, memory notes, and artifacts—while keeping projects and sessions strictly isolated.
- **Background Research Watchers & Approval Guardrails:** Monitors mounted knowledge folders for newly added papers or datasets, prepares proactive summaries and reminders, and enforces draft-first confirmation before any external send or write.
- **Duplex Live Voice & Floating Orb:** Real-time bilingual voice conversation UI paired with the always-on-top desktop floating orb.

### 2. Faster, Non-Backtracking Execution & True Multi-Session Concurrency
- **No Answer Rollbacks:** Eliminated redundant post-answer send-back loops so streamed answers stay visible and verifiable without flashing back to repeated tool runs; verification and plan notes appear cleanly below the answer instead.
- **Model-Autonomous Verification & Parallel Batching:** Removed mechanical keyword-based tool stripping—the agent keeps lightweight routed tools and chooses autonomously between instant single-pass replies (e.g., translation/calculations) and parallel database/file-read batches for scientific rigor.
- **Concurrent Multi-Session Execution & Clean Startups:** Replaced legacy single-agent pre-loading with a lightweight native runtime (**3.6× faster startup**) and enabled **concurrent multi-session execution** with zero extra idle background processes.
- **Clear Separation of Results vs. Working Files:** Improved file hand-over and exact whole-filename matching keep final deliverables cleanly under **Results** while separating search traces, scripts, drafts, and plans (`plan.md`) into **Working Files**.

### 3. High-Speed Biomedical Engine, Memory & 2026 Bio-Model Hub
- **38 Cached Biomedical Connectors & Jev Screening:** Persistent SQLite TTL caching and pooled HTTP connections accelerate repeated database queries (UniProt, PubMed, ClinVar, ChEMBL, Open Targets, ClinicalTrials.gov, GEO, Ensembl, Reactome, openFDA, and more), paired with multi-way concurrent literature screening and 80/20 context budgeting.
- **Knowledge Autodiscovery & Bi-Temporal Memory:** One-click read-only scanning of Desktop, Documents, Downloads, and Zotero folders with automatic category suggestions (literature, regulations, protocols, datasets) and unified FTS5/vector recall with conflict superseding.
- **BFTS Hypothesis Exploration & Publication Figure Critic:** Branch and prune competing research hypotheses, automatically inspect generated figures for resolution/blank-canvas defects, and strip publisher URL suffixes (e.g., `/full`) during DOI verification to prevent false alarms.
- **2026 Bio-Model Hub (`Resource Center → Bio-Models`):** Unified zero-bloat adapter hub with live connectivity probing and clean setup guidance for **Boltz-2**, **AlphaFold 3 / Kinome**, **AlphaGenome**, **Evo 2**, **ESM3**, **TxGemma**, and **Cell2Sentence**.

### 4. Open Scientific Exports, Live MCP Diagnostics & Effortless Maintenance
- **Modern Scientific Exports & Protocols:** Export workflows to reactive **Marimo** (`.py`) notebooks, **Typst** publication sources, declarative **MolViewSpec** (`.mvsj`) 3D scenes, and **W3C RO-Crate** bundles, plus sandboxed MCP Apps (`ui://`) and A2A Agent Card discovery (`/.well-known/agent.json`).
- **One-Click R & CLI Tool Installers + Silent Extension Packs:** Added one-click installation for **R** directly inside **Settings → Diagnostics**, plus one-click Windows installation for `plink2`, `iqtree2`, `muscle`, `diamond`, `vina`, and `ffmpeg`, and silent background setup for persistent scientific packs.
- **Live MCP Probing & Clean Tool Catalog:** Live-probe all MCP endpoints, connect 5 zero-authentication biomedical MCP servers in one click, and automatically quarantine incompatible stock tools.
- **Autonomous Auto-Updater & Zero-Loss Upgrades:** Background release checking, SHA-256 verification, pre-upgrade SQLite snapshots, **180-day offline grace**, and Windows installer Directory Junction preservation keep your conversations, memory, knowledge libraries, custom skills, and packages intact across upgrades.

---

## Downloads
- **Windows (x64):** `MicroPlanetBioscience-Setup-0.2.1.exe`
- **macOS (Apple Silicon `arm64`):** `MicroPlanetBioscience-0.2.1-macOS-arm64.dmg`
- **macOS (Intel `x64`):** `MicroPlanetBioscience-0.2.1-macOS-x64.dmg`
