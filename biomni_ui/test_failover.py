"""T20: when a task's model is unavailable or out of quota, the task goes on with the next model of the same provider and cost tier,
before any text of the failed model was shown, and the answer says so. A paid model never falls back to a free one."""

import unittest

from biomni_ui.agent import chat_api
from biomni_ui.models import models
from biomni_ui.agent.runner import ModelFailover


def rate_limited():
    return RuntimeError("Error code: 429 - Rate limit exceeded: the free model is busy")


class Failover(unittest.TestCase):
    def test_a_rate_limited_model_is_replaced_and_the_answer_says_so(self):
        seen = []

        def do(model, cb):
            seen.append(model)
            if model == "m1:free":
                raise rate_limited()
            return "ok from " + model

        notices = []
        f = ModelFailover("m1:free", ["m2:free", "m3:free"], notices.append)
        self.assertEqual(f.call(do), "ok from m2:free")
        self.assertEqual(seen, ["m1:free", "m2:free"])
        self.assertEqual(f.current, "m2:free")  # the rest of the task keeps the new model
        self.assertTrue(any("m2:free" in n for n in notices))
        self.assertIn("m1:free was not available", f.note())

    def test_nothing_is_switched_once_text_has_been_shown(self):
        def do(model, cb):
            cb("partial reply")
            raise rate_limited()

        f = ModelFailover("m1:free", ["m2:free"], lambda t: None)
        with self.assertRaises(RuntimeError):
            f.call(do, on_text=lambda t: None)
        self.assertEqual(f.switches, [])

    def test_a_failure_another_model_cannot_cure_is_raised_as_it_is(self):
        def do(model, cb):
            raise RuntimeError("Error code: 401 - the API key is not valid")  # sign-in problem: another model would fail the same way

        f = ModelFailover("m1:free", ["m2:free"], lambda t: None)
        with self.assertRaises(RuntimeError):
            f.call(do)
        self.assertEqual(f.switches, [])

    def test_no_candidate_means_the_error_goes_on(self):
        def do(model, cb):
            raise rate_limited()

        f = ModelFailover("m1:free", [], lambda t: None)
        with self.assertRaises(RuntimeError):
            f.call(do)

    def test_a_model_without_function_calls_is_not_retried_elsewhere(self):
        def do(model, cb):
            raise chat_api.ToolsUnsupported("no tools on this model")

        f = ModelFailover("m1:free", ["m2:free"], lambda t: None)
        with self.assertRaises(chat_api.ToolsUnsupported):
            f.call(do)
        self.assertEqual(f.switches, [])

    def test_no_switch_gives_an_empty_note(self):
        self.assertEqual(ModelFailover("m1", ["m2"], lambda t: None).note(), "")


class SameTier(unittest.TestCase):
    rows = [
        {"model": "a:free", "provider": "openrouter", "cost": "free", "source": "Custom", "hidden": False},
        {"model": "b:free", "provider": "openrouter", "cost": "free", "source": "Custom", "hidden": False},
        {"model": "c", "provider": "openrouter", "cost": "paid", "source": "Custom", "hidden": False},
        {"model": "d:free", "provider": "other", "cost": "free", "source": "Custom", "hidden": False},
        {"model": "e:free", "provider": "openrouter", "cost": "free", "source": "Custom", "hidden": True},
        {"model": "gpt", "provider": "openrouter", "cost": "member", "source": "Codex", "hidden": False},
    ]

    def test_a_free_model_falls_back_to_a_free_model_of_the_same_provider(self):
        self.assertEqual(models.same_tier(self.rows, "a:free"), ["b:free"])

    def test_a_paid_model_has_no_paid_fallback_here(self):
        self.assertEqual(models.same_tier(self.rows, "c"), [])

    def test_hidden_membership_and_unknown_models_are_never_fallbacks(self):
        self.assertNotIn("e:free", models.same_tier(self.rows, "a:free"))
        self.assertEqual(models.same_tier(self.rows, "gpt"), [])
        self.assertEqual(models.same_tier(self.rows, "missing"), [])


if __name__ == "__main__":
    unittest.main()
