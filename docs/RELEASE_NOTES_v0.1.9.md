# Micro-Planet Bioscience v0.1.9

**Micro-Planet Bioscience v0.1.9** focuses on first-time user experience, zero-friction AI setup, cleaner settings, and fast bulk package management. Built directly from real-world fresh-install testing, this release replaces complex initial setup walls with a 60-second Quick Start Wizard, adds live parallel auto-selection of the fastest working free Kilo models, removes non-functional stub settings, fixes modal navigation bugs, and introduces one-click and multi-select batch installation for scientific packages.

---

## 1. 60-Second Newcomer Quick Start Wizard & Home Starter Cards

- **Guided First-Launch Flow (`/setup`):**
  - Replaces the technical environment-diagnostics checklist on first launch with a calm, focused onboarding wizard.
  - **Instant Language Switch:** Toggle between English and Chinese directly at the top of the screen before configuring anything.
  - **1-Click Free Start (No Account Required):** Press **Auto-connect best free model** to probe Kilo Gateway's curated tool-capable free models in parallel and automatically activate the fastest responding model.
  - **Mainstream API Key Presets:** One-click provider pills for DeepSeek, Anthropic (Claude), OpenAI (GPT), Alibaba Qwen (Bailian), SiliconFlow, Zhipu (GLM), and local Ollama—paste one API key, test connectivity live, and enter the workspace immediately.
- **Non-Intrusive First-Run Detection (`FirstRun`):** Only opens `/setup` when no AI model is configured yet. Optional packages (such as R, Scanpy, or extra PDF tools) no longer block or interrupt new users on first boot.
- **Home Quick Start Cards (`ProjectsHome`):** Fresh workspaces with zero sessions now display four one-click entry cards (**Auto-Pick Best Free Model**, **Literature & Data Extraction**, **Scientific Packages & Tools**, **Performance & Accelerators**) rather than empty lists.

---

## 2. Smart Kilo Best-Free Model Auto-Selector

- **Live Parallel Speed & Health Probing (`biomni_ui/models/kilo_selector.py`, `GET /api/models/kilo-best`, `POST /api/models/kilo-auto-setup`):**
  - Eliminates manual hunting across hundreds of raw Kilo Gateway model IDs.
  - Probes top curated, tool-capable free models in parallel (`nvidia/nemotron-3.5-lightning:free`, `nvidia/nemotron-3.5-super-vl:free`, `recursive/flint-v1.1:free`, `meta/muse-ember-1.1:free`, `nvidia/nemotron-3-ultra-550b-a55b:free`), displays live latencies in milliseconds, and activates the fastest working model with a single click.
  - Available both in `/setup` and at the top of **Settings -> Models** (`KiloQuickCard`), as well as inside the one-time Kilo consent banner.
- **Upgraded Fresh-Install Defaults (Windows & macOS):** Replaced slow/timing-out default free entries with `nvidia/nemotron-3.5-lightning:free` (1M context window, fast tool calling) plus `nvidia/nemotron-3.5-super-vl:free` (1M context, multimodal vision + tools) and `recursive/flint-v1.1:free` as ready fallbacks.

---

## 3. One-Click & Multi-Select Batch Scientific Package Installer

- **Resource Center -> Packages (`biomni_ui/store/availability.py`, `POST /api/resources/install-batch`, `software-list.tsx`):**
  - **One-Click Install per Package:** Install any supported missing Python package, R package, or dataset directly from its card without being forced through a mandatory two-step dry-run preview (dry-run **Preview** remains available as an optional button).
  - **Multi-Select Batch Installation:** Tick checkboxes across up to 30 missing packages at once (or click **Select visible**) and click **Batch install** to queue and install them sequentially in the background.
  - **Selectable PyPI Mirrors & Rust `uv` Acceleration:** Switch between **Official PyPI**, **Tsinghua Mirror**, and **Aliyun Mirror** directly in the batch toolbar; automatically accelerates Python package installs via Rust `uv pip install` when available (with transparent `pip` fallback).
  - **Live Queue Progress:** Real-time progress bar (`done / total`), per-package succeeded/failed summary pills, and live tail log output.

---

## 4. Streamlined Settings (Non-Functional Stubs Removed)

- **Reduced Settings Sidebar from 21 to 11 Functional Sections** grouped into three clear categories (**AI**, **Workspace**, **System**).
- **Removed Non-Functional / Stub UI Pages:**
  - Removed **Compute (SSH Hosts)** (previously only saved host records and ran `echo` without running remote analyses).
  - Removed **Classification Service (TypeSafe Jev)** (external proprietary key stub).
  - Removed **Agent -> Agent Framework** tab (uninstalled external CLI stubs).
  - Removed **Usage -> Quality** tab (CLI-only empty placeholder superseded by interactive **EvalBench Lite** under **Settings -> Models -> Benchmark**).
- **Consolidated System & Data:** Combined Diagnostics + Performance Telemetry (`PerfCard`), Updates & Notifications, Python/R Runtime, Token Usage, and Storage/Archive/Data controls into clean tabs under **System & Data**, while keeping all legacy `?section=` links resolving cleanly via aliases.

---

## 5. Bug Fixes & Reliability Improvements

- **Fixed "Back to the workspace" Button in Embedded Settings (`settings-shell.tsx`):** Clicking the top-left **Back to the workspace** button inside the embedded Settings overlay on `/` now properly closes the Settings sheet via `onClose()` instead of performing a no-op navigation to `/`.
- **Backend-Persisted Interface Language (`ui_lang`):** Synchronized the active EN/ZH interface language with `ui_data/prefs.json` alongside `localStorage` so language choices stay consistent across sessions and windows, and completed translations for all Settings section subtitles and new controls.

---

## 6. Verification Summary

- **Backend Automated Tests:** All unit tests passing across Kilo auto-best selector, batch package installer validation & mirrors, persisted `ui_lang`, Code Mode SDK (`mpb_sdk`), Rust `ripgrep` & `orjson`, Warm PyKernel Pool, provider/model registries, and file tools.
- **Frontend Verification:** Zero TypeScript errors (`tsc --noEmit`), streamlined navigation unit tests passing (`settings-nav.test.mts`), and clean Next.js static export (`20/20` routes).
- **Packaged Runtime Smoke Test:** Verified on the staged Windows desktop bundle with `version = 0.1.9`, auto-detected Rust `ripgrep 16.0.0`, Rust `orjson`, HTTP/2 `h2`, `/api/perf`, `/api/models/kilo-best`, `/setup`, `/settings`, and `/apps`.

---

## Installers

- **Windows (x64):** `MicroPlanetBioscience-Setup-0.1.9.exe` (includes bundled Rust `ripgrep 16.0.0`, `orjson`, `h2`, and upgraded fast free model defaults)
- **macOS (Apple Silicon `arm64`):** `MicroPlanetBioscience-0.1.9-macOS-arm64.dmg`
- **macOS (Intel `x64`):** `MicroPlanetBioscience-0.1.9-macOS-x64.dmg`
