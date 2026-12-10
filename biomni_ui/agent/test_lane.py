import unittest

from biomni_ui.agent import lane


class Pick(unittest.TestCase):
    def test_a_short_explanation_is_answered_directly(self):
        self.assertEqual(lane.pick("用一句话说明 CAR-T 的作用"), "direct")
        self.assertEqual(lane.pick("什么是 mRNA-LNP"), "direct")
        self.assertEqual(lane.pick("Explain what a p-value is in one sentence"), "direct")

    def test_anything_that_depends_on_today_is_not_direct(self):
        self.assertNotEqual(lane.pick("今天上海天气是什么"), "direct")
        self.assertNotEqual(lane.pick("What is the latest CAR-T approval"), "direct")
        self.assertNotEqual(lane.pick("解释一下最近的 FDA 决定"), "direct")

    def test_a_name_to_identify_or_a_record_to_look_up_is_not_direct(self):
        self.assertNotEqual(lane.pick("什么是 PMID 42995488"), "direct")
        self.assertNotEqual(lane.pick("说明一下示例生物这家公司"), "direct")
        self.assertNotEqual(lane.pick("What is https://example.org/page"), "direct")

    def test_files_analysis_and_deliverables_are_deep(self):
        self.assertEqual(lane.pick("解释这个", has_files=True), "deep")
        self.assertEqual(lane.pick("分析差异表达基因并画火山图"), "deep")
        self.assertEqual(lane.pick("写一份关于 CAR-T 的汇报，包含现状和风险"), "deep")

    def test_a_long_or_multi_part_request_is_deep(self):
        self.assertEqual(lane.pick("请完成以下事项：\n1. 查找文献\n2. 核对数据\n3. 写结论"), "deep")
        self.assertEqual(lane.pick("请" + "详细" * 120), "deep")

    def test_the_middle_is_standard_and_an_empty_question_too(self):
        self.assertEqual(lane.pick("CAR-T 治疗常见的耐药机制有哪些"), "standard")
        self.assertEqual(lane.pick(""), "standard")

    def test_the_lanes_can_be_switched_off(self):
        import os

        old = os.environ.get("BIOMNI_UI_LANES")
        try:
            os.environ["BIOMNI_UI_LANES"] = "0"
            self.assertFalse(lane.enabled())
        finally:
            if old is None:
                os.environ.pop("BIOMNI_UI_LANES", None)
            else:
                os.environ["BIOMNI_UI_LANES"] = old
        self.assertTrue(lane.enabled())


class SelfContainedAppTasks(unittest.TestCase):
    """A specific request to work in an app or on a site is long because it is specific: it is not sent down the complex path unless it also asks for research."""

    WORD_PIECE = ("请在 Word 里新写一篇「单细胞分析入门的三个要点」的宣传稿：有标题、副标题，三个二级标题，每节两三句话（只写通用常识，不要引用数据）；第一节后插一张图、第三节后再插一张图，"
                  "图都用 F:/x/cover.png，每张图下面有题注；最后一行写“图片仅为示意”。要直接在打开的 Word 里写，不要生成文件，也不要保存。写完告诉我文档里有几段、几张图。每个二级标题下面的两三句话请写得通俗易懂一些，不要用生僻的术语，也不要写得太长，段与段之间要衔接自然。")

    def test_a_specific_word_or_site_request_is_not_complex_even_when_it_is_long(self):
        self.assertGreaterEqual(len(self.WORD_PIECE), lane.DEEP_MIN_CHARS)
        self.assertEqual(lane.pick(self.WORD_PIECE), "standard")
        self.assertTrue(lane.is_medium(self.WORD_PIECE))  # but it still gets a short checklist
        self.assertEqual(lane.pick("请按公众号推文技能，在后台把一篇短推文存成草稿：标题和作者我给你，用富文本粘贴，保存后到草稿箱核对，不要发表。"), "standard")

    def test_a_request_that_asks_for_research_or_has_files_or_many_parts_stays_complex(self):
        self.assertEqual(lane.pick("以 in vivo HSC 的一篇论文，写一个 Word 宣传稿，图文并茂，图片来自文献。"), "deep")
        self.assertEqual(lane.pick("请在 Word 里写一篇 CAR-T 综述，要有参考文献"), "deep")
        self.assertEqual(lane.pick(self.WORD_PIECE, has_files=True), "deep")
        many = "在 Word 里做以下几件事：" + chr(10) + "1. 写标题" + chr(10) + "2. 写三节正文" + chr(10) + "3. 插两张图" + chr(10) + "4. 加题注"
        self.assertEqual(lane.pick(many), "deep")
        self.assertEqual(lane.pick("写一份实验报告"), "deep")  # no app named: a deliverable as before
        self.assertFalse(lane.self_contained_app_task("x" * 500 + " Word"))  # too long to be one specific request


if __name__ == "__main__":
    unittest.main()
