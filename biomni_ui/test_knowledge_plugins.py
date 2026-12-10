import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import kb
from biomni_ui.skills import plugins


class SourceSwitches(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._patch = mock.patch.object(plugins, "SWITCHES", Path(self._tmp.name) / "plugin_switches.json")
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def test_every_knowledge_source_is_on_by_default_and_can_be_switched_off(self):
        self.assertEqual(set(plugins.knowledge_kinds()), {"paper", "file", "page"})  # folders have no plugin, so they stay on
        plugins.set_enabled("knowledge-notion", False)
        self.assertEqual(set(plugins.knowledge_kinds()), {"paper", "file"})
        self.assertFalse(plugins.knowledge_enabled("page"))
        plugins.set_enabled("knowledge-notion", True)
        self.assertTrue(plugins.knowledge_enabled("page"))

    def test_a_switched_off_source_is_not_searched_or_listed(self):
        plugins.set_enabled("knowledge-papers", False)
        self.assertEqual(kb.search("anything", kind="paper"), [])
        clause, args = kb._on_clause("")
        self.assertIn("kind IN", clause[0])
        self.assertNotIn("paper", args)
        self.assertEqual(kb._on_clause("paper"), (["0"], []))

    def test_the_switches_are_stored_in_a_file_the_app_can_read(self):
        plugins.set_enabled("knowledge-papers", False)
        data = json.loads(plugins.SWITCHES.read_text(encoding="utf-8"))
        self.assertEqual(data, {"knowledge-papers": False})

    def test_a_knowledge_plugin_needs_a_known_kb_kind(self):
        bad = {"schema": 1, "id": "x", "kind": "knowledge", "title": "X", "order": 1, "kb_kind": "video"}
        with self.assertRaises(ValueError):
            plugins.parse(bad, Path("x"))


if __name__ == "__main__":
    unittest.main()
