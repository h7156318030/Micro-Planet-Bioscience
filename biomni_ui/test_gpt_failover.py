"""T20 on the ChatGPT account path: a model that is out of quota or unavailable is replaced by another the membership offers, before
any text has been shown. The loop's model call goes through runner.with_failover, the same wrapper the chat path uses."""

import unittest

from biomni_ui.agent.runner import ModelFailover, with_failover


class Endpoint:
    """A fake model endpoint: each model answers from its script; a RuntimeError entry is raised, a str is returned."""

    def __init__(self, scripts):
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.asked = []

    def __call__(self, model, effort, instructions, items, tools, on_text=None):
        self.asked.append(model)
        step = self.scripts[model].pop(0)
        if isinstance(step, Exception):
            raise step
        if on_text:
            on_text(step)
        return step, {"seconds": 0.1, "usage": {}}


class ChatGPTFailover(unittest.TestCase):
    def setUp(self):
        self.notes = []

    def make(self, model, candidates):
        return ModelFailover(model, candidates, self.notes.append)

    def test_quota_before_text_moves_to_the_next_model_and_the_answer_says_so(self):
        ep = Endpoint({"gpt-6-luna": [RuntimeError("429: usage limit reached for this plan")], "gpt-6.1-sol": ["done"]})
        fo = self.make("gpt-6-luna", ["gpt-6.1-sol"])
        call = with_failover(fo, ep)
        out, _ = call("gpt-6-luna", "high", "sys", [], [], None)
        self.assertEqual(out, "done")
        self.assertEqual(ep.asked, ["gpt-6-luna", "gpt-6.1-sol"])
        self.assertEqual(fo.switches, [("gpt-6-luna", "gpt-6.1-sol")])
        self.assertIn("gpt-6-luna was not available", fo.note())
        self.assertEqual(len(self.notes), 1)

    def test_no_switch_once_the_model_has_started_to_answer(self):
        def half_then_quota(model, effort, instructions, items, tools, on_text=None):
            if on_text:
                on_text("half an answer")
            raise RuntimeError("429: usage limit reached")

        fo = self.make("gpt-6-luna", ["gpt-6.1-sol"])
        shown = []
        call = with_failover(fo, half_then_quota)
        with self.assertRaises(RuntimeError):
            call("gpt-6-luna", "high", "sys", [], [], shown.append)
        self.assertEqual(shown, ["half an answer"])
        self.assertEqual(fo.switches, [])

    def test_an_error_no_other_model_can_cure_is_raised_at_once(self):
        ep = Endpoint({"gpt-6-luna": [RuntimeError("ValueError: the request was malformed")]})
        fo = self.make("gpt-6-luna", ["gpt-6.1-sol"])
        call = with_failover(fo, ep)
        with self.assertRaises(RuntimeError):
            call("gpt-6-luna", "high", "sys", [], [], None)
        self.assertEqual(ep.asked, ["gpt-6-luna"])

    def test_with_no_other_model_the_quota_error_is_raised(self):
        ep = Endpoint({"gpt-6-luna": [RuntimeError("429: usage limit reached")]})
        fo = self.make("gpt-6-luna", [])
        call = with_failover(fo, ep)
        with self.assertRaises(RuntimeError):
            call("gpt-6-luna", "high", "sys", [], [], None)

    def test_the_loop_keyword_arguments_pass_through(self):
        seen = {}

        def endpoint(model, effort, instructions, items, tools, on_text=None):
            seen.update(model=model, effort=effort, instructions=instructions, tools=tools)
            return "ok", {}

        call = with_failover(self.make("gpt-6-luna", []), endpoint)
        call("gpt-6-luna", "medium", "instr", [{"type": "message"}], [{"name": "t"}], None)
        self.assertEqual(seen, {"model": "gpt-6-luna", "effort": "medium", "instructions": "instr", "tools": [{"name": "t"}]})


if __name__ == "__main__":
    unittest.main()
