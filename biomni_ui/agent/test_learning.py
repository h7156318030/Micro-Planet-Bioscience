import sqlite3
import types
import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.store import db_migrations, notes
from biomni_ui.agent import dream, learning
from biomni_ui.skills.skills import SkillStore

LONG = "The TP53 accession is P04637 (reviewed, Swiss-Prot), taken from the UniProt record. " * 3


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.folder = Path(self._tmp.name)
        self._saved = notes.STORE
        notes.STORE = self.folder / "app.db"
        self.skills = SkillStore(self.folder / "skills", self.folder / "skills_state.json")

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def suggest(self, task_id, text, project=None):
        reply = f'[{{"text": "{text}", "category": "Preference"}}]'
        return notes.learn("q", LONG, project, lambda s, u: reply, task_id=task_id)


class Migrations(Base):
    def test_a_fresh_database_reaches_the_latest_version_and_running_again_changes_nothing(self):
        db = sqlite3.connect(str(self.folder / "fresh.db"))
        self.assertEqual(db_migrations.migrate(db), db_migrations.LATEST)
        self.assertEqual(db_migrations.migrate(db), db_migrations.LATEST)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ("task_ratings", "memory_notes", "skill_outcomes", "dream_runs", "note_uses"):
            self.assertIn(t, tables)
        db.close()

    def test_a_failed_step_leaves_the_version_where_it_was(self):
        db = sqlite3.connect(str(self.folder / "broken.db"))
        db_migrations.migrate(db)
        db.execute(f"PRAGMA user_version = {db_migrations.LATEST - 1}")  # pretend the last step has not run yet
        original = db_migrations.MIGRATIONS[-1]

        def boom(d):
            d.execute("CREATE TABLE half_done (x INTEGER)")
            raise RuntimeError("boom")

        db_migrations.MIGRATIONS[-1] = (original[0], original[1], boom)
        try:
            with self.assertRaises(RuntimeError):
                db_migrations.migrate(db)
        finally:
            db_migrations.MIGRATIONS[-1] = original
        self.assertEqual(db_migrations.current_version(db), db_migrations.LATEST - 1)
        self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='half_done'").fetchone())  # rolled back
        db.close()


class Ratings(Base):
    def test_scores_are_checked_and_can_be_cleared(self):
        with self.assertRaises(ValueError):
            learning.set_rating("t1", 0)
        with self.assertRaises(ValueError):
            learning.set_rating("t1", 6)
        self.assertEqual(learning.set_rating("t1", 4, "good")["score"], 4)
        self.assertEqual(learning.rating_of("t1")["comment"], "good")
        self.assertIsNone(learning.set_rating("t1", None, "")["score"])

    def test_a_high_score_approves_the_suggestion_its_task_made(self):
        self.suggest("t1", "Report gene accessions as UniProt Swiss-Prot entries")
        self.assertEqual(notes.list_items(notes.APPROVED), [])
        learning.set_rating("t1", 5)
        learning.apply_rating("t1", 5, "", None, self.skills, [])
        self.assertEqual(len(notes.list_items(notes.APPROVED)), 1)

    def test_a_low_score_puts_back_the_suggestion_it_was_given(self):
        self.suggest("t1", "Use hg19 coordinates for every genomic query")
        notes.approve(notes.list_items(notes.PROPOSED)[0]["id"])
        notes.record_use("t9", [notes.list_items(notes.APPROVED)[0]["id"]])
        notes.record_use("t1", [notes.list_items(notes.APPROVED)[0]["id"]])
        learning.apply_rating("t1", 1, "", None, self.skills, [])
        self.assertEqual(notes.list_items(notes.APPROVED), [])
        self.assertEqual(len(notes.list_items(notes.PROPOSED)), 1)  # kept, waiting, not deleted

    def test_the_users_own_note_is_never_retired_by_a_rating(self):
        mine = notes.add("Always report p-values to two significant digits")
        notes.record_use("t1", [mine["id"]])
        learning.apply_rating("t1", 1, "", None, self.skills, [])
        self.assertEqual(notes.list_items(notes.APPROVED)[0]["id"], mine["id"])

    def test_a_comment_becomes_a_note_for_the_project(self):
        learning.apply_rating("t2", 2, "Too long, use a table", "proj1", self.skills, [])
        mine = [n for n in notes.list_items(notes.APPROVED) if n["source"] == "feedback"]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["project_id"], "proj1")
        self.assertIn("Too long, use a table", mine[0]["text"])

    def test_two_tasks_that_suggest_the_same_fact_approve_it_by_rule(self):
        self.suggest("t1", "Give the genome build with every coordinate")
        self.suggest("t2", "Give the genome build with every coordinate")
        self.assertEqual(len(notes.list_items(notes.PROPOSED)), 1)  # counted once, with evidence from both tasks
        self.assertEqual(notes.list_items(notes.PROPOSED)[0]["evidence"], 2)
        learning.review_suggestions()
        self.assertEqual(len(notes.list_items(notes.APPROVED)), 1)


