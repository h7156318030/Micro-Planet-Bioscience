"""The components list, and carrying one to another computer: export as a zip with a manifest, import with the path checked."""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from biomni_ui.store import components


class Carry(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self.src = self.root / "from" / "pack"
        (self.src / "sub").mkdir(parents=True)
        (self.src / "model.bin").write_bytes(b"m" * 1000)
        (self.src / "sub" / "tokens.txt").write_text("a b c", encoding="utf-8")
        (self.src / "half.part").write_bytes(b"unfinished")
        self.dest = self.root / "to" / "pack"
        self.entries = {"pack": {"id": "pack", "title": "Pack", "kind": "voice", "purpose": "p", "dir": self.src, "installed": True, "size_mb": 1, "install": "/x", "remove": "", "needs": "node", "movable": True},
                        "private": {"id": "private", "title": "Private", "kind": "private", "purpose": "", "dir": self.root, "installed": True, "size_mb": 0, "install": "", "remove": "", "needs": "", "movable": False}}
        self._p = mock.patch.object(components, "_entries", side_effect=lambda: list(self.entries.values()))
        self._p.start()

    def tearDown(self):
        self._p.stop()
        self._tmp.cleanup()

    def test_a_component_is_exported_with_a_manifest_and_without_unfinished_downloads(self):
        out = components.export_component("pack", str(self.root / "out"))
        with zipfile.ZipFile(out) as z:
            names = sorted(z.namelist())
        self.assertEqual(names, ["component.json", "model.bin", "sub/tokens.txt"])

    def test_it_is_imported_on_the_other_computer_into_the_components_own_folder(self):
        out = components.export_component("pack", str(self.root / "out"))
        self.entries["pack"]["dir"] = self.dest
        res = components.import_component("pack", str(out))
        self.assertEqual(res["imported"], 2)
        self.assertEqual((self.dest / "model.bin").read_bytes(), b"m" * 1000)
        self.assertEqual((self.dest / "sub" / "tokens.txt").read_text(encoding="utf-8"), "a b c")

    def test_a_zip_of_another_component_or_with_a_path_outside_is_refused(self):
        out = components.export_component("pack", str(self.root / "out"))
        self.entries["other"] = {**self.entries["pack"], "id": "other", "dir": self.root / "other"}
        with self.assertRaisesRegex(ValueError, "not “other”"):
            components.import_component("other", str(out))
        evil = self.root / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("component.json", '{"id": "pack"}')
            z.writestr("../escaped.txt", "x")
        self.entries["pack"]["dir"] = self.dest
        with self.assertRaisesRegex(ValueError, "outside"):
            components.import_component("pack", str(evil))
        self.assertFalse((self.root / "to" / "escaped.txt").exists())
        with self.assertRaisesRegex(ValueError, "not a zip"):
            (self.root / "x.zip").write_text("no")
            components.import_component("pack", str(self.root / "x.zip"))

    def test_what_holds_a_login_or_is_not_installed_is_not_exported(self):
        with self.assertRaisesRegex(ValueError, "nothing to carry"):
            components.export_component("private", str(self.root / "out"))
        with self.assertRaisesRegex(ValueError, "full path"):
            components.export_component("pack", "relative/folder")
        self.entries["pack"]["dir"] = self.root / "empty"
        with self.assertRaisesRegex(ValueError, "not installed"):
            components.export_component("pack", str(self.root / "out"))
        with self.assertRaises(KeyError):
            components.export_component("nope", str(self.root))


class Listing(unittest.TestCase):
    def test_the_real_list_names_each_component_with_where_it_is_and_what_can_be_done(self):
        rows = components.listing()
        ids = [r["id"] for r in rows]
        self.assertTrue({"speech-recognition", "film", "data-lake", "r-library", "browser-profile"} <= set(ids))
        browser = next(r for r in rows if r["id"] == "browser-profile")
        self.assertFalse(browser["can_move"])  # the agent's sign-ins are never carried
        speech = next(r for r in rows if r["id"] == "speech-recognition")
        self.assertTrue(speech["can_install"] and speech["install_url"] == "/api/voice/packs/install")
        film = next(r for r in rows if r["id"] == "film")
        self.assertEqual((film["remove_url"], film["remove_method"]), ("/api/film-component", "DELETE"))


if __name__ == "__main__":
    unittest.main()
