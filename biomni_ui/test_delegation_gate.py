"""A sub-agent is started only for a real piece of work. Off: never. Automatic: only a piece that would take over five minutes on its own.
Full speed: only when the split makes the whole task three times faster. A piece has at least eight steps; automatic mode starts at most two in a run. Within the per-run limit, and a sub-agent never gets the control tools
(it cannot start or wait for others, ask the user, write memory or keep a plan of its own)."""

import unittest

from biomni_ui.agent import native_agent as na


def piece(steps=8, minutes=8, **more):
    return {"expected_steps": steps, "expected_minutes": minutes, **more}


class DelegationGate(unittest.TestCase):
    def test_a_short_piece_is_not_started(self):
        for steps in (0, 1, 2, na.MIN_SUB_STEPS - 1):
            out = na.delegation_refusal(piece(steps=steps), started=0)
            self.assertIsNotNone(out, steps)
            self.assertIn("Do it yourself", out)

    def test_a_missing_or_garbled_estimate_is_refused(self):
        self.assertIsNotNone(na.delegation_refusal({}, started=0))
        self.assertIsNotNone(na.delegation_refusal({"expected_steps": "many"}, started=0))
        self.assertIsNotNone(na.delegation_refusal({"expected_steps": 9}, started=0))  # no minutes
        self.assertIsNotNone(na.delegation_refusal({"expected_steps": 9, "expected_minutes": None}, started=0))

    def test_automatic_starts_only_a_piece_over_five_minutes(self):
        self.assertIsNotNone(na.delegation_refusal(piece(minutes=2), started=0))
        out = na.delegation_refusal(piece(minutes=5), started=0)  # five is not more than five
        self.assertIn("more than 5 minutes", out)
        self.assertIsNone(na.delegation_refusal(piece(minutes=5.5), started=0))
        self.assertIsNone(na.delegation_refusal(piece(steps="12", minutes="9"), started=1))
        self.assertEqual(na.delegation_refusal(piece(), started=0, mode="auto"), na.delegation_refusal(piece(), started=0))  # auto is the default

    def test_off_starts_nothing(self):
        out = na.delegation_refusal(piece(steps=30, minutes=60), started=0, mode="off")
        self.assertIn("switched off", out)

    def test_full_speed_needs_a_threefold_speed_up_and_both_estimates(self):
        self.assertIn("minutes_alone", na.delegation_refusal(piece(), started=0, mode="fast"))
        self.assertIn("minutes_alone", na.delegation_refusal(piece(minutes_alone=12), started=0, mode="fast"))
        out = na.delegation_refusal(piece(minutes_alone=12, minutes_split=6), started=0, mode="fast")
        self.assertIn("2.0x", out)
        self.assertIn("3x", out)
        self.assertIsNone(na.delegation_refusal(piece(minutes_alone=12, minutes_split=4), started=0, mode="fast"))  # exactly three times
        self.assertIsNone(na.delegation_refusal(piece(minutes=1, minutes_alone=30, minutes_split=5), started=0, mode="fast"))  # the piece's own length does not matter here
        self.assertIsNotNone(na.delegation_refusal(piece(steps=1, minutes_alone=30, minutes_split=5), started=0, mode="fast"))  # a one-step piece never

    def test_no_more_than_the_limit_per_run(self):
        self.assertEqual((na.AUTO_MAX_SUBAGENTS, na.MIN_SUB_STEPS), (2, 8))
        self.assertIsNotNone(na.delegation_refusal(piece(steps=9), started=na.AUTO_MAX_SUBAGENTS))
        self.assertIsNone(na.delegation_refusal(piece(steps=9), started=na.AUTO_MAX_SUBAGENTS - 1))
        split = piece(steps=9, minutes_alone=30, minutes_split=5)  # full speed was asked for: the larger limit
        self.assertIsNone(na.delegation_refusal(split, started=na.MAX_SUBAGENTS - 1, mode="fast"))
        self.assertIsNotNone(na.delegation_refusal(split, started=na.MAX_SUBAGENTS, mode="fast"))

    def test_the_spec_requires_the_estimates(self):
        required = na.DELEGATE_SPEC["parameters"]["required"]
        self.assertIn("expected_steps", required)
        self.assertIn("expected_minutes", required)
        self.assertIn("minutes_alone", na.DELEGATE_SPEC["parameters"]["properties"])
        self.assertIn("minutes_split", na.DELEGATE_SPEC["parameters"]["properties"])

    def test_the_rules_of_the_task_say_what_each_mode_allows(self):
        auto = na.delegation_rules("auto", 3)
        self.assertIn("more than 5", auto)
        self.assertNotIn("times faster", auto)
        fast = na.delegation_rules("fast", 4)
        self.assertIn("at least 3 times faster", fast)
        self.assertIn("minutes_split", fast)
        self.assertIn("up to 4", fast)

    def test_the_system_prompt_no_longer_tells_the_model_to_split_at_once(self):
        self.assertNotIn("as soon as you see parts that do not depend on each other", na.SYSTEM)
        self.assertIn("It is the exception, not the habit", na.SYSTEM)
        self.assertNotIn("delegate_task", na.without_subagents(na.SYSTEM))  # and the paragraph is still removable for a task without them

    def test_sub_agents_never_get_the_control_tools(self):
        tools = [{"name": n} for n in ("bash", "python", "web_search", "todo", "delegate_task", "wait_subagents", "propose_memory", "ask_user")]
        self.assertEqual([t["name"] for t in na.sub_tools(tools)], ["bash", "python", "web_search"])

    def test_the_stage_check_asks_for_big_independent_pieces_only(self):
        self.assertIn(f"at least {na.MIN_SUB_STEPS} tool steps", na.STAGE_CHECK_TEXT)
        self.assertIn("at least 3 times faster", na.STAGE_CHECK_TEXT)
        self.assertIn("a sub-agent for a small step only costs tokens", na.STAGE_CHECK_TEXT)


if __name__ == "__main__":
    unittest.main()
