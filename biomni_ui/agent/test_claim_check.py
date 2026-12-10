"""P1-3: an answer that claims an action the run did not take gets a note under it; one backed by the run's events is left alone."""

from __future__ import annotations

import json
import sqlite3
import unittest

from biomni_ui.agent import claim_check as cc


def code(text: str) -> dict:
    return {"type": "code", "code": text}


class Claims(unittest.TestCase):
    def test_a_started_discussion_with_no_sub_agent_or_task_is_flagged(self):
        events = [code("chembl_target_compounds(target='imatinib')")]
        self.assertEqual(cc.unsupported("已启动三个 bot 讨论，结论如下", events), ["启动或安排"])

    def test_a_started_discussion_backed_by_a_sub_agent_is_not_flagged(self):
        events = [{"type": "subagent", "task": "recipe"}]
        self.assertEqual(cc.unsupported("已启动三个 bot 讨论，结论如下", events), [])

    def test_a_task_start_tool_call_supports_a_started_claim(self):
        events = [{"type": "tool", "name": "task_start"}]
        self.assertEqual(cc.unsupported("已经开始一个任务", events), [])

    def test_an_email_claimed_as_sent_is_flagged_without_a_send_action(self):
        events = [code("pubmed_search('CAR-T')")]
        self.assertEqual(cc.unsupported("已发送邮件给团队。", events), ["发送"])

    def test_a_save_claim_is_supported_by_a_save_call_in_the_code(self):
        events = [code("save_paper(pmid='123')")]
        self.assertEqual(cc.unsupported("已保存到文献库", events), [])

    def test_english_claims_are_checked_too(self):
        self.assertEqual(cc.unsupported("I have started a task on that.", []), ["启动或安排"])

    def test_an_answer_with_no_claim_is_unchanged(self):
        answer = "imatinib 的 ChEMBL ID 是 CHEMBL941。"
        self.assertEqual(cc.unsupported(answer, []), [])
        self.assertEqual(cc.annotate(answer, []), answer)

    def test_each_label_is_listed_once_and_the_note_names_it(self):
        answer = "已保存两篇，已保存摘要，已发送提醒。"
        self.assertEqual(cc.unsupported(answer, []), ["发送", "保存"])
        note = cc.annotate(answer, [])
        self.assertTrue(note.startswith(answer))
        self.assertIn("「发送、保存」", note)
        self.assertIn("以本轮记录为准", note)


class Events(unittest.TestCase):
    def test_events_of_reads_a_task_in_order_and_skips_bad_rows(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE events (task_id TEXT, seq INTEGER, body TEXT)")
        db.execute("INSERT INTO events VALUES ('t1', 2, ?)", (json.dumps({"type": "answer", "text": "x"}),))
        db.execute("INSERT INTO events VALUES ('t1', 1, ?)", (json.dumps({"type": "code", "code": "f()"}),))
        db.execute("INSERT INTO events VALUES ('t1', 3, 'not json')")
        got = cc.events_of(db, "t1")
        self.assertEqual([e["type"] for e in got], ["code", "answer"])


class DescribedSaves(unittest.TestCase):
    """A count of papers that are already saved describes the library; it does not claim that a save was done just now."""

    def test_a_description_of_saved_papers_is_not_flagged(self):
        answer = "你的文库目前有 7 篇已保存论文：5 篇待读。"
        self.assertNotIn("核对", cc.annotate(answer, []))

    def test_a_save_that_was_done_is_still_flagged_without_a_run(self):
        self.assertIn("核对", cc.annotate("结果已保存到 ui_data/x.md。", []))


if __name__ == "__main__":
    unittest.main()


class FileClaims(unittest.TestCase):
    def test_a_file_claimed_as_made_needs_a_file_in_the_run(self):
        self.assertEqual(cc.unsupported("三份文件已在结果目录中生成并核验通过", []), ["生成文件"])
        self.assertEqual(cc.unsupported("三份文件已在结果目录中生成并核验通过", [{"type": "observation", "files": ["/x.docx"]}]), [])

    def test_a_document_tool_call_supports_a_file_claim(self):
        self.assertEqual(cc.unsupported("已生成报告", [code("make_docx(title='t')")]), [])
