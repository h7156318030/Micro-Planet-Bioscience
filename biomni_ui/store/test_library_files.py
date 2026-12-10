"""What the file pane of a library needs: a star and a note on a file, the file itself (guarded), a text preview, search in Chinese and by category."""

import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import libraries, notes


class LibraryFiles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = notes.STORE
        notes.STORE = self.root / "db" / "app.db"
        self.regs = self.root / "regs"
        (self.regs / "ICH").mkdir(parents=True)
        (self.regs / "ICH" / "q5a.md").write_text("# ICH Q5A\n\n病毒安全性评价：细胞系来源的生物制品应进行病毒检测。\nViral safety evaluation.", encoding="utf-8")
        (self.regs / "README.txt").write_text("Regulations folder", encoding="utf-8")
        (self.regs / "scan.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.tpl = self.root / "tpl"
        self.tpl.mkdir()
        (self.tpl / "protocol.txt").write_text("Viral vector protocol template", encoding="utf-8")
        self.lib = libraries.add(str(self.regs), "Regulations", "regulations")
        self.other = libraries.add(str(self.tpl), "Templates", "templates")

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_a_star_and_a_note_are_kept_with_the_file_and_survive_a_reindex(self):
        out = libraries.set_meta(self.lib["id"], "ICH/q5a.md", starred=True, note="Key guideline for the viral safety section")
        self.assertEqual(out, {"rel": "ICH/q5a.md", "starred": True, "note": "Key guideline for the viral safety section"})
        libraries.reindex(self.lib["id"])
        row = next(f for f in libraries.files(self.lib["id"]) if f["rel"] == "ICH/q5a.md")
        self.assertEqual((row["starred"], row["note"], row["has_text"]), (True, "Key guideline for the viral safety section", True))
        libraries.set_meta(self.lib["id"], "ICH/q5a.md", starred=False)
        self.assertEqual(libraries.set_meta(self.lib["id"], "ICH/q5a.md")["note"], "Key guideline for the viral safety section")
        with self.assertRaises(ValueError):
            libraries.set_meta(self.lib["id"], "nope.txt", starred=True)
        self.assertFalse(next(f for f in libraries.files(self.lib["id"]) if f["rel"] == "scan.png")["has_text"])

    def test_the_file_is_only_found_inside_its_folder(self):
        self.assertEqual(libraries.file_path(self.lib["id"], "ICH/q5a.md").name, "q5a.md")
        self.assertIsNone(libraries.file_path(self.lib["id"], "../tpl/protocol.txt"))
        self.assertIsNone(libraries.file_path(self.lib["id"], "ICH"))
        self.assertIsNone(libraries.file_path("missing", "README.txt"))

    def test_the_preview_gives_the_text_or_says_it_is_not_readable(self):
        got = libraries.excerpt(self.lib["id"], "ICH/q5a.md")
        self.assertTrue(got["readable"])
        self.assertIn("病毒安全性评价", got["text"])
        self.assertFalse(libraries.excerpt(self.lib["id"], "scan.png")["readable"])
        short = libraries.excerpt(self.lib["id"], "ICH/q5a.md", chars=10)
        self.assertEqual((len(short["text"]), short["truncated"]), (10, True))
        with self.assertRaises(ValueError):
            libraries.excerpt(self.lib["id"], "../x")

    def test_search_reads_chinese_and_can_be_limited_to_a_category_or_a_folder(self):
        hits = libraries.search("病毒安全性")
        self.assertEqual([h["path"] for h in hits], ["ICH/q5a.md"])
        self.assertIn("病毒安全性评价", hits[0]["snippet"])
        self.assertEqual({h["library"] for h in libraries.search("viral")}, {"Regulations", "Templates"})
        self.assertEqual({h["library"] for h in libraries.search("viral", category="templates")}, {"Templates"})
        self.assertEqual({h["library"] for h in libraries.search("viral", library_id=self.lib["id"])}, {"Regulations"})
        self.assertTrue(libraries.search("q5a")[0]["in_name"])


if __name__ == "__main__":
    unittest.main()
