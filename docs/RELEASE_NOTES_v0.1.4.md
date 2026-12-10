# Micro-Planet Bioscience v0.1.4

## What's New

- **34 Official Plugins Bundled (`plugins/`):** Shipped all 34 database, knowledge, and capability plugins (including `plugins/office/tools.py` and 32 scientific database & knowledge source descriptors) in both the source repository and the desktop installers.
- **Automatic Free-Port Selection:** If default local ports (`18765` / `13001`) are already used by another program, the desktop shell and launcher automatically select the next available localhost ports and inject the active API endpoint via `/runtime-config.js`—eliminating port-conflict startup failures.
- **Native macOS `.dmg` Installers (Apple Silicon & Intel):** Added automated macOS packaging (`.github/workflows/release-macos.yml` and `scripts/macos/`) that builds, ad-hoc signs, smoke-tests, and attaches native `macOS-arm64.dmg` and `macOS-x64.dmg` installers directly to this release.

## Installers

### Windows (10 / 11)
1. Download **`MicroPlanetBioscience-Setup-0.1.4.exe`** (163.5 MB) from Assets below.
2. Run the setup wizard (English / 中文, installs per-user, no administrator rights needed).
3. Open **Micro-Planet Bioscience** from the Start menu.
- **SHA256:** `5CBB24034A8BCD90554CB8FE55F304AA1E72FFB8D9385166E343D076572633F6`
- *(Unsigned installer: if Windows SmartScreen prompts, choose **More info → Run anyway**.)*

### macOS (Apple Silicon `arm64` & Intel `x64`)
1. Download **`MicroPlanetBioscience-0.1.4-macOS-arm64.dmg`** (M-series Macs) or **`MicroPlanetBioscience-0.1.4-macOS-x64.dmg`** (Intel Macs) once the automated GitHub Actions build attaches them below.
2. Open the `.dmg` and drag **Micro-Planet Bioscience** into **Applications**.
- *(Ad-hoc signed: on first launch, right-click the app → **Open**, or allow it in **System Settings → Privacy & Security**.)*

---

## 中文说明

- **补全 34 个官方插件目录（`plugins/`）**：完整纳入 32 个科研数据库/知识源插件清单及 `plugins/office/tools.py` 等能力插件，源码与桌面安装包均开箱即用。
- **动态端口自适应**：当默认端口 `18765` / `13001` 被本机其他软件占用时，桌面壳与启动器自动探测空闲端口并通过 `/runtime-config.js` 注入前端，彻底消除端口冲突报错。
- **新增苹果 macOS 原生 `.dmg` 自动构建**：配置 GitHub Actions 云端自动构建 Apple Silicon（M 系列芯片）与 Intel 双架构 `.dmg` 安装包（含 ad-hoc 签名与云端启动冒烟测试），发布标签后自动挂载到本页 Assets。
