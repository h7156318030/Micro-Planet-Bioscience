# Micro-Planet Bioscience v0.1.6

**Micro-Planet Bioscience v0.1.6** upgrades the research workspace with structured project memory, closed-loop skill refinement, and adversarial hypothesis testing.

---

## What's New / 更新内容

### 1. Project-Level Research World Model / 项目级「科研世界模型（研究图谱）」
- **Structured Project State:** Every project now maintains a persistent Research World Model (`ui_data/world_models/<project_id>.json` + readable `.md` export) tracking:
  - Core **Research Objective**
  - **Hypotheses** (`Untested` / `Supported` / `Weakened` / `Refuted`) with supporting evidence, counter-evidence, and next falsification test
  - **Findings** with strict citation grounding (claims without a PMID, DOI, NCT, or file source are automatically marked **Unverified**)
  - **Key Assets** and **Open Questions**
- **Automatic Context Injection:** New sessions in a project automatically receive a concise Research World Model brief (zero overhead when empty).
- **One-Click Capture & Version Rollback:** Click **+ Add to Research Model** under any task answer, or open a project's **Research Model** tab to extract updates from recent tasks and roll back across up to 20 saved snapshots.

### 2. Closed-Loop Self-Improving Skills / 闭环自进化技能沉淀
- **Zero Idle Token Cost:** A deterministic post-task check runs with zero extra model calls and surfaces a subtle suggestion banner only when a finished task recovered from execution errors, incorporated mid-run user steering, or completed a multi-step workflow.
- **Diff Preview & Human-in-the-Loop Approval:** Automatically proposes creating a new skill or updating an existing user skill with an inline unified diff preview—never modifying built-in or user skills without explicit confirmation.

### 3. Adversarial Hypothesis Red-Team Debate Mode (`/debate`) / 对抗式假设推演与红队评审
- Type `/debate` (or `/假设对抗`) followed by an open-ended research question to run a structured 4-stage protocol:
  1. Generate 3–5 distinct competing mechanistic hypotheses
  2. Perform skeptical peer-reviewer red-team counter-evidence searches across biomedical literature & databases
  3. Produce a ranked hypothesis scorecard with supporting vs. counter evidence
  4. Design a minimal decisive falsification experiment for top hypotheses—ready for one-click import into the project's Research World Model.

---

## Installers / 安装包

- **Windows (x64):** `MicroPlanetBioscience-Setup-0.1.6.exe`
- **macOS (Apple Silicon `arm64`):** `MicroPlanetBioscience-0.1.6-arm64.dmg`
- **macOS (Intel `x64`):** `MicroPlanetBioscience-0.1.6-x64.dmg`
