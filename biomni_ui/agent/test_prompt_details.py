import unittest
from types import SimpleNamespace

from biomni_ui.agent import assist


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.seen = []

    def invoke(self, messages):
        self.seen.append(messages)
        return SimpleNamespace(content=self.reply)


class PromptOptimisation(unittest.TestCase):
    def test_the_rewritten_question_is_returned_stripped(self):
        llm = FakeLLM("  Calculate the Welch t-test for gene G1 in groups A and B.  ")
        out = assist.optimize_prompt(llm, "welch G1")
        self.assertEqual(out, "Calculate the Welch t-test for gene G1 in groups A and B.")

    def test_the_question_goes_to_the_model_as_the_user_message(self):
        llm = FakeLLM("ok")
        assist.optimize_prompt(llm, "compare treated and control")
        human = llm.seen[0][1].content
        self.assertEqual(human, "compare treated and control")
        self.assertIn("Rewrite", llm.seen[0][0].content)


class SessionDetails(unittest.TestCase):
    def test_the_summary_is_returned_as_the_model_wrote_it(self):
        llm = FakeLLM("Title: Welch test\n- G1 is up\n")
        out = assist.session_details(llm, "Question: t-test\nAnswer: G1 is up")
        self.assertEqual(out, "Title: Welch test\n- G1 is up")

    def test_the_record_is_sent_as_the_user_message(self):
        llm = FakeLLM("x")
        assist.session_details(llm, "Question: q\nAnswer: a")
        self.assertEqual(llm.seen[0][1].content, "Question: q\nAnswer: a")


if __name__ == "__main__":
    unittest.main()
