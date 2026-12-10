import types
import unittest
from unittest import mock

from biomni_ui.agent import assist
from biomni_ui.agent.runner import Manager


def verdict(meets, unmet=(), fix="", readable=True):
    return {"meets": meets, "unmet": list(unmet), "fix": fix, "requirements": ["r1"], "readable": readable}


class ParseCheck(unittest.TestCase):
    def test_all_met(self):
        v = assist.parse_check('{"requirements": ["a"], "unmet": [], "fix": "", "meets": true}')
        self.assertTrue(v["meets"]) and self.assertTrue(v["readable"])

    def test_an_unmet_item_means_not_met_even_if_meets_says_true(self):
        v = assist.parse_check('{"requirements": ["a", "b"], "unmet": ["b"], "fix": "open the registry", "meets": true}')
        self.assertFalse(v["meets"])
        self.assertEqual(v["unmet"], ["b"])
        self.assertEqual(v["fix"], "open the registry")

    def test_an_unreadable_reply_does_not_block_the_answer(self):
        v = assist.parse_check("I think it is fine")
        self.assertTrue(v["meets"])
        self.assertFalse(v["readable"])


class ResultCheckLoop(unittest.TestCase):
    """The loop in the runner: a failed check sends the task back, a passed one ends it, and the number of rounds is bounded."""

    def setUp(self):
        self.shown = []
        self.task = types.SimpleNamespace(prompt="list three things", events=[], cancel_requested=False,
                                          emit=lambda ev: self.shown.append(ev))
        self.fake = types.SimpleNamespace(result_llm_factory=lambda: "reviewer", MAX_CHECK_ROUNDS=Manager.MAX_CHECK_ROUNDS,
                                          _check_text=Manager._check_text)
        self.sent = []

    def run_round(self, q, hist):
        self.sent.append(q)
        return (f"answer after {len(self.sent)} round(s)", hist, 1)

    def test_a_met_answer_is_not_sent_back(self):
        with mock.patch.object(assist, "check_result", return_value=verdict(True)):
            out = Manager._result_check(self.fake, self.task, self.run_round, "first", [], 2, {})
        self.assertEqual(out, ("first", [], 2))
        self.assertEqual(self.sent, [])
        self.assertEqual([e["type"] for e in self.shown], ["review"])

    def test_an_unmet_answer_is_sent_back_once_and_the_new_one_is_checked(self):
        checks = [verdict(False, ["three things"], "add the third"), verdict(True)]
        with mock.patch.object(assist, "check_result", side_effect=checks):
            answer, _items, steps = Manager._result_check(self.fake, self.task, self.run_round, "first", [], 2, {})
        self.assertEqual(len(self.sent), 1)
        self.assertIn("add the third", self.sent[0])
        self.assertEqual(answer, "answer after 1 round(s)")
        self.assertEqual(steps, 3)

    def test_the_rounds_are_bounded_and_the_last_answer_is_kept(self):
        with mock.patch.object(assist, "check_result", return_value=verdict(False, ["x"], "fix it")):
            answer, _items, _steps = Manager._result_check(self.fake, self.task, self.run_round, "first", [], 2, {})
        self.assertEqual(len(self.sent), Manager.MAX_CHECK_ROUNDS)  # sent back at most twice, then shown
        self.assertEqual(answer, f"answer after {Manager.MAX_CHECK_ROUNDS} round(s)")

    def test_a_failing_check_keeps_the_answer(self):
        with mock.patch.object(assist, "check_result", side_effect=RuntimeError("reviewer down")):
            out = Manager._result_check(self.fake, self.task, self.run_round, "first", [], 2, {})
        self.assertEqual(out, ("first", [], 2))
        self.assertTrue(any(e["type"] == "notice" for e in self.shown))


if __name__ == "__main__":
    unittest.main()
