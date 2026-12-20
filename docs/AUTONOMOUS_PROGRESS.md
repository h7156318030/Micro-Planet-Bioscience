# Micro-Planet Bioscience — Autonomous Progress Ledger (`v0.2.1`, M0 → M10)

Branch: `feature/v0.2.1` (local only — GitHub push & Release held pending user approval).

## Measured Baseline (2026-12-18)
- `biomni/version.py`: `0.0.8` (`59` legacy LangChain imports, `10` `claude-3-*`, `66` sync `requests`)
- `import biomni_ui.server`: `4,222.7 ms` (`484` routes in `server.py` = `8,104` lines)
- `BIOMNI_UI_WORKERS` default: `10` (~0.5 GB each)
- `biomni_tools`: `288` total (`223` available, `12` conditional, `38` unimportable, `8` not-found, `6` restricted, `1` missing-deps)
- MCP App Store: `25` entries (`5` zero-auth live HTTP 200 verified, `16` OAuth DCR, `4` API key; `0` pre-connected)
- `community_connectors.json`: `0` items
- `src-tauri/`: `0.2.0`, `csp: null`

## Milestone Status
- [x] **Prior v0.2.1 Base (`d841954`)**: HTTP TTL cache, 38 fast connectors (`1499×`), Exa, `Jev` 4-way screening, 80/20 freeze, PDF section reader, kernel guards, reviewer loop, provenance DAG, execution ports, 3 publication skills, 2-round QA.
- [x] **Prior Phase A (`d16b432`)**: 180-day offline grace, autonomous auto-updater + WAL backup + NSIS triple Junctions, full-ecosystem tool cache gateway (`biomni`/`tooluniverse`/`mcp`), 5 scientific packs + background `uv` bootstrap, 5 CLI 1-click installers, 3 Office Pro skills, 2-round QA.
- [x] **M0 — Zero-Facade Reality Check (`4775eb4`)**: quarantined 53 unusable `biomni_tools` (`235` usable), live MCP probe + 1-click connect 5 free bio MCPs, `ffmpeg` CLI entry, `system_v2` truth-matrix router.
- [x] **M1 — Slim & Stop Bleeding (`4775eb4`)**: removed Compute stub from primary nav (mounted `<NotebookResources />` under Diagnostics), elastic workers `10 -> 0`, deleted orphaned `research-video-dialog.tsx`, `/apps` redirect, honest `/agent` offline indicator.
- [x] **M2 — Cold-Start Optimization & `biomni 0.0.8` Debt Cleanup**: lazy-proxied `fast_tools` & `research`, moved background loops & warm pool into FastAPI `lifespan()` (`biomni_ui.server` self-import `1,027.7 ms → 726.7 ms` [-29%], cumulative `3,739.4 ms → 3,225.9 ms`, 0 background threads on import); eliminated all `10` hardcoded retired `claude-3-*` defaults in `biomni/` (replaced with configurable `BIOMNI_DEFAULT_MODEL` / `BIOMNI_DEFAULT_FAST_MODEL` defaulting to `claude-sonnet-4-5` / `claude-haiku-4-5`). Tests: `test_v021_m2` 2/2 PASS.
- [x] **M3 — Live Progressive Skill/Connector Routing & Runtime Auto-Install**: wired `skill_router.render_routed_context()` into `native_agent.system_prompt()` (**`88.8%` schema char reduction**, `9,337 → 1,042.3 chars`; SQLite WAL cache hit **`0.410 ms`** avg); wired `optional_packages.detect_missing_pack()` runtime `ModuleNotFoundError` recovery notice in `native_agent.py`; added `scripts/bench_e2e.py`. Tests: `test_v021_m3` 3/3 PASS.
- [x] **M4 — Knowledge Base Redesign, AI Autodiscover & Hybrid FTS5+Vector Memory**: added `biomni_ui/store/kb_autodiscover.py` (read-only bounded scan + bilingual classifier for literature/regulations/protocols/datasets/templates), `biomni_ui/store/hybrid_memory.py` (FTS5 + local TF-IDF cosine reranker + bi-temporal `superseded_by` resolution), `biomni_ui/routes/knowledge_v2.py`, and `<AutodiscoverPanel />` mounted in `/knowledge`. Tests: `test_v021_m4` 3/3 PASS.
- [x] **M5 — Proactive Agent Session Bridge, Watchers & Goal Mode**: added `biomni_ui/agent/session_bridge.py` (live workspace snapshot, prompt block, approval-enforced handoffs), `biomni_ui/automation/watchers.py` (pure-stdlib scientific folder watcher + suggestion cards), and `biomni_ui/routes/proactive_v2.py`. Tests: `test_v021_m5` 3/3 PASS.
- [x] **M6 — BFTS Hypothesis Tree & VLM Figure-Critic Loop**: added `biomni_ui/agent/hypothesis_tree.py` (Best-First Tree Search branching, scoring, refutation, pruning, Markdown summary), `biomni_ui/agent/figure_critic.py` (deterministic resolution/aspect/blank-canvas audit + optional VLM hook + 2-round repair prompt), and `biomni_ui/routes/science_v2.py`. Tests: `test_v021_m6` 2/2 PASS.
- [x] **M7 — 2026 Bio-Model Hub**: added `biomni_ui/models/bio_hub.py` (7 zero-bloat adapters: Boltz-2, AlphaFold 3/Kinome, AlphaGenome, Evo 2, ESM3, TxGemma, Cell2Sentence with honest status & live HTTP probe), REST routes `/api/bio-hub*`, and `<BioModelHub />` tab inside `/skills?cat=tools`. Tests: `test_v021_m7` 3/3 PASS.
- [x] **M8 — Marimo, Typst, MolViewSpec 3D, RO-Crate, MCP Apps (`ui://`), A2A Agent Card**: added `biomni_ui/export/` (`marimo_export.py`, `typst_report.py`, `molviewspec.py`, `rocrate.py`) + endpoints `/api/export/*` & `/.well-known/agent.json` + safe sandboxed `ui://` iframe policy. Tests: `test_v021_m8` 4/4 PASS. (Also removed duplicate `'Test connection'` key in `zh.ts`.)
- [x] **M9 — CI Workflow, Existing Test Audit & Optional `Biomni-Eval1` Dev Script**: added `.github/workflows/ci.yml` (Python tests + `zh.ts` uniqueness + cold-start check + `tsc`/`next build`), added zero-bloat optional offline `scripts/eval_biomni_eval1.py` (not bundled in app). Audited **101** Python unit tests (`test_v021_m0_m1`..`m8` + `test_app_store` + `test_methods` + `test_updater` + `test_optional_packages`) → **101/101 PASS (`100%`)** in `11.0s`.
- [x] **M10 — Security/CSP Hardening, Resilience Tests & Tauri 2.0 Readiness**: bumped `src-tauri/Cargo.toml` & `tauri.conf.json` to `0.2.1`, replaced `"csp": null` with strict production CSP (`default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, loopback-only API/WS); hardened `updater.is_protected()` to also guard `skills/custom`, `skills/user`, `skills/local`. Tests: `test_v021_m10` + `test_updater` 28/28 PASS.

## Deep Integration Pass (`a16cbca`, 2026-12-20)
- `biomni_ui/server.py`: **`8,106 → 859` lines (-89.4%)** across 10 modular routers.
- `import biomni_ui.server`: **`4,222.7 ms → 1,167.1 ms` (`3.6×` faster)**; `SERVER_OWN_OVERHEAD_MS = 546.2 ms`; `EAGER_HEAVY_IMPORTS = none`.
- Legacy `biomni/agent/a1.py`: default changed to **summaries only** (no longer injects 127 full know-how documents into `A1.system_prompt`).
- 1-click R installer: `biomni_ui/core/r_installer.py` + `web/src/components/settings/r-installer.tsx` mounted in `diagnostics-section.tsx:193` & `r-card.tsx:48`.
- `web/src/lib/messages/zh/*.ts`: split cleanly, **`4,976` unique keys, `0` duplicates**; covers all Round 1 QA keys (`FFmpeg`, Bio-Models, `ready`, `Online`, `auth_required`, `endpoint_required`, `paper_pdfs`, `Install R`).
- Automated verification on `a16cbca`:
  - Python `v0.2.1` + resilience + followup suite: **`77 / 77` PASS** (`39.8s`).
  - Python core regression suite (`app_store`, `methods`, `updater`, `environment`, `optional_packages`, `context_diet`, `file_tools`): **`145 / 145` PASS** (`10.4s`).
  - Web unit tests (`i18n-completeness`, `m8-export-sandbox`): **`10 / 10` PASS** (`228ms`).
  - Total verified automated tests: **`232 / 232` PASS (`100%`)**.
  - `tsc --noEmit`: **`0` errors**; `next build`: **`22 / 22` routes, `0` errors**.
  - Privacy / secret scan: **`0` hits**.
- Browser QA status:
  - **Round 1 (`d19d3489`)**: PASS on 0 console errors, 0 HTTP 4xx/5xx, live probes (`POST /api/store/probe` 5/5 bio MCPs online, `POST /api/bio-hub/alphafold3/probe` 508–528ms, `GET /api/kb/autodiscover` 200 OK). All 5 visual/i18n/copy defects fixed in `a16cbca`.
  - **Round 2 (Real Microsoft Edge / Playwright Chromium, EN & ZH, `1280×800`)**: **100% PASS** — `console_errors: []`, `page_errors: []`, `bad_http: []`, `failed_reqs: []` across all 6 routes (`/`, `/settings?section=general&tab=diagnostics`, `/mounts?tab=mcp`, `/skills?cat=tools` [Packages & Bio-Models], `/knowledge`, `/agent`). Also caught and fixed 3 real bugs during Round 2:
    1. `POST /api/update/check` now returns graceful HTTP `200` (`offline: true`) instead of noisy `502`.
    2. `web/src/lib/api/r-install.ts` & `web/src/lib/api/export-v2.ts` switched from dynamic `globalThis.process.env` to statically inlined `process.env.NEXT_PUBLIC_API` (fixing custom-port `ERR_CONNECTION_REFUSED`).
    3. Added missing Chinese translations for Hybrid Search bar / Memory Timeline / `Send to Workspace`.
- Live preview running: backend `http://127.0.0.1:18765` + frontend `http://127.0.0.1:13002`.
- `src-tauri/` Rust compile check: **pending CI** (`cargo` not installed on this Windows host; run via `.github/workflows/build-tauri-v2.yml`).
