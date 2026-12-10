import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

from biomni_ui.store import db_migrations, kb, notes, notion

TOKEN = "secret_" + "a1B2c3D4e5" * 4 + "xyz"
PAGE_A = "11111111-2222-3333-4444-555555555555"
PAGE_B = "66666666-7777-8888-9999-000000000000"
TOGGLE = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def rt(text):
    return [{"plain_text": text}]


def page(pid, title, edited):
    return {"object": "page", "id": pid, "last_edited_time": edited, "url": f"https://www.notion.so/{pid.replace('-', '')}",
            "parent": {"type": "workspace", "workspace": True},
            "properties": {"Name": {"id": "title", "type": "title", "title": rt(title)}}}


class FakeNotion:
    """Stands in for api.notion.com: the pages shared with the integration, and their blocks."""

    def __init__(self):
        self.pages = {}
        self.blocks = {}
        self.calls = []
        self.reject = False
        self.search_error = None

    def __call__(self, tok, method, path, body=None):
        self.calls.append((method, path))
        if path == "/users/me":
            if self.reject:
                raise notion.NotionError("Notion did not accept this token. Copy the whole token from the integration's page in Notion.")
            return {"object": "user", "type": "bot", "name": "Biomni", "bot": {"workspace_name": "Lab"}}
        if path == "/search":
            if self.search_error:
                raise self.search_error
            results = sorted(self.pages.values(), key=lambda p: p["last_edited_time"], reverse=True)
            return {"object": "list", "results": results, "has_more": False, "next_cursor": None}
        if path.startswith("/blocks/"):
            block_id = path.split("/")[2].split("?")[0]
            return {"object": "list", "results": self.blocks.get(block_id, []), "has_more": False, "next_cursor": None}
        raise AssertionError(f"unexpected request {method} {path}")


class NotionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmp.name)
        self._saved = (notes.STORE, notion.CONFIG_FILE, notion.TEXT_DIR, notion.PACE, notion._call)
        notes.STORE = root / "db" / "app.db"
        notion.CONFIG_FILE = root / "cfg" / "notion.json"
        notion.TEXT_DIR = root / "text"
        notion.PACE = 0
        self.real_call = notion._call
        self.fake = FakeNotion()
        notion._call = self.fake
        with notion._state_lock:
            notion._state.update(running=False, done=0, total=0, phase="", error="")

    def tearDown(self):
        notes.STORE, notion.CONFIG_FILE, notion.TEXT_DIR, notion.PACE, notion._call = self._saved
        self._tmp.cleanup()

    def shared_two_pages(self):
        self.fake.pages = {
            PAGE_A: page(PAGE_A, "Lipid nanoparticle screen", "2026-11-01T10:00:00.000Z"),
            PAGE_B: page(PAGE_B, "Journal club", "2026-10-01T09:00:00.000Z"),
        }
        self.fake.blocks[PAGE_A] = [
            {"id": "b1", "type": "heading_2", "has_children": False, "heading_2": {"rich_text": rt("Method")}},
            {"id": "b2", "type": "paragraph", "has_children": False,
             "paragraph": {"rich_text": rt("The formulation used ionizable lipid C12-200 at pH 4.")}},
            {"id": TOGGLE, "type": "toggle", "has_children": True, "toggle": {"rich_text": rt("Details")}},
            {"id": "b4", "type": "bulleted_list_item", "has_children": False,
             "bulleted_list_item": {"rich_text": rt("Buffer exchange by dialysis")}},
            {"id": "b5", "type": "code", "has_children": False, "code": {"rich_text": rt("print(1)"), "language": "python"}},
            {"id": "b6", "type": "child_page", "has_children": True, "child_page": {"title": "Raw data"}},
        ]
        self.fake.blocks[TOGGLE] = [{"id": "t1", "type": "paragraph", "has_children": False,
                                     "paragraph": {"rich_text": rt("Hidden detail: 3 mice per group.")}}]
        self.fake.blocks[PAGE_B] = [{"id": "c1", "type": "paragraph", "has_children": False,
                                     "paragraph": {"rich_text": rt("Discussed the preprint.")}}]

    def test_a_token_that_does_not_look_like_one_is_refused(self):
        with self.assertRaises(notion.NotionError):
            notion.connect("hello")
        self.assertFalse(notion.CONFIG_FILE.exists())

    def test_a_token_is_checked_with_notion_and_only_its_last_four_characters_are_shown(self):
        st = notion.connect(TOKEN)
        self.assertTrue(st["connected"])
        self.assertEqual(st["workspace"], "Lab")
        self.assertEqual(st["token_hint"], "…" + TOKEN[-4:])
        self.assertNotIn(TOKEN, json.dumps(st))
        self.assertEqual(json.loads(notion.CONFIG_FILE.read_text(encoding="utf-8"))["token"], TOKEN)

    def test_a_token_that_notion_refuses_is_not_kept(self):
        self.fake.reject = True
        with self.assertRaises(notion.NotionError):
            notion.connect(TOKEN)
        self.assertFalse(notion.CONFIG_FILE.exists())
        self.assertFalse(notion.status()["connected"])

    def test_a_sync_reads_the_shared_pages_into_the_knowledge_base(self):
        notion.connect(TOKEN)
        self.shared_two_pages()
        result = notion.sync(TOKEN)
        self.assertEqual((result["found"], result["added"], result["complete"]), (2, 2, True))
        self.assertEqual(kb.items()["counts"]["page"], 2)
        hits = kb.search("C12-200")
        self.assertEqual([h["id"] for h in hits], [kb.page_item(PAGE_A)])
        self.assertEqual(hits[0]["kind"], "page")
        text = kb.text(kb.page_item(PAGE_A))
        self.assertIn("Lipid nanoparticle screen", text)
        self.assertIn("## Method", text)
        self.assertIn("- Buffer exchange by dialysis", text)
        self.assertIn("  Hidden detail: 3 mice per group.", text)  # a toggle's contents, indented under it
        self.assertIn("[Sub-page] Raw data", text)
        self.assertIn("```python\nprint(1)\n```", text)
        self.assertIn("Notion page", kb.agent_search("C12-200"))

    def test_only_pages_that_changed_are_read_again(self):
        notion.connect(TOKEN)
        self.shared_two_pages()
        notion.sync(TOKEN)
        self.fake.calls.clear()
        again = notion.sync(TOKEN)
        self.assertEqual((again["unchanged"], again["updated"], again["added"]), (2, 0, 0))
        self.assertFalse(any(path.startswith("/blocks") for _m, path in self.fake.calls))
        self.fake.pages[PAGE_B] = page(PAGE_B, "Journal club", "2026-11-10T08:00:00.000Z")
        self.fake.blocks[PAGE_B] = [{"id": "c2", "type": "paragraph", "has_children": False,
                                     "paragraph": {"rich_text": rt("Discussed the revised preprint.")}}]
        third = notion.sync(TOKEN)
        self.assertEqual((third["updated"], third["unchanged"]), (1, 1))
        self.assertEqual([h["id"] for h in kb.search("revised")], [kb.page_item(PAGE_B)])

    def test_a_page_no_longer_shared_is_removed_from_this_computer(self):
        notion.connect(TOKEN)
        self.shared_two_pages()
        notion.sync(TOKEN)
        del self.fake.pages[PAGE_B]
        result = notion.sync(TOKEN)
        self.assertEqual(result["removed"], 1)
        self.assertIsNone(kb.get(kb.page_item(PAGE_B)))
        self.assertIsNone(notion.get_page(PAGE_B))
        self.assertFalse((notion.TEXT_DIR / f"{PAGE_B}.md").exists())

    def test_a_rate_limit_is_waited_out(self):
        request = httpx.Request("GET", "https://api.notion.com/v1/users/me")
        busy = httpx.Response(429, headers={"retry-after": "0"}, request=request)
        ok = httpx.Response(200, json={"ok": True}, request=request)
        notion._call = self.real_call
        with mock.patch("biomni_ui.store.notion.httpx.request", side_effect=[busy, ok]) as req:
            self.assertEqual(notion._call(TOKEN, "GET", "/users/me"), {"ok": True})
        self.assertEqual(req.call_count, 2)

    def test_an_error_from_notion_never_shows_the_token(self):
        request = httpx.Request("GET", "https://api.notion.com/v1/users/me")
        broken = httpx.Response(500, json={"message": f"bad token {TOKEN}"}, request=request)
        notion._call = self.real_call
        with mock.patch("biomni_ui.store.notion.httpx.request", return_value=broken):
            with self.assertRaises(notion.NotionError) as ctx:
                notion._call(TOKEN, "GET", "/users/me")
        self.assertNotIn(TOKEN, str(ctx.exception))
        self.assertIn("HTTP 500", str(ctx.exception))

    def test_disconnect_forgets_the_token_and_the_local_copies(self):
        notion.connect(TOKEN)
        self.shared_two_pages()
        notion.sync(TOKEN)
        st = notion.disconnect()
        self.assertFalse(st["connected"])
        self.assertEqual(st["pages"], 0)
        self.assertFalse(notion.CONFIG_FILE.exists())
        self.assertIsNone(kb.get(kb.page_item(PAGE_A)))
        self.assertEqual(kb.search("C12-200"), [])

    def test_a_page_keeps_its_scope_and_is_found_for_the_answer_tool_after_a_rebuild(self):
        notion.connect(TOKEN)
        self.shared_two_pages()
        notion.sync(TOKEN)
        item = kb.page_item(PAGE_A)
        self.assertTrue(kb.link(item, "project", "proj1"))
        counts = kb.rebuild()
        self.assertEqual(counts["pages"], 2)
        self.assertEqual(kb.links_of(item), [{"level": "project", "ref_id": "proj1"}])
        docs = kb.documents(level="project", ref_id="proj1")
        self.assertEqual([d["item_id"] for d in docs], [item])
        self.assertTrue(Path(docs[0]["path"]).is_file())
        self.assertIn("Notion page", docs[0]["citation"])

    def test_a_background_sync_reports_its_result(self):
        notion.connect(TOKEN)
        self.shared_two_pages()
        notion.start_sync()
        self.wait_for_sync()
        st = notion.status()
        self.assertFalse(st["running"])
        self.assertEqual(st["error"], "")
        self.assertEqual(st["last_result"]["added"], 2)
        self.assertGreater(st["last_sync"], 0)

    def test_a_failed_sync_says_so_without_the_token(self):
        notion.connect(TOKEN)
        self.fake.search_error = RuntimeError(f"search broke with {TOKEN}")
        notion.start_sync()
        self.wait_for_sync()
        st = notion.status()
        self.assertIn("search broke", st["error"])
        self.assertNotIn(TOKEN, json.dumps(st))

    def test_the_pages_table_is_part_of_the_schema(self):
        db = notes._connect()
        try:
            self.assertEqual(db_migrations.current_version(db), db_migrations.LATEST)
            self.assertIsNotNone(db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='notion_pages'").fetchone())
        finally:
            db.close()

    def wait_for_sync(self):
        for _ in range(500):
            with notion._state_lock:
                if not notion._state["running"]:
                    return
            time.sleep(0.01)
        self.fail("the background sync did not finish")


if __name__ == "__main__":
    unittest.main()
