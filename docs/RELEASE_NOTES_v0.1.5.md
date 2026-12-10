# Micro-Planet Bioscience v0.1.5

## What's New

- **In-App One-Click Scientific Extension Packs:** Install heavy scientific libraries on demand directly inside **Settings / Resource Center → Tools and packages**, keeping the base installer compact while unlocking full plotting, statistics, single-cell, cheminformatics, PDF annotation, and slide-generation workflows:
  - **Analysis & Plotting Pack (~120 MB):** `matplotlib`, `scipy`, `scikit-learn`, `statsmodels`, `lifelines`
  - **Genomics, Single-Cell & Cheminformatics Pack (~180 MB):** `scanpy`, `pydeseq2`, `gseapy`, `rdkit`, `primer3-py`
  - **Extended Office, PDF Annotation & ToolUniverse Pack (~150 MB):** `python-pptx`, `XlsxWriter`, `pymupdf`, `tooluniverse`
- **Upgrade-Safe Local Package Storage:** Packs install into your local data directory (`ui_data/packages/`) and are automatically added to `sys.path` / `PYTHONPATH` at startup—so installed packages persist across future upgrades and reinstalls.
- **Fast Mirror Selector:** Choose between **Official PyPI**, **Tsinghua Mirror**, and **Aliyun Mirror** (defaulting to Tsinghua when the interface is set to 中文) for fast, timeout-free downloads.

## Installers

### Windows (10 / 11)
1. Download **`MicroPlanetBioscience-Setup-0.1.5.exe`** (163.5 MB) from Assets below.
2. Run the setup wizard (English / 中文, installs per-user, no administrator rights needed).
3. Open **Micro-Planet Bioscience** from the Start menu; your existing settings, conversations, and installed extension packs are preserved.
- **SHA256:** `0F57A148ADD644CB615FBD43FCDA0F57B73D424235B37F469799DF5AE081F437`
- *(Unsigned installer: if Windows SmartScreen prompts, choose **More info → Run anyway**.)*

### macOS (Apple Silicon `arm64` & Intel `x64`)
- Native `MicroPlanetBioscience-0.1.5-macOS-arm64.dmg` and `MicroPlanetBioscience-0.1.5-macOS-x64.dmg` installers are built and attached automatically via GitHub Actions.

---

## 中文说明

- **应用内一键安装三大科学扩展包**：无需手动配置命令行环境，在「资源中心 / 设置 → 工具与扩展包」即可按需一键安装，同时保持基础安装包轻巧：
  - **数据分析与科研绘图包（约 120 MB）**：`matplotlib`、`scipy`、`scikit-learn`、`statsmodels`、`lifelines`
  - **单细胞、基因组与化学信息包（约 180 MB）**：`scanpy`、`pydeseq2`、`gseapy`、`rdkit`、`primer3-py`
  - **办公增强、PDF 批注与 ToolUniverse 扩展包（约 150 MB）**：`python-pptx`、`XlsxWriter`、`pymupdf`、`tooluniverse`
- **跨版本升级持久保留**：扩展包安装在用户本机数据目录（`ui_data/packages/`），应用启动自动加载，后续升级覆盖安装不会丢失已装依赖。
- **内置国内高速镜像源切换**：支持官方 PyPI、清华大学镜像源与阿里云镜像源一键切换（中文界面默认选用清华源），彻底解决国内下载慢或超时问题。
