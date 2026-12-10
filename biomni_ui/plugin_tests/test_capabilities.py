"""Capability plugins (biomni_ui/skills/plugins.py): the manifest rules, the user's settings, the switch, and the tools a plugin loads.

The settings and switch files are temporary, so the user's data is not touched. The plugin folders are the real ones in plugins/."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.skills import plugins

REAL_ROOT = plugins.ROOT


class CapabilityFiles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        for name, path in (("PLUGIN_SETTINGS", tmp / "plugin_settings.json"), ("SWITCHES", tmp / "plugin_switches.json")):
            patcher = mock.patch.object(plugins, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        plugins._loaded = None
        self.addCleanup(setattr, plugins, "_loaded", None)


class Manifests(CapabilityFiles):
    def manifest(self, folder: Path, **changes):
        raw = {"schema": 1, "id": folder.name, "kind": "capability", "title": "Test", "order": 1, "version": "1.0.0", "code": "tools.py",
               "settings": []}
        raw.update(changes)
        return raw

    def folder(self, name="cap"):
        f = Path(self._tmp.name) / name
        f.mkdir(exist_ok=True)
        (f / "tools.py").write_text("SCHEMAS = []\n", encoding="utf-8")
        return f

    def test_a_capability_needs_its_code_a_version_and_a_plain_code_file_name(self):
        f = self.folder()
        with self.assertRaises(ValueError):
            plugins.parse(self.manifest(f, code="missing.py"), f)
        with self.assertRaises(ValueError):
            plugins.parse(self.manifest(f, code="../tools.py"), f)
        with self.assertRaises(ValueError):
            plugins.parse(self.manifest(f, version=""), f)
        p = plugins.parse(self.manifest(f), f)
        self.assertEqual((p.kind, p.version, p.code), ("capability", "1.0.0", "tools.py"))

    def test_settings_are_checked_when_the_manifest_is_read(self):
        f = self.folder()
        ok = plugins.parse(self.manifest(f, settings=[{"key": "fps", "type": "int", "default": 25, "min": 5, "max": 30}]), f)
        self.assertEqual(ok.settings[0]["default"], 25)
        bad = [
            [{"key": "fps", "type": "int", "default": 99, "min": 5, "max": 30}],
            [{"key": "voice", "type": "choice", "default": "x", "options": ["a", "b"]}],
            [{"key": "Bad Key", "type": "bool", "default": True}],
            [{"key": "a", "type": "bool", "default": True}, {"key": "a", "type": "bool", "default": False}],
            [{"key": "a", "type": "unknown", "default": 1}],
        ]
        for settings in bad:
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                plugins.parse(self.manifest(f, settings=settings), f)


class SettingsOfTheUser(CapabilityFiles):
    def test_the_defaults_apply_until_the_user_saves_a_value(self):
        self.assertEqual(plugins.plugin_settings("video")["theme"], "lab")
        plugins.save_plugin_settings("video", {"theme": "dark", "fps": 30})
        values = plugins.plugin_settings("video")
        self.assertEqual((values["theme"], values["fps"]), ("dark", 30))
        self.assertEqual(values["voice"], "auto")  # the others keep their defaults

    def test_only_settings_the_manifest_defines_are_accepted_and_each_is_checked(self):
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"not_a_setting": 1})
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"fps": 500})
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"theme": "neon"})
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"subtitles": "yes"})
        self.assertEqual(plugins.plugin_settings("video")["fps"], 25)  # nothing bad was saved

    def test_a_saved_value_that_no_longer_fits_falls_back_to_the_default(self):
        Path(plugins.PLUGIN_SETTINGS).write_text(json.dumps({"video": {"theme": "removed-theme"}}), encoding="utf-8")
        self.assertEqual(plugins.plugin_settings("video")["theme"], "lab")

    def test_a_switched_off_capability_answers_with_a_sentence_and_does_not_run(self):
        plugins.set_enabled("office", False)
        mod = plugins.capability_module("office")
        answer = mod.make_docx("t", [{"heading": "h"}])
        self.assertIn("switched off", answer)
        plugins.set_enabled("office", True)
        self.assertNotIn("switched off", mod.read_office(str(Path(self._tmp.name) / "nothing.txt")))

    def test_the_user_settings_fill_in_the_arguments_the_agent_did_not_give(self):
        plugins.save_plugin_settings("office", {"dpi": 200})
        mod = plugins.capability_module("office")
        seen = {}

        def probe(path, dpi=110):
            seen["dpi"] = dpi
            return "ok"

        wrapped = plugins._capability_call("office", probe)
        wrapped("file.pdf")
        self.assertEqual(seen["dpi"], 200)
        wrapped("file.pdf", dpi=72)  # an argument the agent gave wins over the setting
        self.assertEqual(seen["dpi"], 72)
        self.assertIsNotNone(mod)


class TheLoadedPlugins(CapabilityFiles):
    def test_the_shipped_capabilities_load_with_their_tools(self):
        names = {s["name"] for s in plugins.capability_schemas()}
        self.assertIn("make_video", names)
        self.assertIn("make_docx", names)
        self.assertIn("pdf_tables", names)
        for s in plugins.capability_schemas():
            self.assertTrue(s["module"].startswith("biomni_plugin_"), s)

    def test_status_lists_each_capability_with_its_settings_and_its_tools(self):
        status = plugins.status()
        items = {p["id"]: p for p in status["plugins"]}
        video = items["video"]
        self.assertEqual(video["kind"], "capability")
        self.assertEqual(video["version"], "2.0.0")
        self.assertIn("make_video", video["tools"])
        self.assertTrue(any(s["key"] == "theme" and s["value"] == "lab" for s in video["settings"]))
        self.assertTrue(video["skill"])

    def test_a_broken_capability_is_reported_and_the_others_still_load(self):
        root = Path(self._tmp.name) / "plugins"
        good = root / "good"
        bad = root / "bad"
        for folder in (good, bad):
            folder.mkdir(parents=True)
        (good / "plugin.json").write_text(json.dumps({"schema": 1, "id": "good", "kind": "capability", "title": "Good", "order": 1,
                                                      "version": "1.0.0", "code": "tools.py"}), encoding="utf-8")
        (good / "tools.py").write_text("SCHEMAS = []\n", encoding="utf-8")
        (bad / "plugin.json").write_text(json.dumps({"schema": 1, "id": "bad", "kind": "capability", "title": "Bad", "order": 2,
                                                     "version": "1.0.0", "code": "tools.py"}), encoding="utf-8")
        (bad / "tools.py").write_text("def broken(:\n", encoding="utf-8")
        with mock.patch.object(plugins, "ROOT", root):
            plugins._loaded = None
            self.assertIsNone(plugins.capability_module("bad"))
            self.assertIn("SyntaxError", plugins.capability_error("bad"))
            self.assertIsNotNone(plugins.capability_module("good"))
        plugins._loaded = None
        self.assertNotIn("biomni_plugin_bad", sys.modules)


class RealRootIsUnchanged(unittest.TestCase):
    def test_the_plugins_folder_is_the_one_in_the_project(self):
        self.assertEqual(REAL_ROOT.name, "plugins")
        self.assertTrue((REAL_ROOT / "video" / "plugin.json").exists())


if __name__ == "__main__":
    unittest.main()
