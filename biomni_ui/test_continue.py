import unittest

from biomni_ui.agent import assist


def task(tid, status, prompt, answered=False):
    events = [{"type": "answer", "text": "answer"}] if answered else []
    return {"id": tid, "status": status, "prompt": prompt, "events": events}


class Continue(unittest.TestCase):
    def test_a_short_continue_message_is_recognised_and_a_question_is_not(self):
        for text in ("请继续", "我需要你继续PPT", "continue", "Please keep going"):
            self.assertTrue(assist.is_continue(text), text)
        for text in ("TP53 在哪条染色体上？", "继续研究 " * 10):
            self.assertFalse(assist.is_continue(text), text)

    def test_the_interrupted_question_is_continued_not_an_older_answered_one(self):
        # the sequence from the report: an answered "what can we continue" task, then the PPT task cut short by a restart,
        # then "请继续" (cancelled) and "我需要你继续PPT" (running)
        tasks = [
            task("hi", "done", "你好啊", answered=True),
            task("what", "done", "我们前面有什么任务没有结束的，可以继续", answered=True),
            task("ppt", "interrupted", "找个论文做个汇报ppt"),
            task("go1", "cancelled", "请继续"),
            task("go2", "running", "我需要你继续PPT"),
        ]
        self.assertEqual(assist.continue_target(tasks)["id"], "ppt")

    def test_nothing_is_continued_after_a_finished_answer(self):
        tasks = [task("ppt", "interrupted", "做PPT"), task("ppt2", "done", "做PPT 再来", answered=True)]
        self.assertIsNone(assist.continue_target(tasks))

    def test_a_continue_message_with_no_unfinished_task_has_no_target(self):
        self.assertIsNone(assist.continue_target([task("a", "done", "问题", answered=True), task("b", "running", "请继续")]))
        self.assertIsNone(assist.continue_target([]))

    def test_an_error_or_a_stop_counts_as_unfinished(self):
        self.assertEqual(assist.continue_target([task("x", "error", "分析基因表达")])["id"], "x")
        self.assertEqual(assist.continue_target([task("y", "cancelled", "画图")])["id"], "y")


if __name__ == "__main__":
    unittest.main()
