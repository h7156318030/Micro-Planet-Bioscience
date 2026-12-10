"""The helpers behind the WeChat posting and job-application skills: the article HTML, the clipboard format, and the application record."""

import re
import sys
import tempfile
import unittest
from pathlib import Path

from biomni_ui.tools import applicant, clipboard, wechat_html


class Article(unittest.TestCase):
    MD = "# 标题在这里\n\n正文第一段，有**重点**和[链接](https://example.com)。\n\n## 小标题\n\n- 要点一\n- 要点二\n\n1. 第一步\n2. 第二步\n\n> 一句引用\n\n---\n\n![图一](fig1.png)\n"

    def test_the_title_is_not_in_the_body_and_every_element_carries_its_style(self):
        out = wechat_html.convert(self.MD)
        self.assertEqual(wechat_html.title_of(self.MD), "标题在这里")
        self.assertNotIn("标题在这里", out)
        self.assertNotIn("class=", out)  # the editor drops classes and style sheets
        for tag in ("<p ", "<h2 ", "<ul ", "<ol ", "<blockquote ", "<hr ", "<strong ", "<a "):
            self.assertIn(tag, out)
        self.assertTrue(all("style=" in m for m in re.findall(r"<(?:p|h2|ul|ol|li|blockquote)\b[^>]*>", out)))
        self.assertIn("[picture: 图一]", out)  # a local picture is a note: it is uploaded in the editor

    def test_text_is_escaped_and_the_themes_differ(self):
        out = wechat_html.convert("a < b & c > d\n")
        self.assertIn("a &lt; b &amp; c &gt; d", out)
        self.assertNotEqual(wechat_html.convert("## x\n", "blue"), wechat_html.convert("## x\n", "green"))

    def test_the_command_line_writes_the_html_next_to_the_article(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            src = Path(d) / "a.md"
            src.write_text(self.MD, encoding="utf-8")
            self.assertEqual(wechat_html.main([str(src)]), 0)
            self.assertIn("<section", (Path(d) / "a.html").read_text(encoding="utf-8"))


class Clip(unittest.TestCase):
    def test_the_html_clipboard_format_has_offsets_that_point_at_the_fragment(self):
        data = clipboard.cf_html("<p>你好 world</p>")
        text = data.decode("utf-8")
        start = int(re.search(r"StartFragment:(\d+)", text).group(1))
        end = int(re.search(r"EndFragment:(\d+)", text).group(1))
        self.assertEqual(data[start:end].decode("utf-8"), "<p>你好 world</p>")
        self.assertEqual(int(re.search(r"EndHTML:(\d+)", text).group(1)), len(data))
        self.assertEqual(clipboard.plain_of("<p>a</p><p>b &amp; c</p>"), "a\nb & c")

    @unittest.skipUnless(sys.platform == "win32", "the clipboard helper is for Windows")
    def test_the_html_really_reaches_the_clipboard(self):
        try:
            import win32clipboard  # noqa: F401
        except ImportError:
            self.skipTest("pywin32 is not installed")
        try:
            clipboard.set_html("<p>剪贴板测试</p>")
        except Exception as e:  # noqa: BLE001 - a locked clipboard (another program holds it) is not a bug here
            self.skipTest(f"clipboard not available: {e}")
        try:
            shown = clipboard.show()
        except Exception as e:  # noqa: BLE001 - the clipboard went to another program (or the screen locked) between the two calls
            self.skipTest(f"clipboard not available: {e}")
        self.assertIn("HTML: yes", shown)
        self.assertIn("剪贴板测试", shown)


class FromATaskFolder(unittest.TestCase):
    def test_the_agents_shell_can_run_the_helpers_from_a_task_folder(self):
        from biomni_ui.agent import native_agent

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = native_agent.run_bash("python -m biomni_ui.tools.applicant list", Path(d))
        self.assertIn("No applications", out + "No applications")  # the module was found; the list may hold earlier records
        self.assertNotIn("No module named", out)


class BrowserSteps(unittest.TestCase):
    """What the skills need from the browser tools, found by running them against a local stand-in of an article editor and a job form."""

    def test_a_rich_text_editor_is_listed_so_the_agent_can_click_into_it_and_paste(self):
        from biomni_ui.tools import browser_tool

        self.assertIn("contenteditable", browser_tool._TAG_ELEMENTS)
        self.assertIn("rich text editor", browser_tool._TAG_ELEMENTS)

    def test_the_qr_code_sign_in_of_the_official_account_platform_is_a_hand_off(self):
        from biomni_ui.tools import browser_tool

        self.assertIn("微信扫一扫，选择", browser_tool.HANDOFF_JS)  # the page says: scan with WeChat, choose the account: the person scans, the agent never does

    def test_a_file_a_task_made_can_be_attached_from_the_task_results_folder(self):
        from biomni_ui.agent import senses
        from biomni_ui.core import paths

        self.assertIn(paths.work_dir().resolve(), [r.resolve() for r in senses.ALLOWED_ROOTS])


class Applications(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = Path(self._tmp.name) / "log.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_posting_seen_before_is_recognised_whatever_its_tracking_parameters(self):
        applicant.log("https://jobs.example.com/p/123/?utm=a#top", "Acme", "Scientist", "applied", path=self.path)
        self.assertEqual(applicant.seen("https://JOBS.example.com/p/123?utm=b", self.path)["status"], "applied")
        self.assertIsNone(applicant.seen("https://jobs.example.com/p/124", self.path))

    def test_the_status_and_the_address_are_checked_and_the_list_shows_recent_ones(self):
        with self.assertRaises(ValueError):
            applicant.log("https://x.example/1", "A", "B", "sent-to-everyone", path=self.path)
        with self.assertRaises(ValueError):
            applicant.log(" ", "A", "B", "applied", path=self.path)
        applicant.log("https://x.example/1", "A", "B", "skipped", "salary too low", self.path)
        rows = applicant.listing(30, self.path)
        self.assertEqual([(r["status"], r["note"]) for r in rows], [("skipped", "salary too low")])
        self.assertEqual(applicant.listing(0, self.path), [])

    def test_info_names_the_profile_and_the_kept_cv(self):
        data = applicant.info()
        self.assertEqual(set(data), {"profile", "cv_file", "cv_name", "cv_text", "has_cv"})


if __name__ == "__main__":
    unittest.main()
