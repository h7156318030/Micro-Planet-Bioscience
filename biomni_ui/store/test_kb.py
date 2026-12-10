import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import kb, libraries, notes
from biomni_ui.papers import papers
from biomni_ui.agent import refs

PDF = b"%PDF-1.4\n" + b"x" * 100


class FakeResolver:
    def resolve(self, items):
        out = {}
        for it in items:
            out[refs.key_of(it["kind"], it["id"])] = {"title": f"Study {it['id']}", "authors": "Smith JA, Lee K", "journal": "Nat",
                                                     "year": "2025", "doi": f"10.1000/{it['id']}", "kind": "paper",
                                                     "author_list": ["Smith JA", "Lee K"]}
        return out


class KnowledgeBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = notes.STORE
        self._dirs = (papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE)
        notes.STORE = self.root / "db" / "app.db"
        papers.PDF_DIR = self.root / "pdf"
        papers.TEXT_DIR = self.root / "text"
        papers.CONFIG_FILE = self.root / "cfg.json"
        papers.set_context("", "")
        self.folder = self.root / "protocols"
        self.folder.mkdir()
        (self.folder / "buffer.md").write_text("Buffer exchange protocol for tLNP formulations at pH 7.4.", encoding="utf-8")
        (self.folder / "skip.bin").write_bytes(b"\x00\x01")

    def tearDown(self):
        notes.STORE = self._saved
        papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE = self._dirs
        self._tmp.cleanup()

    def paper(self, ident, text=None, conversation_id=""):
        pid = papers.add(FakeResolver(), ident, conversation_id=conversation_id)["paper"]["id"]
        if text:
            papers.save_text(pid, text, "pmc_text")
        return pid

    def test_a_saved_paper_is_found_by_its_title_and_by_words_in_its_full_text(self):
        pid = self.paper("1111", text="Herpetic keratitis patients received a single corneal dose of the editor. " * 3)
        titles = [r["id"] for r in kb.search("Study 1111")]
        self.assertIn(f"paper:{pid}", titles)
        hits = kb.search("herpetic keratitis")
        self.assertEqual(hits[0]["id"], f"paper:{pid}")
        self.assertIn("keratitis", hits[0]["snippet"].lower())

    def test_a_note_added_later_is_searchable(self):
        pid = self.paper("2222")
        self.assertEqual(kb.search("mechanistic"), [])
        papers.update(pid, note="a mechanistic link to the off-target data")
        self.assertEqual([r["id"] for r in kb.search("mechanistic")], [f"paper:{pid}"])

    def test_a_folder_file_is_found_and_read_through_the_same_index(self):
        lib = libraries.add(str(self.folder), "Protocols")
        hits = kb.search("tLNP formulations")
        self.assertEqual([h["id"] for h in hits], [f"file:{lib['id']}:buffer.md"])
        self.assertEqual(hits[0]["kind"], "file")
        self.assertIn("Buffer exchange", kb.text(hits[0]["id"]))
        self.assertIn("not read as text", kb.text(f"file:{lib['id']}:skip.bin"))  # listed by name, not read

    def test_a_changed_folder_is_indexed_again_and_a_removed_library_leaves_the_index(self):
        lib = libraries.add(str(self.folder), "Protocols")
        (self.folder / "buffer.md").write_text("Revised protocol with a new dialysis step.", encoding="utf-8")
        import os
        import time

        os.utime(self.folder / "buffer.md", (time.time() + 9, time.time() + 9))
        libraries.reindex(lib["id"])
        self.assertTrue(kb.search("dialysis"))
        self.assertEqual(kb.search("pH 7.4"), [])
        libraries.remove(lib["id"])
        self.assertEqual(kb.items(kind="file")["items"], [])

    def test_words_shorter_than_three_characters_are_found_too(self):
        self.paper("3333")
        papers.update(next(p["id"] for p in papers.list_papers() if p["key"] == "pmid:3333"), tags="肝,CAR")
        self.assertEqual(len(kb.search("肝")), 1)
        self.assertEqual(kb.search("zz"), [])

    def test_the_scope_is_shared_by_papers_and_files(self):
        pid = self.paper("4444", conversation_id="c1")
        lib = libraries.add(str(self.folder), "Protocols")
        file_id = f"file:{lib['id']}:buffer.md"
        self.assertTrue(kb.link(file_id, "conversation", "c1"))
        in_scope = {i["id"] for i in kb.items(level="conversation", ref_id="c1")["items"]}
        self.assertEqual(in_scope, {f"paper:{pid}", file_id})
        self.assertEqual({r["id"] for r in kb.search("tLNP", level="conversation", ref_id="c1")}, {file_id})
        self.assertEqual(kb.search("Study 4444", level="conversation", ref_id="c2"), [])
        self.assertTrue(kb.unlink(file_id, "conversation", "c1"))
        self.assertNotIn(file_id, {i["id"] for i in kb.items(level="conversation", ref_id="c1")["items"]})

    def test_a_rebuild_gives_the_same_items(self):
        self.paper("5555", text="Some text about a target gene.")
        libraries.add(str(self.folder), "Protocols")
        before = kb.items()["counts"]
        db = notes._connect()
        db.execute("DELETE FROM kb_items")
        db.execute("DELETE FROM kb_fts")
        db.commit()
        db.close()
        self.assertEqual(kb.rebuild(), {"papers": 1, "files": 2, "pages": 0, "sites": 0})  # both files of the folder are listed
        self.assertEqual(kb.items()["counts"], before)
        self.assertTrue(kb.search("target gene"))

    def test_the_answer_tool_reads_readable_items_in_scope_only(self):
        self.paper("6666", text="Readable paper text. " * 20, conversation_id="c1")
        lib = libraries.add(str(self.folder), "Protocols")
        docs = kb.documents()
        self.assertEqual({d["item_id"] for d in docs}, {f"file:{lib['id']}:buffer.md", next(i["id"] for i in kb.items(kind="paper")["items"])})
        for d in docs:
            self.assertTrue(Path(d["path"]).is_file())
            self.assertTrue(d["citation"])

    def test_the_agent_sees_ids_it_can_read(self):
        self.paper("7777", text="A rare phrase: quantum dot labelling of exosomes.")
        out = kb.agent_search("exosomes")
        pid = kb.search("exosomes")[0]["id"]
        self.assertIn(f"[{pid}]", out)
        self.assertIn("quantum dot", kb.text(pid))
        self.assertRaises(ValueError, kb.text, "not-an-id")

    def test_a_bad_item_id_is_refused(self):
        with self.assertRaises(ValueError):
            kb.parse_item("whatever")
        self.assertEqual(kb.parse_item("file:lib1:sub/dir/x.pdf"), ("file", "lib1", "sub/dir/x.pdf"))

    def test_the_index_follows_a_removed_paper(self):
        pid = self.paper("8888", text="unique marker zebrafish")
        self.assertTrue(kb.search("zebrafish"))
        papers.remove(pid)
        self.assertEqual(kb.search("zebrafish"), [])


if __name__ == "__main__":
    unittest.main()
