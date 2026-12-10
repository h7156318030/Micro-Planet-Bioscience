import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import notes
from biomni_ui.papers import papers, papers_qa
from biomni_ui.agent import refs

PDF = b"%PDF-1.4\n" + b"x" * 100


class FakeResolver:
    def resolve(self, items):
        out = {}
        for it in items:
            out[refs.key_of(it["kind"], it["id"])] = {"title": f"Paper {it['id']}", "authors": "Smith JA, Lee K", "journal": "Nat",
                                                     "year": "2025", "doi": f"10.1000/{it['id']}", "kind": "paper",
                                                     "author_list": ["Smith JA", "Lee K"]}
        return out


class Scopes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        self._dirs = (papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE)
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.PDF_DIR = Path(self._tmp.name) / "pdf"
        papers.TEXT_DIR = Path(self._tmp.name) / "text"
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"
        papers.set_context("", "")
        self.resolver = FakeResolver()

    def tearDown(self):
        notes.STORE = self._saved
        papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE = self._dirs
        self._tmp.cleanup()

    def test_only_papers_with_text_or_a_pdf_are_read_and_the_scope_is_respected(self):
        a = papers.add(self.resolver, "1111", conversation_id="c1")["paper"]["id"]
        b = papers.add(self.resolver, "2222", conversation_id="c1")["paper"]["id"]
        papers.add(self.resolver, "3333", conversation_id="c2")
        papers.save_text(a, "Text of paper a. " * 30, "pmc_text")
        papers.save_pdf(b, PDF, "upload")
        docs, skipped = papers_qa.documents_for("conversation", "c1")
        self.assertEqual({d["docname"] for d in docs}, {f"paper:{a}", f"paper:{b}"})
        self.assertEqual(skipped, [])
        docs, skipped = papers_qa.documents_for("conversation", "c2")
        self.assertEqual(docs, [])  # the paper with neither text nor PDF is not read at all

    def test_the_number_of_papers_read_for_one_question_is_capped(self):
        ids = [papers.add(self.resolver, str(1000 + i))["paper"]["id"] for i in range(papers_qa.MAX_DOCS + 2)]
        for pid in ids:
            papers.save_text(pid, "Text. " * 80, "pmc_text")
        docs, skipped = papers_qa.documents_for(None, None)
        self.assertEqual(len(docs), papers_qa.MAX_DOCS)
        self.assertEqual(len(skipped), 2)  # the readable ones beyond the limit are named


