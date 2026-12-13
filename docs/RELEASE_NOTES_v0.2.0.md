# Micro-Planet Bioscience v0.2.0

**Micro-Planet Bioscience v0.2.0** transforms the desktop workbench into a complete **OS-Level Proactive System Agent** paired with an always-accessible **Desktop Floating Orb**, **Real-Time Live Voice Conversation**, a **60-Second Newcomer Quick Start Wizard**, **One-Click Best Free Model Auto-Selection (Kilo Gateway)**, and a **Streamlined Settings Architecture** with all non-functional stubs removed.

---

## 1. OS-Level Proactive System Agent & Highest-Privilege Operator Mode

Benchmarked against modern OS-level desktop agent architectures (hybrid accessibility trees, persistent background daemons, and direct OS hooks), the Proactive Agent has been integrated and upgraded from a chat-only helper into a computer-wide autonomous system operator.

- **Direct OS Operator Toolset (`biomni_ui/tools/os_operator.py`):**
  - `os_system_info`: Inspects live OS version, CPU count, physical RAM usage, free disk space across all drives, active foreground window, and current permission tier.
  - `os_windows`: Enumerates visible desktop windows (`pid`, `process`, `title`) and focuses, minimizes, maximizes, restores, or closes windows on demand.
  - `os_processes`: Lists top memory-consuming processes with filtering, launches desktop applications/files/URLs, and terminates non-critical processes by PID.
  - `os_clipboard`: Reads and writes the operating system clipboard with full Unicode safety.
  - `os_notify`: Delivers native Windows and macOS desktop toast notifications.
  - `os_shell`: Runs native PowerShell (Windows) or Bash (macOS/Linux) commands directly on the machine under the active permission policy.
- **Hybrid Desktop & Browser Control:** Combines deterministic **Windows UI Automation** (`ui_tree`, `ui_read`, `ui_click`, `ui_set_text`, `ui_wait`) with visual screen capture, mouse/keyboard control (`computer_*`), native Office automation (Word/Excel/PowerPoint), browser automation (`browser_*`), and Rust-accelerated file search (`ripgrep`).
- **Highest-Privilege `System Operator` Tier (`action_tier = "system"`):**
  - Added alongside `manual`, `auto`, and `full` in **Settings -> Proactive OS Agent** and **Settings -> Permissions** (`GET/PUT /api/os-operator`).
  - Unlocks autonomous cross-folder file operations, OS shell execution, process management, and desktop/browser automation without mid-task permission stalls.
  - Includes a mandatory full audit log (`ui_data/action_rules.jsonl`) viewable in-app and a one-click **Emergency Pause / Resume** switch that immediately halts all privileged actions.
- **Persistent Background Daemon:** Re-integrates Idle Watch, Daily Morning Briefs, Commitments Date Scanning, Inbox notifications, Dream Pass memory consolidation with version rollback, and cross-session task continuation.

---

## 2. Desktop Floating Orb & Real-Time Live Voice Conversation

- **Always-On Desktop Floating Orb (`biomni_ui/companion.py`, `ProactiveAgent`):**
  - Transparent, draggable, edge-docking floating orb that stays above desktop windows on Windows (or inside the app window on macOS/web) with customizable appearance (`Settings -> Proactive OS Agent`).
  - Automatically inherits dynamic desktop launcher ports (`BIOMNI_API_PORT` and `BIOMNI_WEB_PORT`), fixing connection issues when default ports are occupied.
- **Full-Duplex Live Voice UI (`/agent`, `live-voice.tsx`, `voice-chat.tsx`):**
  - Interactive real-time voice conversation inside the floating orb chat window with background "keep talking" window hiding, teal active-voice orb indicator, configurable STT/TTS engines, and local voice packs (`Settings -> Voice`).

---

## 3. 60-Second Newcomer Quick Start Wizard & Home Starter Cards

Built directly from real-world fresh-install testing to eliminate first-run friction for new users:

- **Calm 3-Step First-Launch Wizard (`/setup`):**
  - **Step 1 — Instant Language Switch:** Toggle between English and Chinese immediately at the top of the screen.
  - **Step 2 — 1-Click AI Connection:** Either auto-connect the fastest verified free Kilo model with one click (no account required), or pick a mainstream provider preset (DeepSeek, Anthropic Claude, OpenAI, Alibaba Qwen/Bailian, SiliconFlow, Zhipu GLM, or local Ollama), paste one API key, and verify live.
  - **Step 3 — Floating Orb & OS Authority:** Choose desktop orb visibility and optionally activate OS System Operator mode before entering the workspace.
