"""Unit tests for L2 controlled user-space self-authoring & hot-reload."""

from __future__ import annotations

from pathlib import Path

from biomni_ui.skills import self_author, skills
from biomni_ui.tools import mpb_sdk


def test_ast_blocks_dangerous_calls():
    bad_samples = [
        "import os\nos.system('echo hi')",
        "import subprocess\nsubprocess.run(['dir'])",
        "import ctypes\n",
        "eval('1+1')",
        "exec('x=1')",
        "import shutil\nshutil.rmtree('/tmp/x')",
    ]
    for sample in bad_samples:
        ok, reason = self_author.validate_tool_code(sample)
        assert not ok, f"expected AST rejection for: {sample!r}"
        assert reason


def test_author_valid_tool_sandbox_and_hot_reload(tmp_path: Path):
    tools_dir = tmp_path / "custom_tools"
    res = self_author.author_custom_tool(
        "gc_calc",
        "def gc_content(seq: str) -> float:\n    s = seq.upper()\n    return round((s.count('G') + s.count('C')) / max(1, len(s)), 4)\n",
        description="Compute GC fraction of a DNA sequence.",
        test_code="assert gc_calc.gc_content('GGCCAT') == 0.6667",
        tools_dir=tools_dir,
    )
    assert res["ok"], f"expected ok, got {res}"
    assert (tools_dir / "gc_calc.py").is_file()
    loaded = mpb_sdk.load_custom_tools(tools_dir=tools_dir)
    assert "gc_calc" in loaded
    assert mpb_sdk.custom.gc_calc.gc_content("GCGC") == 1.0
    assert self_author.delete_custom_tool("gc_calc", tools_dir=tools_dir)
    assert not (tools_dir / "gc_calc.py").exists()
    # Restore default workspace custom tools namespace
    mpb_sdk.load_custom_tools()


def test_author_tool_rejected_when_sandbox_test_fails(tmp_path: Path):
    tools_dir = tmp_path / "custom_tools"
    res = self_author.author_custom_tool(
        "broken_calc",
        "def add(a, b):\n    return a - b\n",
        test_code="assert broken_calc.add(2, 3) == 5",
        tools_dir=tools_dir,
    )
    assert not res["ok"]
    assert res["stage"] == "sandbox_test"
    assert not (tools_dir / "broken_calc.py").exists()


def test_author_user_skill_discoverable(tmp_path: Path, monkeypatch):
    user_skills = tmp_path / "user_skills"
    res = self_author.author_user_skill(
        "test-demo-skill",
        "Demo Bio Workflow",
        "Step 1: fetch data.\nStep 2: summarize.",
        description="A test user-space skill.",
        skills_dir=user_skills,
    )
    assert res["ok"]
    monkeypatch.setattr(skills, "USER_SPACE_DIR", user_skills)
    store = skills.SkillStore(tmp_path / "legacy_skills", tmp_path / "state.json")
    found = store.get("test-demo-skill")
    assert found is not None
    assert found["title"] == "Demo Bio Workflow"
