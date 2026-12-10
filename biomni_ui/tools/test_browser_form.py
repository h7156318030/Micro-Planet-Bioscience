"""browser_form: a form by the names of its controls. Labels are matched without guessing, nothing is done when one does not match, and a button that sends is not clicked on a quiet label."""

import unittest
from unittest import mock

from biomni_ui.tools import browser_tool as bt
from biomni_ui.tools import device_agent as dev


def el(ref, tag, name, type_="", role=""):
    return {"ref": ref, "tag": tag, "name": name, "type": type_, "role": role, "href": ""}


PAGE = [
    el(1, "input", "标题", "text"),
    el(2, "input", "作者", "text"),
    el(3, "div", "正文 [rich text editor]", "", "textbox"),
    el(4, "textarea", "摘要"),
    el(5, "input", "封面", "file"),
    el(6, "select", "类别"),
    el(7, "input", "原创声明 [not checked]", "checkbox"),
    el(8, "button", "保存为草稿"),
    el(9, "button", "发表"),
    el(10, "button", "保存并发表"),
    el(11, "input", "标题备注", "text"),
]


class Matching(unittest.TestCase):
    def test_a_label_finds_the_control_by_name_best_match_first(self):
        e, err = bt._match(PAGE, "标题", ("text", "editor"))
        self.assertEqual((e["ref"], err), (1, ""))  # "标题" equals [1]; "标题备注" only contains it
        self.assertEqual(bt._match(PAGE, "正文", ("editor", "text"))[0]["ref"], 3)
        self.assertEqual(bt._match(PAGE, "封面", ("file",))[0]["ref"], 5)
        self.assertEqual(bt._match(PAGE, "保存为草稿", ("button",))[0]["ref"], 8)

    def test_no_match_and_two_matches_are_said_not_guessed(self):
        e, err = bt._match(PAGE, "不存在", ("text",))
        self.assertIsNone(e)
        self.assertIn("no control called", err)
        e, err = bt._match(PAGE, "保存", ("button",))  # "保存为草稿" and "保存并发表" both start with it
        self.assertIsNone(e)
        self.assertIn("matches 2 controls", err)
        self.assertIsNone(bt._match(PAGE, "", ("text",))[0])

    def test_kinds_keep_a_text_label_from_taking_a_button_or_a_box(self):
        self.assertIsNone(bt._match(PAGE, "发表", ("text", "editor"))[0])
        self.assertEqual(bt._match(PAGE, "原创声明", ("check",))[0]["ref"], 7)


