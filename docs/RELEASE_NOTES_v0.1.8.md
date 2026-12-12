# Micro-Planet Bioscience v0.1.8

**Micro-Planet Bioscience v0.1.8** delivers a major execution-layer and harness performance upgrade: a Code Mode parallel biomedical SDK (`mpb.parallel`), a standby Warm Python Kernel Pool, multi-provider Prompt Caching & persistent HTTP/2 connection pooling, bundled Rust accelerators (`ripgrep`, `orjson`, `uv` fast-path), and a live Performance Telemetry panel.

---

## Measured Performance Benchmarks (`v0.1.7` vs `v0.1.8`) / 实测性能对比

Measured on the same Windows workstation using `scripts/bench_harness.py` (deterministic Layer-1 benchmark suite):

| Benchmark / 测试项 | v0.1.7 (P50) | v0.1.8 (P50) | Speedup / 提速 | Engine / 引擎 |
|---|---:|---:|---:|---|
| **PyKernel First-Step Startup** (首次代码执行启动) | 135.7 ms | **1.4 ms** | **100.5×** (-99.0%) | Warm PyKernel Pool (`rebind`) |
| **1,000-File Workspace Regex Search** (千文件正则检索) | 846.6 ms | **56.3 ms** | **15.0×** (-93.3%) | Bundled Rust `ripgrep 16.0.0` (vs 386.8 ms Bash `grep`) |
| **6-Database Query Fan-Out** (6 库并发扇出查询) | 1,502.0 ms | **252.3 ms** | **6.0×** (-83.2%) | Code Mode `mpb.parallel(...)` |
| **Large JSON Roundtrip (15k events)** (大载荷 JSON 编解码) | 75.6 ms | **33.8 ms** | **2.2×** (-55.3%) | Rust `orjson` |
| **Prompt Caching & Persistent HTTP/2 Pool** | OFF (0%) | **ON (100%)** | **Enabled** | Anthropic breakpoints + pooled `httpx`/`requests` |

---

## What's New / 更新内容

### 1. Code Mode Parallel Biomedical SDK (`mpb`) / Code Mode 生物医药并行编排 SDK
- Every Python kernel now starts with `mpb` pre-injected (`biomni_ui/tools/mpb_sdk.py`), providing `mpb.parallel({...})` concurrent fan-out with per-call error isolation across **23 typed biomedical database and literature wrappers** (PubMed, OpenAlex, Open Targets, ClinicalTrials, ChEMBL, gnomAD, ClinVar, UniProt, PDB, AlphaFold, GTEx, HPA, Reactome, STRING, openFDA, PubChem, GEO, MyGene, cBioPortal, InterPro, Enrichr, DGIdb).
- Collapses multi-database evidence gathering from 6–12 sequential LLM turns into a single parallel Python step.

### 2. Warm Python Kernel Pool / 后台热备 Python 内核池
- A standby Python kernel with core scientific libraries (`numpy`, `pandas`, `scipy`, `matplotlib`, `biomni`, `mpb`) is pre-warmed in the background and claimed instantaneously via lock-free `chdir` + `rebind` IPC when a new task begins, while automatically replenishing the next standby slot.

### 3. Multi-Provider Prompt Caching & HTTP/2 Connection Pooling / 多厂商 Prompt 缓存与持久 HTTP/2 连接池
- **Anthropic Messages API:** Applies strict hierarchical `cache_control: {"type": "ephemeral"}` breakpoints across `tools → system → penultimate message` to dramatically reduce TTFT and input token cost on multi-turn research loops.
- **Persistent Pooled Transport:** All model transports (`messages_api`, `chat_api`, `responses_api`) reuse persistent HTTP/2-capable `httpx.Client` pools (`h2`), and biomedical database/literature clients (`dbtools.py`, `lit.py`) share pooled `requests.Session` adapters (`pool_maxsize=32`).

### 4. Bundled Rust Accelerators (`ripgrep`, `orjson`, `uv`) / 内置 Rust 原生加速组件
- **Out-of-the-Box Rust `ripgrep 16.0.0`:** Bundled directly inside both Windows (`.exe`) and macOS (`.dmg`) installers (`tools/rg`) to power `search_files` with strict privacy and binary-file exclusions — replacing slow Python walks and Git Bash subshells.
- **Rust `orjson` & `uv` Fast-Path:** Uses `orjson` for high-throughput JSON serialization/parsing (`fast_json.py`) and automatically accelerates scientific extension-pack installations with `uv pip install` when available (with automatic `pip` fallback).

### 5. Live Performance & Accelerator Telemetry / 实时性能引擎遥测面板
- Added `GET /api/perf` and a bilingual **Performance & accelerators** card under **Settings → General → Diagnostics**, displaying active accelerator engine badges, average TTFT, prompt cache hit rate, warm kernel hit rate, and accelerated operation counts.

---

## Installers / 安装包

- **Windows (x64):** `MicroPlanetBioscience-Setup-0.1.8.exe` (includes bundled Rust `ripgrep 16.0.0`, `orjson`, `h2`)
- **macOS (Apple Silicon `arm64`):** `MicroPlanetBioscience-0.1.8-macOS-arm64.dmg`
- **macOS (Intel `x64`):** `MicroPlanetBioscience-0.1.8-macOS-x64.dmg`
