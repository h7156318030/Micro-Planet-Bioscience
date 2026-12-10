"""Cache-hit reporting and the order of the instruction block (stable text first)."""

import inspect
import unittest

from biomni_ui.agent import native_agent as na
from biomni_ui.agent import runner


class CachedTokens(unittest.TestCase):
    def test_responses_api_field_is_read(self):
        self.assertEqual(na.cached_tokens({"input_tokens_details": {"cached_tokens": 1200, "cache_write_tokens": 0}}), 1200)

    def test_chat_completions_field_is_read(self):
        self.assertEqual(na.cached_tokens({"prompt_tokens_details": {"cached_tokens": 64}}), 64)

    def test_zero_is_reported_as_zero_not_as_missing(self):
        self.assertEqual(na.cached_tokens({"input_tokens_details": {"cached_tokens": 0}}), 0)

    def test_missing_field_is_none(self):
        self.assertIsNone(na.cached_tokens({"input_tokens": 10}))
        self.assertIsNone(na.cached_tokens({}))


class InstructionOrder(unittest.TestCase):
    def test_environment_facts_come_before_per_task_text(self):
        src = inspect.getsource(runner)
        start = src.index("else [native_agent.system_prompt(style")  # the stable core of a task with tools: the system prompt, the environment, the workspace, the date
        block = src[start:start + 700]
        self.assertLess(block.index("environment.line()"), block.index("workspace_line(work"))
        self.assertLess(block.index("workspace_line(work"), block.index("today_line()"))
        self.assertLess(block.index("system_prompt(style"), block.index("environment.line()"))


if __name__ == "__main__":
    unittest.main()
