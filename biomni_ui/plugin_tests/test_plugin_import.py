"""The import path the agent is told for a capability's tools (`from biomni_plugin_office import make_xlsx`) works where it writes code: the Python session and the shell."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import native_agent as na
from biomni_ui.agent import relevant
from biomni_ui.skills import plugins
from biomni_ui.tools import biomni_tools
from biomni_ui.tools import pykernel as pk

SHEETS = "[{'name': 's', 'header': ['a'], 'rows': [[1]]}]"


class Importable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.cwd = Path(self.tmp.name)

    def test_every_capability_has_its_importable_module(self):
        for p in plugins._of_kind("capability"):
            self.assertTrue((plugins.IMPORT_DIR / f"biomni_plugin_{p.id}.py").is_file(), f"add biomni_ui/skills/importable/biomni_plugin_{p.id}.py")

    def test_the_python_session_imports_it_and_writes_into_the_task_folder(self):
        self.addCleanup(pk.POOL.close_all)
        out = pk.run("t-plugin", f"from biomni_plugin_office import make_xlsx, pdf_merge\nimport biomni_plugin_video\nmake_xlsx({SHEETS}, 'from_session')", self.cwd)
        self.assertNotIn("Error", out)
        self.assertTrue((self.cwd / "from_session.xlsx").is_file(), out)

    def test_a_shell_python_imports_it_too(self):
        code = f"from biomni_plugin_office import make_xlsx; print(make_xlsx({SHEETS}, 'from_shell'))"
        done = subprocess.run([sys.executable, "-c", code], cwd=str(self.cwd), env=na.shell_environment(), capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.cwd / "from_shell.xlsx").is_file(), done.stdout)

    def test_every_import_path_the_agent_is_told_resolves(self):
        told = {t["import"] for t in biomni_tools.catalog() if t["import"].startswith("biomni_plugin_")}
        self.assertTrue(told)
        code = "".join(f"import {name}\n" for name in sorted(told))
        done = subprocess.run([sys.executable, "-c", code], cwd=str(self.cwd), env=na.shell_environment(), capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        block = relevant.block("make an Excel workbook xlsx", biomni_tools.catalog(), [])
        self.assertIn("from biomni_plugin_office import make_xlsx", block)


if __name__ == "__main__":
    unittest.main()
