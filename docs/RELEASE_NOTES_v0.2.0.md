# Micro-Planet Bioscience v0.2.0

**Micro-Planet Bioscience v0.2.0** introduces the **OS-Level Proactive System Agent**, **Desktop Floating Orb**, **Real-Time Live Voice Conversation UI**, **Cloud-Verified Researcher Accounts (Supabase Auth + Postgres RLS)**, **Next-Generation Harness Accelerators** (bundled Rust `uv 0.13.15`, Pi-style zero-LangChain lazy startup, and Claude-style deterministic fallback context compaction), **Tauri v2 (Rust) native desktop & Win32 OS operator scaffolding**, and a **Claude/ChatGPT-grade conversation & tool-trace UX overhaul**.

---

## Highlights

### 1. OS-Level Proactive System Agent, Desktop Floating Orb & Live Voice (`/agent`)
- **Highest-Privilege System Operator (`biomni_ui/tools/os_operator.py`):** Opt-in `system` privilege tier providing live system telemetry, window control, process/app launch, clipboard access, desktop notifications, OS shell execution, Windows UI Automation (UIA), vision-guided control, instant **Emergency Pause / Resume**, and a structured OS action audit trail.
- **Desktop Floating Orb & Same-Language `/agent` Window:** Floating always-on-top desktop orb (`biomni_ui/companion.py`) with real-time voice conversation UI, background job monitoring, daily brief, and automatic EN/ZH language synchronization across main and floating windows via persisted backend `ui_lang`.
- **Fixed Settings Persistence Bug:** Resolved the `ui_settings.save` argument error that previously caused `Failed to fetch` when toggling the OS System Operator or running Kilo Auto-Setup.

### 2. Cloud-Verified Researcher Accounts & Commercialization Foundation
- **Real Email Verification & Cloud Sync (`biomni_ui/core/account.py`):** Replaced local-only forms with live **Supabase Auth** (`Sign Up` + email confirmation + cross-device `Sign In`) backed by a Row-Level-Security-protected `researcher_profiles` table where users can only read/update their own profile and cannot self-modify subscription tiers.
- **Mobile-Friendly HTTPS Verification & 3-Second Auto-Unlock:** Email confirmation links route through a public HTTPS verification landing page (working seamlessly on phones and desktop browsers), while the desktop client polls silently every 3 seconds to unlock automatically once verified.
- **14-Day Offline Grace & Strict Data Privacy:** HMAC-SHA256 integrity-sealed local session cache grants 14 days of uninterrupted offline access for laboratory/hospital networks. Local PDFs, experimental datasets, and user API keys remain strictly on the user's machine.

### 3. Harness Performance & Reliability Upgrades
- **Bundled Official Rust `uv 0.13.15`:** Packaged directly in `tools/uv.exe` alongside Rust `ripgrep 16.0.0` (`tools/rg.exe`) and wired through `BIOMNI_UV_PATH` for 10–30× faster Python package installs in the one-click & multi-select batch package installer.
- **Pi-Style Zero-LangChain Lazy Startup (4.5× Faster Cold Import):** Deferred heavy `langchain_core` and `langsmith` dependency trees via lazy proxies across `server.py`, `runner.py`, and `assistant.py`, cutting cold backend import time from **7,213 ms to 1,573 ms** with zero LangChain modules loaded at boot and live startup telemetry exposed in **Performance & Accelerators**.
- **Claude-Style Deterministic Fallback Auto-Compaction:** Added a `<2 ms` zero-latency structured compactor (`deterministic_compact_summary`) in `native_agent.py` that preserves user goals, executed tool steps, scientific identifiers (`PMID`, `PMC`, `DOI`, `NCT`, `rsID`, `ENSG`, `ChEMBL`), file paths, and errors whenever an LLM summary call is rate-limited or unavailable—preventing context overflow on long autonomous runs.
- **Tauri v2 (Rust) Native Shell & `mpb-os-ctl` Scaffolding:** Added `src-tauri/` and `.github/workflows/build-tauri-v2.yml` with a standalone Rust Win32 OS operator binary (`mpb-os-ctl`) and transparent fast-path dispatch in `os_operator.py`.

### 4. Claude / ChatGPT-Style Conversation UX Overhaul
- **Continuous Scrollable Multi-Turn Threads:** Removed forced collapsing of earlier turns (`Previous message · earlier messages`), displaying the entire conversation continuously like Claude and ChatGPT.
- **Minimal Inline Tool-Call Pills:** Collapsed verbose runtime code boxes and multi-step tool traces into sleek single-line status pills (with localized `<1 s` duration formatting and interactive `▸` / `▾` timeline expansion capped to a scrollable height).
- **Expanded Explore Capabilities with Bilingual Search:** Defaulted the home **Explore capabilities** gallery to expanded and upgraded search to match across English titles, Chinese translations, and example prompts (e.g., searching `TP53` or Chinese domain terms).
- **Streamlined Workspace:** Removed the unfinished Research Film module from workspace menus and dialogs, fixed wrapped diagnostic buttons, and completed Chinese translations across Settings, Diagnostics, Proactive Agent, and Cloud Auth error states.

---

## Verification Summary
- **Backend Unit & Harness Tests:** `47 / 47` tests passed (`test_compaction_harness`, `test_context_diet`, `test_account`, `test_os_operator`) plus live Supabase Auth health and PostgreSQL RLS security verification (`401 / 42501` blocking anonymous forged writes).
- **Frontend Build & Typecheck:** Next.js 16 static export (`22 / 22` routes including `/agent` and `/auth/callback`), standalone `tsc --noEmit` (`0` errors), and `23 / 23` frontend unit tests passed.
- **5-Round Real-Browser Interactive QA:** Verified Cloud Auth Gate, Explore Capabilities bilingual search, Settings telemetry (`ripgrep`, `uv`, `orjson`, `auto_compaction`, `lazy_startup`), OS System Operator toggle (`200 OK`), embedded `← Back to workspace`, multi-select batch package installer, `/agent` language sync, and continuous multi-turn tool-trace pills with **0 console errors** and **0 unexpected HTTP 4xx/5xx responses**.
- **Packaged Windows Runtime Smoke Test:** Verified on the staged `v0.2.0` Windows bundle with bundled Rust `rg.exe` + `uv.exe` auto-detection, lazy startup, `/api/perf`, `/api/account`, `/api/os-operator`, and `/agent`.

---

## Downloads
- **Windows (x64):** `MicroPlanetBioscience-Setup-0.2.0.exe` (includes bundled Rust `ripgrep 16.0.0`, Rust `uv 0.13.15`, `orjson`, `h2`, Electron shell, and Python scientific runtime)
- **macOS (Apple Silicon `arm64`):** `MicroPlanetBioscience-0.2.0-macOS-arm64.dmg`
- **macOS (Intel `x64`):** `MicroPlanetBioscience-0.2.0-macOS-x64.dmg`
