"""The model's view of a long conversation: fewer long results in full, nothing dropped, the stored history unchanged."""

import os
import unittest
from unittest import mock

from biomni_ui.agent import native_agent as na


def history(outputs: int, size: int) -> list[dict]:
    items: list[dict] = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "question"}]},
                         {"type": "reasoning", "summary": [], "encrypted_content": "x" * 50}]
    for n in range(outputs):
        items.append({"type": "function_call", "call_id": f"c{n}", "name": "bash", "arguments": "{}"})
        items.append({"type": "function_call_output", "call_id": f"c{n}", "output": ("abcdefghij" * (size // 10 + 1))[:size]})
    return items


def out_lengths(view: list[dict]) -> list[int]:
    return [len(i["output"]) for i in view if i.get("type") == "function_call_output"]


@mock.patch.object(na, "AGE_AT_CHARS", 0)  # these tests are about the ageing of a large task: they run as if the task were large
class LeanContext(unittest.TestCase):
    def test_on_by_default_keeps_the_latest_capped_and_cuts_older_hard(self):
        items = history(10, 5000)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BIOMNI_UI_LEAN_CONTEXT", None)
            view = na.shrink_view(items)
        lengths = out_lengths(view)
        self.assertEqual(len(lengths), 10)
        aged = na.aged(10, na.LEAN_RECENT_OUTPUTS)  # results age out in steps (so the start of the request stays the same between steps): 4 of the 10 here
        self.assertTrue(all(n <= na.LEAN_RECENT_CHARS + 300 for n in lengths[aged:]))  # the rest are whole up to the cap, and the cut note says how to read on
        self.assertTrue(all(n <= na.LEAN_OLD_KEEP + 300 for n in lengths[:aged]))
        self.assertGreater(len(lengths[aged:]), na.LEAN_RECENT_OUTPUTS - 1)
        self.assertGreater(lengths[-1], 4000)

    def test_switched_off_restores_the_earlier_view(self):
        items = history(10, 5000)
        with mock.patch.dict(os.environ, {"BIOMNI_UI_LEAN_CONTEXT": "0"}):
            view = na.shrink_view(items)
        lengths = out_lengths(view)
        self.assertTrue(all(n == 5000 for n in lengths[-6:]))
        self.assertTrue(all(n < 1000 for n in lengths[:-6]))

    def test_no_item_is_dropped_except_old_reasoning(self):
        items = history(10, 5000)
        with mock.patch.dict(os.environ, {"BIOMNI_UI_LEAN_CONTEXT": "1"}):
            view = na.shrink_view(items)
        self.assertEqual(len(view), len(items))  # the reasoning comes after the latest user message, so it is kept
        self.assertEqual([i["type"] for i in view], [i["type"] for i in items])

    def test_stored_history_is_not_changed(self):
        items = history(10, 5000)
        before = [dict(i) for i in items]
        with mock.patch.dict(os.environ, {"BIOMNI_UI_LEAN_CONTEXT": "1"}):
            na.shrink_view(items)
        self.assertEqual(items, before)

    def test_short_results_are_untouched(self):
        items = history(4, 300)
        with mock.patch.dict(os.environ, {"BIOMNI_UI_LEAN_CONTEXT": "1"}):
            view = na.shrink_view(items)
        self.assertEqual(out_lengths(view), [300, 300, 300, 300])


if __name__ == "__main__":
    unittest.main()