class Ask(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        self._dirs = (papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE)
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.PDF_DIR = Path(self._tmp.name) / "pdf"
        papers.TEXT_DIR = Path(self._tmp.name) / "text"
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"
        papers.set_context("", "")
        self.pid = papers.add(FakeResolver(), "4444")["paper"]["id"]
        papers.save_text(self.pid, "Text about the study. " * 40, "pmc_text")
        self.python = Path(self._tmp.name) / "python.exe"
        self.python.write_text("", encoding="utf-8")
        self.worker = Path(self._tmp.name) / "worker.py"
        self.worker.write_text("", encoding="utf-8")

    def tearDown(self):
        notes.STORE = self._saved
        papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE = self._dirs
        self._tmp.cleanup()

    def patches(self):
        return [
            mock.patch.object(papers_qa, "PYTHON", self.python),
            mock.patch.object(papers_qa, "WORKER", self.worker),
            mock.patch.object(papers_qa, "endpoint", lambda: {"base_url": "https://openrouter.ai/api/v1", "api_key": "SECRET-KEY-123", "model": "m/x:free"}),
        ]

    def test_the_key_goes_on_stdin_never_on_the_command_line(self):
        seen = {}

        def fake_run(args, **kw):
            seen["args"] = args
            seen["input"] = kw["input"]
            req = json.loads(kw["input"])
            Path(req["out"]).write_text(json.dumps({"answer": "It studied three patients [1].", "used": [f"paper:{self.pid}"], "errors": [], "error": ""}), encoding="utf-8")
            return mock.Mock(returncode=0, stderr="")

        with self.patches()[0], self.patches()[1], self.patches()[2]:
            res = papers_qa.ask("How many patients?", None, None, runner=fake_run)
        self.assertNotIn("SECRET-KEY-123", " ".join(seen["args"]))
        self.assertIn("SECRET-KEY-123", seen["input"])
        self.assertEqual(res["answer"], "It studied three patients [1].")
        self.assertEqual([s["paper_id"] for s in res["sources"]], [f"paper:{self.pid}"])
        self.assertEqual(res["read"], 1)

    def test_a_worker_that_returns_nothing_is_reported_with_its_last_line(self):
        def fake_run(args, **kw):
            return mock.Mock(returncode=1, stderr="Traceback...\nValueError: bad model")

        with self.patches()[0], self.patches()[1], self.patches()[2]:
            res = papers_qa.ask("q", None, None, runner=fake_run)
        self.assertIn("bad model", res["error"])

    def test_a_timeout_is_reported(self):
        import subprocess

        def fake_run(args, **kw):
            raise subprocess.TimeoutExpired(args, 1)

        with self.patches()[0], self.patches()[1], self.patches()[2]:
            res = papers_qa.ask("q", None, None, runner=fake_run)
        self.assertIn("did not finish", res["error"])

    def test_without_an_installed_engine_or_an_endpoint_nothing_runs(self):
        with mock.patch.object(papers_qa, "PYTHON", Path(self._tmp.name) / "missing.exe"):
            self.assertIn("not installed", papers_qa.ask("q", None, None)["error"])
        with mock.patch.object(papers_qa, "PYTHON", self.python), mock.patch.object(papers_qa, "WORKER", self.worker), \
                mock.patch.object(papers_qa, "endpoint", lambda: None):
            self.assertIn("no model endpoint", papers_qa.ask("q", None, None)["error"])

    def test_the_agent_text_names_the_papers_and_what_was_not_read(self):
        def fake_run(args, **kw):
            req = json.loads(kw["input"])
            Path(req["out"]).write_text(json.dumps({"answer": "Three patients.", "used": [f"paper:{self.pid}"], "errors": ["x: Error"], "error": ""}), encoding="utf-8")
            return mock.Mock(returncode=0, stderr="")

        papers.add(FakeResolver(), "5555")  # saved but without text: named as not read
        papers.set_context("", "")
        with self.patches()[0], self.patches()[1], self.patches()[2], mock.patch.object(papers_qa.subprocess, "run", fake_run):
            text = papers_qa.agent_text("How many?", "all")
        self.assertIn("Three patients.", text)
        self.assertIn("Papers the answer drew on", text)
        self.assertIn("Not read (1)", text)
        self.assertIn("Could not read (1)", text)


class Switching(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._cfg = papers.CONFIG_FILE
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"

    def tearDown(self):
        papers.CONFIG_FILE = self._cfg
        self._tmp.cleanup()

    def test_it_is_off_until_switched_on(self):
        self.assertFalse(papers.load_config()["paperqa"]["enabled"])
        with mock.patch.object(papers_qa, "installed", lambda: True), mock.patch.object(papers_qa, "endpoint", lambda: {"base_url": "x", "api_key": "y", "model": "z"}):
            self.assertFalse(papers_qa.available())
            papers.save_config({"paperqa": {"enabled": True}})
            self.assertTrue(papers_qa.available())

    def test_the_key_is_never_returned_and_a_bad_endpoint_is_refused(self):
        papers.save_config({"paperqa": {"enabled": True, "base_url": "https://openrouter.ai/api/v1/", "model": "m", "api_key": "SECRET-ABCD"}})
        view = papers.public_config()["paperqa"]
        self.assertNotIn("SECRET", json.dumps(view))
        self.assertEqual(view["api_key_hint"], "…ABCD")
        self.assertEqual(papers.load_config()["paperqa"]["base_url"], "https://openrouter.ai/api/v1")
        with self.assertRaises(ValueError):
            papers.save_config({"paperqa": {"base_url": "openrouter.ai no scheme"}})


class Numbering(unittest.TestCase):
    def test_paperqa_citations_become_numbers_that_match_the_sources(self):
        sources = [{"paper_id": "p-b", "title": "B"}, {"paper_id": "p-a", "title": "A"}]
        names = {"smith2023x": "p-a", "lee2024y": "p-b", "other": "p-missing"}
        text = "First point (smith2023x chunk 1). Second (lee2024y pages 2-3), and (other chunk 4) stays."
        out = papers_qa._numbered(text, sources, names)
        self.assertEqual(out, "First point [2]. Second [1], and (other chunk 4) stays.")


class Offered(unittest.TestCase):
    def test_the_agent_is_offered_ask_papers_only_when_paperqa_is_on(self):
        from biomni_ui.agent import native_agent

        with mock.patch.object(papers_qa, "available", lambda: False):
            self.assertFalse(native_agent._paperqa_on())
        with mock.patch.object(papers_qa, "available", lambda: True):
            self.assertTrue(native_agent._paperqa_on())
            self.assertIn("ask_papers", {t.get("name") for t in native_agent.ALL_TOOLS})


if __name__ == "__main__":
    unittest.main()
