# Micro-Planet Bioscience v0.1.3

## What's New

### Workspace & Modular Architecture
- **Modular backend:** Refactored `biomni_ui/` into 14 focused subpackages (`agent/`, `automation/`, `connect/`, `core/`, `film/`, `models/`, `papers/`, `results/`, `routes/`, `skills/`, `store/`, `tools/`, `voice/`, `plugin_tests/`).
- **Expanded workspace UI:** Upgraded the frontend to Next.js `16.4.6` with 16 dedicated workspace views (`agent`, `apps`, `files`, `knowledge`, `library`, `local-apps`, `mounts`, `notebook`, `papers`, `pipelines`, `project`, `projects`, `schedules`, `settings`, `setup`, `skills`).
- **Sidebar & layout:** Added an expandable and full-screen sidebar (`Esc` to exit), grouped Settings, and a clearer reading order across plans, answers, and sources in both English and 中文.

### Research Audit Export & Offline Replay
- **Audit ZIP export:** Export any conversation's prompts, tool calls, outputs, and citations into a single verifiable archive.
- **Offline `replay.html` & `replay.py`:** Step through a complete research trace offline in any browser without re-running code, or re-execute recorded Python steps sequentially in a clean directory.

### Literature Library & Web Archiving
- **Reference management:** Import and export RIS, BibTeX, EndNote, and CSL-JSON; full-text indexing; citation formatting; and Zotero sync (experimental).
- **PDF annotations & naming:** Full-screen PDF reading, in-app highlights, underlines, strikethroughs, and comments written directly into PDFs, plus previewable structured PDF naming (`FirstAuthor_Year_Journal_Title_PMID.pdf`) with an index CSV.
- **Save web pages & regulatory documents:** Archive cited web pages and regulatory documents directly from answers or the library homepage with searchable Markdown copies and source manifests (local/private network URLs blocked).

### Files, In-App Office Review & Resource Center
- **Direct spreadsheet viewer:** View `.xlsx`, `.xlsm`, `.csv`, and `.tsv` files directly as multi-sheet tables with formatting, merged cells, frozen headers, pagination, and full-sheet search.
- **In-app Microsoft Word review:** Read document bodies and tables, add standard Word comments and tracked changes (suggest edit / suggest delete), and accept or reject changes individually or in bulk. An original backup copy is saved automatically before the first edit.
- **Resource Center & environment checks:** MCP App Store, local folder mounts, live system capability check (`app_inventory`), and guided WSL/Nextflow pipeline readiness checks.

### Scheduled Research Tasks
- **Recurring schedules:** Create scheduled literature watches or analysis tasks with isolated project storage, full run history, and manual *Run now* execution. Strictly opt-in and never runs unless enabled.

### Multi-Model Roles & Subagent Pool
- **Per-role model settings:** Configure separate models and reasoning effort levels for **Main**, **Planner**, **Subagent**, **Reviewer**, and **Vision** roles.
- **Parallel subagents & mid-run steering:** Run subtasks in parallel, steer active tasks mid-flight without resetting context, and load specialized tool groups on demand.

## Changes

- Added full English / 中文 bilingual switching across all 116 built-in skills, skill categories, Resource Center resource counts, and the first-run Kilo consent banner.
- Preserved free Kilo Gateway models with a one-time consent prompt before first use and clean startup even when no model is configured yet.
- Fixed static route handling for all subpages in the Windows desktop launcher and added clear error messaging when default local ports (`18765` / `13001`) are already in use.
- Updated repository metadata and update checker (`core/updater.py`) to `h7156318030/Micro-Planet-Bioscience`.

## Known Limitations

- Zotero pull/sync is experimental.
- Word/PowerPoint print-page preview requires LibreOffice (optional; direct Excel/CSV viewing and Word text/table review work without LibreOffice).
- The Windows installer is not code-signed yet; if Windows SmartScreen prompts, choose **More info → Run anyway**.

## Windows Installer

1. Download **`MicroPlanetBioscience-Setup-0.1.3.exe`** (163.4 MB, Windows 10 or 11) from the Assets section below.
2. Run the setup wizard (English / 中文, installs per-user with no administrator rights required).
3. Open **Micro-Planet Bioscience** from the Start menu and choose whether to enable free Kilo models or add your preferred provider in **Settings → Models**.

- **SHA256:** `C24F1FA98BBEC69808C40C32379AF9C81FF882E0ACCDEA3C265014B7CEE53DFF`
- **Program folder:** `%LOCALAPPDATA%\Programs\Micro-Planet-Bioscience`
- **Data folder (kept across upgrades and uninstalls):** `%LOCALAPPDATA%\Micro-Planet-Bioscience\data`

---

## 中文说明

- **工作台与模块化架构**：后端重构为 14 个子包，前端升级至 Next.js 16.4.6（16 个工作台模块），新增侧边栏放大/全屏与分组设置。
- **审计导出与离线回放**：支持一键导出对话审计 ZIP，内含无需联网即可查看的 `replay.html` 时间线和可复现的 `replay.py`。
- **文献库与网页/法规入库**：支持 RIS/BibTeX/EndNote/CSL-JSON 导入导出、全文索引、PDF 高亮批注与规范命名，以及网页/法规一键入库。
- **文件与办公文档审阅、资源中心**：支持 Excel/CSV 直接表格查看与搜索、Word 应用内标准批注与修订追踪（首次修改前自动保留原件）、MCP 应用商店、本地挂载与 `app_inventory` 实时盘点。
- **定时科研任务**：支持默认关闭的周期性科研任务、独立项目隔离、运行历史与「立即运行」。
- **多模型角色与子代理池**：支持为主模型、规划、子代理、审阅、视觉分别配置模型与推理强度，支持并发子代理与运行中实时补充说明；完整保留 Kilo 免费模型一次性隐私同意与无模型启动，并修复桌面壳子路由与端口占用提示。