class Skills(Base):
    def test_outcomes_decide_promotion_and_retirement(self):
        self.assertEqual(learning.judge_skill([5, 5]), "promote")
        self.assertEqual(learning.judge_skill([1, 2]), "retire")
        self.assertIsNone(learning.judge_skill([5, 1]))
        self.assertIsNone(learning.judge_skill([None, None]))

    def test_a_candidate_that_scores_well_twice_becomes_active(self):
        self.skills.save("draft-one", {"title": "Draft one", "status": "candidate"}, "Step one. Step two.")
        learning.record_skill_outcomes("ta", ["draft-one"], 5)
        learning.record_skill_outcomes("tb", ["draft-one"], 4)
        changed = learning.apply_to_skills(self.skills, ["draft-one"])
        self.assertEqual(changed, ["promoted draft-one"])
        self.assertEqual(self.skills.get("draft-one")["status"], "active")

    def test_a_retired_skill_is_kept_on_disk_but_not_offered(self):
        self.skills.save("draft-two", {"title": "Draft two", "status": "candidate"}, "Step one. Step two.")
        learning.record_skill_outcomes("tc", ["draft-two"], 1)
        learning.record_skill_outcomes("td", ["draft-two"], 2)
        learning.apply_to_skills(self.skills, ["draft-two"])
        self.assertIsNone(next((s for s in self.skills.list() if s["id"] == "draft-two"), None))
        self.assertIsNotNone(self.skills.get("draft-two"))  # still on disk, can be looked at
        self.assertTrue(any(s["id"] == "draft-two" for s in self.skills.list(include_retired=True)))

    def test_skills_used_are_read_from_the_know_how_of_a_task(self):
        events = [{"type": "tools", "know_how": ["Skill: literature-review", "Data source / web page: x.org"]}]
        self.assertEqual(learning.skills_used(events), ["literature-review"])


class Dream(Base):
    def test_a_run_merges_copies_archives_one_and_logs_the_pass(self):
        db = notes._connect()
        now = time.time()
        for nid, text, tasks in (("n1", "Use the GRCh38 build for all gene coordinates", ["t1", "t2", "t3"]),
                                 ("n2", "Use the GRCh38 build for all gene coordinates.", ["t4"])):
            db.execute("INSERT INTO memory_notes (id, text, created, updated, status, project_id, category, source, evidence, task_ids, note) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (nid, text, now, now, "approved", None, "General", "auto", len(tasks),
                                                       __import__("json").dumps(tasks), ""))
        db.commit()
        db.close()
        summary = dream.run_once(self.skills, "test")
        self.assertEqual(len(summary["merged"]), 1)
        self.assertEqual(summary["merged"][0]["kept"], "n1")
        self.assertEqual(summary["merged"][0]["archived"], "n2")
        kept = next(n for n in notes.list_items() if n["id"] == "n1")
        self.assertEqual(kept["evidence"], 4)  # the copy's task is added to the kept note
        self.assertEqual(next(n for n in notes.list_items() if n["id"] == "n2")["status"], notes.ARCHIVED)
        self.assertEqual(len(dream.runs()), 1)

    def test_a_pass_is_not_run_twice_at_once(self):
        self.assertTrue(dream._running.acquire(blocking=False))
        try:
            self.assertIn("skipped", dream.run_once(self.skills, "test"))
        finally:
            dream._running.release()


if __name__ == "__main__":
    unittest.main()


class HabitsAndSkills(Base):
    """A well-rated task teaches habits first; a skill is drafted only from a real procedure that the library does not already have."""

    def events(self, steps):
        return [{"type": "code", "code": f"step {i}"} for i in range(steps)] + [{"type": "answer", "text": "x" * 200}]

    def fake_llm(self, reply):
        return types.SimpleNamespace(invoke=lambda msgs: types.SimpleNamespace(content=reply))

    def draft(self, title="Check a registry name", body="Step one. Step two."):
        return lambda llm, prompt, code, answer: {"title": title, "description": "Look up a company in a registry", "when_to_use": "a company name",
                                                  "body": body, "category": "Lookup"}

    def test_a_short_task_teaches_habits_and_no_skill(self):
        llm = self.fake_llm('["Quote an ambiguous Chinese name when searching for it.", "Open the page before quoting a date."]')
        sid = learning.draft_skill_for_task(None, self.skills, llm, "t1", "q", self.events(2), self.draft(), None)
        self.assertIsNone(sid)
        habits = [n for n in notes.list_items() if n["category"] == notes.HABIT]
        self.assertEqual(len(habits), 2)
        self.assertTrue(all(n["status"] == notes.PROPOSED for n in habits))  # a rating of 4 or 5 approves them

    def test_a_real_procedure_becomes_a_candidate_skill(self):
        llm = self.fake_llm("[]")
        sid = learning.draft_skill_for_task(None, self.skills, llm, "t2", "q", self.events(5), self.draft(), None)
        self.assertIsNotNone(sid)
        self.assertEqual(self.skills.get(sid)["status"], "candidate")

    def test_a_draft_that_repeats_an_existing_skill_is_not_added(self):
        self.skills.save("existing", {"title": "Check a registry name", "description": "Look up a company in a registry",
                                      "when_to_use": "a company name", "status": "active"}, "Body.")
        llm = self.fake_llm('["Keep sources open."]')
        sid = learning.draft_skill_for_task(None, self.skills, llm, "t3", "q", self.events(5), self.draft(), None)
        self.assertIsNone(sid)
        self.assertEqual(len(notes.list_items(notes.PROPOSED)), 1)  # the lesson is kept as a habit instead

    def test_the_library_has_room_for_only_so_many_candidates(self):
        for k in range(learning.MAX_CANDIDATES):
            self.skills.save(f"cand-{k}", {"title": f"Other {k} thing", "status": "candidate"}, "Body.")
        llm = self.fake_llm("[]")
        sid = learning.draft_skill_for_task(None, self.skills, llm, "t4", "q", self.events(5), self.draft(title="Brand new thing"), None)
        self.assertIsNone(sid)

    def test_habits_are_given_to_every_task_even_when_the_question_is_unrelated(self):
        h = notes.add("Quote ambiguous Chinese names when searching.", category=notes.HABIT, source="feedback")
        for k in range(12):
            notes.add(f"Unrelated fact number {k} about gardening tools", source="you")
        chosen = notes.pick("compute a dilution series", None, True, None)
        self.assertIn(h["id"], [c["id"] for c in chosen])
