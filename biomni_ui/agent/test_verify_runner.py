import unittest
from unittest import mock

from biomni_ui.agent import citation_check
from biomni_ui.agent.runner import Manager
from biomni_ui.agent.test_runner import collect, native_model, use_native
from biomni_ui.agent.test_verify import registry

BAD = "Treated patients did better (Smith 2013, doi:10.1038/nature12373; Jones, doi:10.9999/made.up.2020)."
GOOD = "Treated patients did better (Smith 2013, doi:10.1038/nature12373)."


class VerificationInTheRunner(unittest.TestCase):
    """P2-4 in the running task: a made-up identifier is sent back once; what is still wrong afterwards is said in the answer."""

    def setUp(self):
        patcher = mock.patch.object(citation_check, "_json", side_effect=registry(doi_ok={"10.1038/nature12373"}))
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict("os.environ", {"BIOMNI_UI_VERIFY": "1"})
        env.start()
        self.addCleanup(env.stop)

    def run_task(self, answers):
        use_native(self, answers)
        events = collect(Manager(native_model).start("who is better?"))
        return events, next(e for e in events if e["type"] == "answer")

    def test_a_made_up_doi_is_sent_back_once_and_the_corrected_answer_is_used(self):
        events, answer = self.run_task([BAD, GOOD])
        notices = [e["text"] for e in events if e["type"] == "notice"]
        self.assertTrue(any(n.startswith("Verification:") and "10.9999/made.up.2020" in n for n in notices), notices)
        self.assertTrue(answer["text"].startswith(GOOD))
        self.assertNotIn("Verification found problems", answer["text"])

    def test_a_problem_that_is_still_there_is_said_in_the_answer(self):
        _, answer = self.run_task([BAD, BAD])
        self.assertIn("Worth a second look", answer["text"])
        self.assertIn("10.9999/made.up.2020", answer["text"])

    def test_the_notice_and_the_answer_carry_the_problems_as_data_for_the_page(self):
        events, answer = self.run_task([BAD, BAD])
        notice = next(e for e in events if e["type"] == "notice" and e.get("kind") == "verification")
        self.assertTrue(any("10.9999/made.up.2020" in p for p in notice["problems"]))
        self.assertEqual(notice["checked"]["identifiers"], 2)
        self.assertTrue(notice["text"].startswith("Verification:"))  # the sentence stays for readers that do not know the new fields
        self.assertTrue(any("10.9999/made.up.2020" in p for p in answer["checks"]["verification"]))

    def test_a_clean_answer_has_no_checks_field(self):
        _, answer = self.run_task([GOOD, "never used"])
        self.assertNotIn("checks", answer)

    def test_a_clean_answer_is_not_sent_back(self):
        events, answer = self.run_task([GOOD, "never used"])
        self.assertFalse(any(e["type"] == "notice" and e["text"].startswith("Verification:") for e in events))
        self.assertEqual(answer["text"], GOOD)

    def test_the_switch_turns_the_check_off(self):
        with mock.patch.dict("os.environ", {"BIOMNI_UI_VERIFY": "0"}):
            events, answer = self.run_task([BAD, GOOD])
        self.assertEqual(answer["text"], BAD)
        self.assertFalse(any(e["type"] == "notice" and e["text"].startswith("Verification:") for e in events))

    def test_a_wrong_p_value_is_sent_back_too(self):
        wrong = "The adjusted HR = 0.71 (95% CI 0.47-1.06), p = 0.01."
        fixed = "The adjusted HR = 0.71 (95% CI 0.47-1.06), p = 0.09."
        events, answer = self.run_task([wrong, fixed])
        self.assertEqual(answer["text"], fixed)
        self.assertTrue(any(e["type"] == "notice" and "p = 0.01" in e["text"] for e in events))

    def test_a_review_that_crashes_does_not_hold_the_answer_back(self):
        with mock.patch("biomni_ui.agent.verify.review", side_effect=RuntimeError("boom")):
            _, answer = self.run_task([BAD])
        self.assertEqual(answer["text"], BAD)


if __name__ == "__main__":
    unittest.main()
