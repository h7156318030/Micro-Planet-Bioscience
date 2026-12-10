"""Keeping web pages, regulations and documents from the web in the library."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

from biomni_ui.store import libraries, notes, web_save as ws

PAGE = """<html><head><title>药品生产质量管理规范附录 - 国家药监局</title></head><body><nav>导航</nav>
<article><h1>药品生产质量管理规范细胞治疗产品附录</h1><p>发布时间：2026-03-12</p><p>第一条 本附录适用于细胞治疗产品。</p>
<a href="/files/appendix.pdf">附件1.pdf</a><a href="https://evil.example.cn/x.docx">起草说明</a><a href="/other.html">相关链接</a></article></body></html>""".encode("utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        p = mock.patch.object(notes, "STORE", self.root / "app.db")
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(libraries, "root", lambda: self.root / "library")
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(ws, "_public", lambda url: url)
        p.start()
        self.addCleanup(p.stop)
        self.pages = {}

        def download(url):
            if url not in self.pages:
                raise requests.HTTPError("HTTP 403")
            ctype, data = self.pages[url]
            return url, ctype, data, ""

        p = mock.patch.object(ws, "_download", download)
        p.start()
        self.addCleanup(p.stop)


class Saving(Base):
    def test_a_regulation_page_is_kept_with_its_address_date_and_attached_files(self):
        url = "https://www.nmpa.gov.cn/xxgk/a1.html"
        self.pages = {url: ("text/html", PAGE), "https://www.nmpa.gov.cn/files/appendix.pdf": ("application/pdf", b"%PDF-1.4 appendix")}
        out = ws.save_url(url)
        self.assertEqual((out["status"], out["category"]), ("saved", "regulations"))
        names = [f["name"] for f in out["files"]]
        self.assertEqual(names, ["NMPA_2026-03-12_药品生产质量管理规范细胞治疗产品附录.md", "NMPA_2026-03-12_附件1.pdf"])
        text = Path(out["files"][0]["path"]).read_text(encoding="utf-8")
        for part in (url, "2026-03-12", "第一条 本附录适用于细胞治疗产品。", "起草说明"):
            self.assertIn(part, text)
        self.assertNotIn("导航", text)
        self.assertIn("起草说明", out["message"])  # the attachment that could not be fetched is named
        index = (Path(out["files"][0]["path"]).parent / ws.SOURCES_NAME).read_text(encoding="utf-8-sig")
        self.assertIn(url, index)
        self.assertIn("NMPA_2026-03-12_附件1.pdf", index)
        again = ws.save_url(url)
        self.assertEqual(again["status"], "existing")

    def test_a_pdf_is_kept_as_it_is_in_the_category_chosen(self):
        url = "https://database.ich.org/sites/default/files/Q5A.pdf"
        self.pages = {url: ("application/octet-stream", b"%PDF-1.7 q5a")}
        out = ws.save_url(url, category="other", title="ICH Q5A viral safety")
        self.assertEqual((out["category"], out["files"][0]["name"].startswith("ICH_saved"), out["files"][0]["name"].endswith("_ICH Q5A viral safety.pdf")), ("other", True, True))
        self.assertEqual(Path(out["files"][0]["path"]).read_bytes(), b"%PDF-1.7 q5a")

    def test_a_page_that_refuses_programs_is_kept_as_a_link(self):
        out = ws.save_url("https://www.cde.org.cn/main/news/viewInfoCommon/abc", title="指导原则征求意见稿")
        self.assertEqual(out["status"], "link_only")
        text = Path(out["files"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("https://www.cde.org.cn/main/news/viewInfoCommon/abc", text)
        self.assertIn("指导原则征求意见稿", out["files"][0]["name"])

    def test_an_unknown_category_is_refused_and_a_site_that_is_not_a_regulator_goes_to_other_materials(self):
        self.pages = {"https://news.example.com/a": ("text/html", b"<html><title>News</title><body><p>text</p></body></html>")}
        with self.assertRaises(ws.SaveError):
            ws.save_url("https://news.example.com/a", category="nope")
        self.assertEqual(ws.save_url("https://news.example.com/a")["category"], "other")

    def test_the_agent_saves_an_address_through_library_import(self):
        self.pages = {"https://www.fda.gov/media/1/download": ("application/pdf", b"%PDF-1.4 g")}
        told = libraries.agent_import({"category": "regulations", "source": "https://www.fda.gov/media/1/download", "name": "Guidance"})
        self.assertIn("regulations", told)
        self.assertIn("FDA_saved", told)


class Addresses(unittest.TestCase):
    def test_only_public_web_addresses(self):
        def resolves(ip):
            return mock.patch.object(ws.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (ip, 0))])

        for bad in ("file:///C:/x", "ftp://a.b/c", "http://localhost:8765/api", "notaurl"):
            with self.assertRaises(ws.SaveError, msg=bad):
                ws._public(bad)
        for ip in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "0.0.0.0"):
            with resolves(ip), self.assertRaises(ws.SaveError, msg=ip):
                ws._public("https://somewhere.example/x")
        for ip in ("93.184.216.34", "198.18.0.7"):  # the second is what a proxy's fake-IP mode hands out
            with resolves(ip):
                self.assertEqual(ws._public("https://somewhere.example/x"), "https://somewhere.example/x")

    def test_a_redirect_to_a_private_address_is_not_followed(self):
        class Reply:
            status_code, headers = 302, {"location": "http://127.0.0.1/secret"}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        seen = []

        def check(url):
            seen.append(url)
            if "127.0.0.1" in url:
                raise ws.SaveError("Only public web addresses can be saved.")
            return url

        with mock.patch.object(ws, "_public", check), mock.patch.object(requests.Session, "get", return_value=Reply()), self.assertRaises(ws.SaveError):
            ws._download("https://a.example/x")
        self.assertEqual(seen[-1], "http://127.0.0.1/secret")


if __name__ == "__main__":
    unittest.main()
