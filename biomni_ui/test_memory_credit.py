import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import db_migrations, notes, worklog
from biomni_ui.agent import learning, recall
from biomni_ui.skills.skills import SkillStore


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.folder = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(notes, "STORE", self.folder / "app.db"),
            mock.patch.object(worklog, "STORE", self.folder / "work_log.json"),
        ]
        for p in self._patches:
            p.start()
        self.skills = SkillStore(self.folder / "skills", self.folder / "skills_state.json")

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def task(self, task_id, question, answer="an answer"):
        return worklog.record(None, "conversation", task_id, question, answer)

    def rate(self, task_id, score, comment="", prompt=""):
        """What the rating endpoint does: store the score, then apply it."""
        learning.set_rating(task_id, score, comment)
        return learning.apply_rating(task_id, score, comment, None, self.skills, [], prompt=prompt)


class CreditAssignment(Base):
    def test_a_users_comment_is_not_retired_by_a_low_rating_of_another_task(self):
        self.rate("t1", 4, "Add the founders and the financing", prompt="company profile")
        comment = [n for n in notes.list_items(notes.APPROVED) if n["source"] == "feedback"][0]
        notes.record_use("t2", [comment["id"]])  # t2 was given the note, although the note is about another task
        self.rate("t2", 1, "", prompt="a slide deck about a paper")
        status = [n["status"] for n in notes.list_items(None) if n["id"] == comment["id"]]
        self.assertEqual(status, [notes.APPROVED])

    def test_a_learned_note_is_given_only_to_a_question_it_matches(self):
        notes.add("Use Ensembl gene identifiers for lookups.", None, status=notes.APPROVED, category="Convention", source="auto")
        self.assertEqual(notes.pick("write a slide deck about a paper"), [])
        self.assertEqual([i["text"] for i in notes.pick("look up a gene in Ensembl")], ["Use Ensembl gene identifiers for lookups."])

    def test_a_note_saved_under_the_quick_project_is_given_to_quick_tasks(self):
        notes.add("Always report the sample size.", "quick", status=notes.APPROVED, category="Writing", source="you")
        self.assertEqual([i["text"] for i in notes.pick("summarise a result", None)], ["Always report the sample size."])

    def test_the_users_own_notes_are_given_whenever_they_fit(self):
        notes.add("Always cite PMIDs", None, status=notes.APPROVED, category="Writing", source="you")
        self.assertEqual([i["text"] for i in notes.pick("anything at all")], ["Always cite PMIDs"])


class Lessons(Base):
    QUESTION = "make a lab meeting slide deck from the latest paper"
    SIMILAR = "make a slide deck for the lab meeting from a paper"

    def test_a_poor_answer_becomes_a_lesson_that_keeps_its_question(self):
        self.task("t1", self.QUESTION)
        self.rate("t1", 1, "No figures from the paper, just text.", prompt=self.QUESTION)
        lessons = [n for n in notes.list_items(notes.APPROVED) if n["category"] == "Lesson"]
        self.assertEqual(len(lessons), 1)
        self.assertIn(self.QUESTION, lessons[0]["text"])
        self.assertIn("No figures", lessons[0]["text"])

    def test_a_similar_question_is_given_the_earlier_poor_answer_and_what_the_user_said(self):
        self.task("t1", self.QUESTION)
        self.rate("t1", 1, "No figures from the paper, just text.", prompt=self.QUESTION)
        failures = learning.earlier_failures(self.SIMILAR)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["score"], 1)
        block = learning.failures_block(failures)
        self.assertIn("rated 1/5", block)
        self.assertIn("No figures", block)

    def test_a_good_answer_is_not_given_as_a_failure(self):
        self.task("t1", self.QUESTION)
        self.rate("t1", 5, "Good", prompt=self.QUESTION)
        self.assertEqual(learning.earlier_failures(self.SIMILAR), [])

    def test_the_review_rule_is_kept_as_a_waiting_lesson_and_given_with_the_failure(self):
        self.task("t1", self.QUESTION)
        self.rate("t1", 1, "", prompt=self.QUESTION)
        notes.add("Lesson (suggested by a review of a 1/5 answer): include the paper figures", None, status=notes.PROPOSED,
                  category="Lesson", source="agent", task_id="t1")
        failures = learning.earlier_failures(self.SIMILAR)
        self.assertIn("paper figures", failures[0]["rule"])
        self.assertIn("not yet confirmed", learning.failures_block(failures))


class Ranking(Base):
    def test_full_text_ranking_keeps_the_texts_that_share_terms(self):
        ranked = recall.rank("paper slide deck", [("a", "slides for a paper deck"), ("b", "gene identifiers")])
        self.assertEqual([k for _s, k in ranked], ["a"])
        self.assertEqual(recall.rank("unrelated words", [("a", "slides")]), [])

    def test_chinese_terms_are_matched_as_two_character_pieces(self):
        ranked = recall.rank("论文汇报PPT", [("a", "制作论文汇报PPT时必须加入论文原图"), ("b", "查询基因编号")])
        self.assertEqual([k for _s, k in ranked], ["a"])


class Migration(Base):
    def test_the_migration_restores_a_users_comment_that_a_rating_put_back_to_waiting(self):
        note = notes.add("Feedback on an earlier answer (rated 4/5): add the founders", None, status=notes.APPROVED,
                         category="Feedback", source="feedback", task_id="t9")
        notes.set_status(note["id"], notes.PROPOSED, "the task it was given was rated 1/5")
        db = notes._connect()
        db.executescript(db_migrations._V16)
        db.commit()
        db.close()
        self.assertEqual([n["id"] for n in notes.list_items(notes.APPROVED)], [note["id"]])


if __name__ == "__main__":
    unittest.main()