class Running(unittest.TestCase):
    def setUp(self):
        self.calls = []
        patches = [
            mock.patch.object(bt, "_run", side_effect=lambda f, **k: f(None)),
            mock.patch.object(bt, "_elements", return_value=PAGE),
            mock.patch.object(bt, "fill_many", side_effect=lambda f: self.calls.append(("fill", f)) or "Filled"),
            mock.patch.object(bt, "upload", side_effect=lambda r, p: self.calls.append(("upload", r, p)) or "Attached"),
            mock.patch.object(bt, "paste_html", side_effect=lambda r, p: self.calls.append(("paste", r, p)) or "Pasted"),
            mock.patch.object(bt, "click", side_effect=lambda r, *a: self.calls.append(("click", r)) or "Clicked"),
            mock.patch.object(bt, "read_page", return_value="PAGE TEXT"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_a_form_is_filled_in_order_and_the_page_is_read_at_the_end(self):
        out = bt.fill_form(fields=[{"label": "标题", "text": "T"}, {"label": "作者", "text": "A"}], uploads=[{"label": "封面", "path": "c.png"}],
                           pastes=[{"label": "正文", "path": "a.html"}], click_label="保存为草稿")
        self.assertEqual([c[0] for c in self.calls], ["fill", "upload", "paste", "click"])
        self.assertEqual(self.calls[0][1], [{"ref": 1, "text": "T"}, {"ref": 2, "text": "A"}])
        self.assertEqual(self.calls[-1], ("click", 8))
        self.assertIn("Page now:\nPAGE TEXT", out)

    def test_one_label_that_does_not_match_means_nothing_is_done_and_the_controls_are_listed(self):
        out = bt.fill_form(fields=[{"label": "标题", "text": "T"}, {"label": "副标题", "text": "x"}], click_label="保存为草稿")
        self.assertTrue(out.startswith("Nothing was done"))
        self.assertIn("[1] text: 标题", out)
        self.assertEqual(self.calls, [])

    def test_a_button_that_sends_is_not_clicked_on_a_quiet_label_but_is_when_the_label_says_so(self):
        # "确认" is not in the label, but the matched button's name says it publishes
        page = PAGE + [el(12, "button", "完成")]
        with mock.patch.object(bt, "_elements", return_value=page), mock.patch.object(bt, "sensitive", side_effect=lambda n: "发表" in (n or "")):
            quiet = bt.fill_form(click_label="保存并", read_after=False)
        self.assertIn("Did not click", quiet)
        self.assertNotIn(("click", 10), self.calls)
        with mock.patch.object(bt, "sensitive", side_effect=lambda n: "发表" in (n or "")):
            said = bt.fill_form(click_label="保存并发表", read_after=False)
        self.assertEqual(self.calls[-1], ("click", 10))
        self.assertNotIn("Did not click", said)

    def test_a_failing_step_stops_the_rest(self):
        with mock.patch.object(bt, "upload", return_value="The browser step failed: nope"):
            out = bt.fill_form(fields=[{"label": "标题", "text": "T"}], uploads=[{"label": "封面", "path": "c.png"}], pastes=[{"label": "正文", "path": "a.html"}], read_after=False)
        self.assertNotIn(("paste", 3, "a.html"), self.calls)
        self.assertIn("Stopped at the first failure", out)

    def test_an_empty_call_says_what_to_give(self):
        self.assertIn("Nothing to do", bt.fill_form())


class Gate(unittest.TestCase):
    def test_a_quiet_form_is_allowed_and_a_sending_button_is_asked(self):
        asked = []

        def permit(tool, cid):
            asked.append(tool)
            return "allow"

        with mock.patch.object(dev.bt, "waiting", return_value=""), mock.patch.object(dev.bt, "audit"), mock.patch.object(dev.bt, "current_host", return_value="example.com"):
            self.assertIsNone(dev.gate("browser_form", {"fields": [{"label": "a", "text": "b"}], "click": "Save draft"}, permit, "c1"))
            self.assertIsNone(dev.gate("browser_form", {"fields": [], "click": "发表"}, permit, "c2"))
        self.assertIn("fill a form", asked[0])
        self.assertIn(dev.SENSITIVE_NOTE, asked[1])

    def test_a_refused_sending_button_refuses_the_whole_call(self):
        with mock.patch.object(dev.bt, "waiting", return_value=""), mock.patch.object(dev.bt, "audit"), mock.patch.object(dev.bt, "current_host", return_value="example.com"):
            out = dev.gate("browser_form", {"click": "发表"}, lambda t, c: "deny", "c3")
        self.assertIn("Refused", out)

    def test_the_agent_is_offered_the_tool(self):
        self.assertIn("browser_form", dev.BROWSER_NAMES)


if __name__ == "__main__":
    unittest.main()


class SensitiveWords(unittest.TestCase):
    """The buttons that put something out under the person's name are asked each time: publishing an article, a mass send, an application, a first message to a recruiter."""

    def test_publish_and_apply_buttons_are_sensitive_and_a_draft_button_is_not(self):
        for label in ("发表", "群发", "投递简历", "立即沟通", "打招呼", "立即申请", "Publish", "Apply now" if False else "Submit"):
            self.assertTrue(bt.sensitive(label), label)
        for label in ("保存为草稿", "草稿箱", "新的创作", "搜索", "下一步"):
            self.assertFalse(bt.sensitive(label), label)
