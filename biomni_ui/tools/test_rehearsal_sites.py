"""The local stand-in sites: pages are served and what the pages post is recorded. No browser is used here; the rehearsal with a browser is run by hand."""

import json
import unittest
import urllib.request

from biomni_ui.tools import rehearsal_sites as rs


class Sites(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = rs.serve(0)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        for v in rs.STATE.values():
            v.clear()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as r:
            return r.read().decode("utf-8")

    def post(self, path, obj):
        req = urllib.request.Request(self.base + path, data=json.dumps(obj).encode("utf-8"), method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read()

    def test_the_pages_are_served(self):
        self.assertIn("写新文章", self.get("/mp/edit"))
        self.assertIn("提交申请", self.get("/jobs/"))
        self.assertIn("草稿箱", self.get("/mp/drafts"))

    def test_a_saved_draft_shows_in_the_list_and_a_publish_is_recorded_apart(self):
        self.post("/mp/api/save", {"title": "标题", "chars": 12, "pictures": 1})
        self.assertEqual(json.loads(self.get("/mp/api/drafts"))[0]["title"], "标题")
        self.assertEqual(rs.STATE["published"], [])
        self.post("/mp/api/publish", {"title": "标题"})
        self.assertEqual(len(rs.STATE["published"]), 1)

    def test_uploads_and_applications_are_recorded(self):
        self.post("/rec/upload", {"kind": "cv", "name": "cv.txt", "size": 9})
        self.post("/jobs/api/apply", {"name": "测试"})
        self.assertEqual(rs.STATE["uploads"][0]["kind"], "cv")
        self.assertEqual(rs.STATE["applied"][0]["name"], "测试")

    def test_unknown_paths_are_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/nothing")
        self.assertEqual(cm.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
