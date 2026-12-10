"""Task errors are sorted into kinds with a title and advice."""

import unittest

from biomni_ui.agent import errors


class Classify(unittest.TestCase):
    def test_each_kind(self):
        cases = {
            "quota": "RuntimeError: ChatGPT usage is used up or rate-limited. Try again later.",
            "login": "ChatGPTAuthError: Not logged in to ChatGPT.",
            "provider": "RuntimeError: 403: thinkingmachines/inkling-2-small:free is only available on agentic harnesses.",
            "stalled": "ModelStalled: The model had not finished this step after 420 seconds",
            "network": "ConnectError: [SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred",
            "internal": "AttributeError: module 'biomni_ui.agent.native_agent' has no attribute 'chatgpt_tools_list'",
        }
        for kind, message in cases.items():
            with self.subTest(kind=kind):
                self.assertEqual(errors.classify(message)[0], kind)

    def test_an_unknown_message_gets_the_default(self):
        self.assertEqual(errors.classify("something odd")[0], "unknown")
        self.assertEqual(errors.classify("")[0], "unknown")

    def test_describe_gives_the_three_fields(self):
        d = errors.describe("ConnectError: EOF")
        self.assertEqual(set(d), {"kind", "title", "advice"})
        self.assertEqual(d["kind"], "network")


if __name__ == "__main__":
    unittest.main()
