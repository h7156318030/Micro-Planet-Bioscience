import unittest
from unittest import mock

from biomni_ui.agent import jev_use, relevant
from biomni_ui.models import jev


def lane_answers(direct=0.0, standard=0.0, deep=0.0, fresh=0.0, entity=0.0):
    return {"lane": {"type": "choice", "choice": "x", "probabilities": {"direct": direct, "standard": standard, "deep": deep}}, "fresh": {"type": "noul", "noul": fresh}, "entity": {"type": "noul", "noul": entity}}


class Decide(unittest.TestCase):
    def test_the_most_likely_lane_wins(self):
        self.assertEqual(jev_use.decide("standard", lane_answers(direct=0.9, standard=0.08, deep=0.02), False), ("direct", "jev"))
        self.assertEqual(jev_use.decide("direct", lane_answers(standard=0.2, deep=0.8), False), ("deep", "jev"))

    def test_an_unsure_or_unreadable_answer_leaves_the_decision_to_the_rules(self):
        self.assertEqual(jev_use.decide("standard", lane_answers(direct=0.4, standard=0.35, deep=0.25), False), ("standard", "rules-unsure"))
        self.assertEqual(jev_use.decide("direct", {"lane": {"type": "choice"}}, False), ("direct", "rules-unreadable"))
        self.assertEqual(jev_use.decide("standard", {}, False), ("standard", "rules-unreadable"))

    def test_a_direct_answer_that_leans_on_today_or_a_named_thing_is_looked_up_instead(self):
        self.assertEqual(jev_use.decide("direct", lane_answers(direct=0.9, fresh=0.6), False), ("standard", "jev"))
        self.assertEqual(jev_use.decide("direct", lane_answers(direct=0.9, entity=0.5), False), ("standard", "jev"))

    def test_the_wording_that_says_deep_cannot_be_lowered(self):
        self.assertEqual(jev_use.decide("deep", lane_answers(direct=0.95), True), ("deep", "rules"))


class Route(unittest.TestCase):
    def test_files_are_never_sent_and_are_deep(self):
        with mock.patch.object(jev, "classify") as classify:
            self.assertEqual(jev_use.route("分析这个", True, "deep"), ("deep", "rules"))
        classify.assert_not_called()

    def test_without_the_service_the_rules_decide(self):
        with mock.patch.object(jev_use, "routing", return_value=False), mock.patch.object(jev, "classify") as classify:
            self.assertEqual(jev_use.route("什么是 p 值", False, "direct"), ("direct", "rules"))
        classify.assert_not_called()

    def test_the_service_decides_and_a_follow_up_carries_the_previous_question(self):
        seen = {}

        def fake(state, questions, purpose=""):
            seen["state"], seen["purpose"] = state, purpose
            return lane_answers(standard=0.8, direct=0.1, deep=0.1)

        with mock.patch.object(jev_use, "routing", return_value=True), mock.patch.object(jev, "classify", side_effect=fake), mock.patch.object(jev, "mark_decision"):
            self.assertEqual(jev_use.route("继续", False, "direct", previous="查一下达尔文生物公司"), ("standard", "jev"))
        self.assertIn("查一下达尔文生物公司", seen["state"])
        self.assertIn("Current message: 继续", seen["state"])
        self.assertEqual(seen["purpose"], "route")

    def test_a_failure_falls_back_to_the_rules(self):
        with mock.patch.object(jev_use, "routing", return_value=True), mock.patch.object(jev, "classify", side_effect=jev.JevUnavailable("down")), mock.patch.object(jev, "mark_decision") as mark:
            self.assertEqual(jev_use.route("什么是 p 值", False, "direct"), ("direct", "rules-after-failure"))
        mark.assert_called_once_with("route", "direct", "rules-after-failure")


class Select(unittest.TestCase):
    CANDIDATES = [("f:a", "a: alpha"), ("s:b", "B: beta"), ("f:c", "c: gamma")]

    def test_the_candidates_the_request_needs_are_kept(self):
        answers = {"c0": {"type": "noul", "noul": 0.9}, "c1": {"type": "noul", "noul": 0.2}, "c2": {"type": "noul", "noul": 0.7}}
        with mock.patch.object(jev_use, "selecting", return_value=True), mock.patch.object(jev, "classify", return_value=answers), mock.patch.object(jev, "mark_decision"):
            self.assertEqual(jev_use.select("question", self.CANDIDATES), ["f:a", "f:c"])

    def test_a_failure_gives_none_so_the_caller_keeps_its_ranking(self):
        with mock.patch.object(jev_use, "selecting", return_value=True), mock.patch.object(jev, "classify", side_effect=jev.JevUnavailable("x")), mock.patch.object(jev, "mark_decision"):
            self.assertIsNone(jev_use.select("question", self.CANDIDATES))
        with mock.patch.object(jev_use, "selecting", return_value=False):
            self.assertIsNone(jev_use.select("question", self.CANDIDATES))

    def test_a_picker_narrows_the_functions_and_skills_listed_in_the_instructions(self):
        funcs = [{"name": f"fn{i}", "description": f"does {i}", "import": f"biomni.tool.m{i}", "required": ""} for i in range(4)]
        skills = [{"id": "s1", "title": "One", "description": "first"}, {"id": "s2", "title": "Two", "description": "second"}]
        with mock.patch.object(relevant, "functions_for", return_value=funcs), mock.patch.object(relevant, "skills_for", return_value=skills):
            plain = relevant.block("q", [], [])
            narrowed = relevant.block("q", [], [], picker=lambda q, cands: ["f:fn1", "s:s2"])
            unsure = relevant.block("q", [], [], picker=lambda q, cands: None)
        self.assertIn("fn0", plain)
        self.assertIn("fn1", narrowed)
        self.assertNotIn("fn0", narrowed)
        self.assertNotIn("s1:", narrowed)
        self.assertIn("s2", narrowed)
        self.assertIn("fn0", unsure)  # the picker could not say: the ranking's own list


if __name__ == "__main__":
    unittest.main()
