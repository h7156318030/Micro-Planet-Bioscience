"""The server module is one module. Run as `python -m biomni_ui.server` it is __main__, and anything that imports biomni_ui.server must get
that same module, not a second copy with a manager and a task starter of its own (the agent's tasks then ran without the worker processes,
and the page's event stream could not find them)."""

import ast
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parent / "server.py"


class OneServerModule(unittest.TestCase):
    def test_the_module_registers_itself_under_its_own_name_when_it_is_run_as_main(self):
        tree = ast.parse(SERVER.read_text(encoding="utf-8"))
        guard = None
        for node in tree.body[:12]:  # before any import that could load the module again
            if isinstance(node, ast.If) and "__main__" in ast.dump(node.test):
                guard = node
                break
        self.assertIsNotNone(guard, "the __main__ alias must come before the module's other imports")
        self.assertIn("biomni_ui.server", ast.dump(guard))
        self.assertIn("sys.modules", ast.unparse(guard).replace("_sys", "sys"))

    def test_only_one_manager_is_created_in_the_module(self):
        source = SERVER.read_text(encoding="utf-8")
        self.assertEqual(source.count("\nmanager = Manager("), 1)


if __name__ == "__main__":
    unittest.main()