- **Non-Intrusive First-Run Trigger (`FirstRun`):** Only opens `/setup` when no AI model is ready yet—never interrupts newcomers over optional dependencies such as R, Scanpy, or PDF extras.
- **Home Quick Start Cards:** New workspaces with zero sessions now display four one-click action cards (OS Proactive Agent & Voice, Auto-Pick Best Free Model, Literature & Data Extraction, System Operator Permissions) instead of empty tables.

---

## 4. Smart Kilo Best-Free Model Auto-Selector

- **Live Parallel Model Probing (`biomni_ui/models/kilo_selector.py`, `GET /api/models/kilo-best`, `POST /api/models/kilo-auto-setup`):**
  - Eliminates guessing across hundreds of raw Kilo Gateway model IDs.
  - Probes curated, tool-capable free models in parallel (`nvidia/nemotron-3.5-lightning:free`, `nvidia/nemotron-3.5-super-vl:free`, `recursive/flint-v1.1:free`, `meta/muse-ember-1.1:free`, `nvidia/nemotron-3-ultra-550b-a55b:free`), displays live response latencies in milliseconds, and activates the fastest working model in one click.
- **Upgraded Fresh-Install Default:** Replaced the slow/timing-out default model with `nvidia/nemotron-3.5-lightning:free` (1M context window, fast tool calling) plus `nvidia/nemotron-3.5-super-vl:free` (1M context, multimodal vision + tools) and `recursive/flint-v1.1:free` as ready fallbacks.

---

## 5. Streamlined Settings (Non-Functional Stubs Removed)

- **Reduced Settings Navigation from 21 to 12 Functional Sections** organized into three clear groups (**AI**, **Workspace**, **System**).
- **Removed Non-Functional / Stub UI Pages:**
  - Removed **Compute (SSH Hosts)** (previously stored records and ran `echo` only without executing remote analyses).
  - Removed **Classification Service (TypeSafe Jev)** (external proprietary key stub).
  - Removed **Agent -> Agent Framework** tab (uninstalled external CLI stub entries).
  - Removed **Usage -> Quality** tab (CLI-only empty placeholder superseded by the built-in interactive **EvalBench Lite** benchmark under **Settings -> Models -> Benchmark**).
- **Consolidated System & Data:** Combined Diagnostics + Performance Telemetry (`PerfCard`), Updates & Notifications, Python/R Runtime, Token Usage, and Storage/Archive/Data management into clean tabs under **System & Data**, preserving all legacy `?section=` links via automatic aliases.

---

## 6. Verification & Quality Summary

- **Backend Automated Tests:** 141 unit tests passing across OS Operator (`test_os_operator.py`), action permission tiers (`test_action_rules.py`, `test_code_review.py`), device automation (`test_device_agent.py`), file search (`test_file_tools.py`), Code Mode SDK & performance harness (`test_mpb_sdk.py`), preferences, and provider/model registries.
- **Frontend Verification:** Zero TypeScript errors (`tsc --noEmit`), streamlined navigation test suite passing (`settings-nav.test.mts`), and clean Next.js static export including `/agent` and `/setup`.
- **Packaged Runtime Smoke Test:** Verified on the staged Windows desktop bundle with `version = 0.2.0`, auto-detected Rust `ripgrep 16.0.0`, Rust `orjson`, HTTP/2 `h2`, `/api/os-operator`, `/api/companion`, `/api/proactive`, `/api/models/kilo-best`, `/api/perf`, `/agent`, and `/setup`.

---

## Installers

- **Windows (x64):** `MicroPlanetBioscience-Setup-0.2.0.exe` (includes bundled Rust `ripgrep 16.0.0`, `orjson`, `h2`, desktop floating orb, and updated fast free model defaults)
- **macOS (Apple Silicon `arm64`):** `MicroPlanetBioscience-0.2.0-macOS-arm64.dmg`
- **macOS (Intel `x64`):** `MicroPlanetBioscience-0.2.0-macOS-x64.dmg`
